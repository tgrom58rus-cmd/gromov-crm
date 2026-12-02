"""Служебный Telegram-бот CRM: новые заявки, напоминания о задачах, утренний список, резервная копия.

Только для сотрудников: чат привязывается к пользователю CRM по одноразовому коду (Настройки → Подключить Telegram).
"""
import asyncio
import json
import html
import logging
import os
import re
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import avito_mail
import db

log = logging.getLogger('crm.tg')
dp = Dispatcher()
_APP = {}            # ссылка на aiohttp-приложение (для статуса почты Авито в /avito)
DIGEST_HOUR = 9      # утренний список задач, МСК
BACKUP_HOUR = 21     # резервная копия базы админам, МСК


def url(path):
    base = (os.getenv('CRM_URL') or db.meta_get('base_url') or '').rstrip('/')
    return base + path if base.startswith('https://') else None


def kb(rows):
    out = []
    for row in rows:
        btns = []
        for text, data in row:
            if data is None:
                continue
            btns.append(InlineKeyboardButton(text=text, url=data) if data.startswith('https://') else InlineKeyboardButton(text=text, callback_data=data))
        if btns:
            out.append(btns)
    return InlineKeyboardMarkup(inline_keyboard=out)


def client_line(cl):
    parts = [f'<b>{html.escape(cl["name"])}</b>']
    if cl['phone']:
        parts.append(html.escape(cl['phone']))
    return ' · '.join(parts)


async def send(bot, chat, text, markup=None, **kw):
    try:
        return await bot.send_message(chat, text[:4000], parse_mode='HTML', reply_markup=markup, disable_web_page_preview=True, **kw)
    except Exception:
        log.warning('Telegram send failed for chat %s', chat)


# ---------------------------------------------------------------- уведомления
async def notify_lead(app, cid, is_new, p):
    bot = app.get('bot')
    if not bot:
        return
    cl = db.client(cid)
    if not cl:
        return
    q = p.get('quote') or {}
    src = db.SOURCES.get(cl['source'], '')
    head = '🆕 <b>Новая заявка</b>' if is_new else '🔁 <b>Повторная заявка</b>'
    lines = [f'{head} · {src}', client_line(cl)]
    if q.get('total'):
        lines.append(f'Расчёт{" № GL-" + html.escape(str(q.get("number"))) if q.get("number") else ""}: <b>{db.rub(q["total"])}</b>')
    if p.get('object'):
        lines.append(html.escape(str(p['object'])))
    if p.get('comment'):
        lines.append('💬 ' + html.escape(str(p['comment']))[:500])
    owner = db.user(cl['owner_id']) if cl['owner_id'] else None
    if owner:
        lines.append(f'Ответственный: {html.escape(owner["name"])}')
    markup = kb([[('✋ Взял в работу', f'take:{cid}')] if not owner else [],
                 [('⏰ Через час', f'call:{cid}:h1'), ('Завтра 10:00', f'call:{cid}:tm')],
                 [('Открыть в CRM', url(f'/c/{cid}'))]])
    targets = [owner] if owner and owner['tg_chat'] else db.tg_users()
    for u in targets:
        await send(bot, u['tg_chat'], '\n'.join(lines), markup)


async def remind(bot, t):
    chats = []
    if t['user_id']:
        u = db.user(t['user_id'])
        if u and u['active'] and u['tg_chat']:
            chats = [u['tg_chat']]
    if not chats:
        chats = [u['tg_chat'] for u in db.tg_users()]
    text = f'⏰ <b>{html.escape(t["title"])}</b>'
    if t['client_name']:
        text += f'\n{html.escape(t["client_name"])}' + (f' · {html.escape(t["client_phone"])}' if t['client_phone'] else '')
    markup = kb([[('✅ Готово', f'done:{t["id"]}'), ('+1 час', f'snz:{t["id"]}:h1'), ('Завтра 10:00', f'snz:{t["id"]}:tm')],
                 [('Открыть клиента', url(f'/c/{t["client_id"]}') if t['client_id'] else None)]])
    for chat in chats:
        await send(bot, chat, text, markup)


def when(code):
    return db.at_msk(plus_hours=1) if code == 'h1' else db.at_msk(days=1, hour=10)


# ---------------------------------------------------------------- команды и кнопки
def _diag(kind, ok):
    try:
        db.meta_set('tg_last_try', json.dumps({'t': db.now(), 'kind': kind, 'ok': bool(ok)}))
    except Exception:
        pass


async def _try_link(message: Message, code, kind):
    u = db.link_tg(code, message.chat.id)
    _diag(kind, u)
    if u:
        log.info('Telegram linked for user %s via %s', u['id'], kind)
        await message.answer(f'✅ Готово, {html.escape(u["name"])}! Telegram подключён к CRM.\n'
                             'Сюда будут приходить новые заявки и напоминания о задачах.\n\n/tasks — задачи на сегодня.', parse_mode='HTML')
        return True
    await message.answer('Код не подошёл. Откройте в CRM «Настройки» → блок «Telegram-уведомления» и отправьте сюда 6 цифр, которые там написаны.')
    return False


@dp.message(CommandStart())
async def start(message: Message):
    parts = (message.text or '').split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        return await _try_link(message, parts[1], 'link')
    _diag('start-no-code', False)
    u = db.user_by_chat(message.chat.id)
    if u:
        return await message.answer(f'Вы подключены как {html.escape(u["name"])}. /tasks — задачи на сегодня.', parse_mode='HTML')
    await message.answer('Это служебный бот CRM «Громов Лес».\n\n'
                         'Чтобы подключиться, <b>отправьте сюда 6 цифр</b> из CRM: «Настройки» → блок «Telegram-уведомления».',
                         parse_mode='HTML')


@dp.message(F.text.regexp(r'^\s*(?:/start\s+)?[0-9a-fA-F][0-9a-fA-F\s]{4,10}\s*$'))
async def code_msg(message: Message):
    """Код можно просто прислать сообщением — на случай, если Telegram не передал его из ссылки."""
    code = (message.text or '').replace('/start', '')
    await _try_link(message, code, 'text')


@dp.message(Command('tasks'))
async def tasks_cmd(message: Message):
    u = db.user_by_chat(message.chat.id)
    if not u:
        return await message.answer('Сначала подключите Telegram в CRM → «Настройки».')
    await message.answer(digest_text(u) or 'На сегодня задач нет 👍', parse_mode='HTML', disable_web_page_preview=True,
                         reply_markup=kb([[('Открыть задачи', url('/tasks'))]]) if url('/tasks') else None)


async def staff(cb: CallbackQuery):
    u = db.user_by_chat(cb.message.chat.id) if cb.message else None
    if not u:
        await cb.answer('Подключите Telegram в CRM → Настройки', show_alert=True)
    return u


async def strip(cb, note):
    try:
        await cb.message.edit_text(cb.message.html_text + f'\n\n<i>{html.escape(note)}</i>', parse_mode='HTML',
                                   reply_markup=None, disable_web_page_preview=True)
    except Exception:
        pass


# ---------------------------------------------------------------- Авито через почту
AVITO_TICK = 60          # как часто проверять почту, сек
AVITO_ALERT_EVERY = 6 * 3600


def _avito_text(m, cl=None):
    who = ' · '.join(html.escape(x) for x in (m.get('sender'), m.get('item') and f'«{m["item"]}»') if x)
    lines = ['💬 <b>Новое сообщение на Авито</b>' + (f'\n{who}' if who else '')]
    if m.get('text'):
        lines.append('<blockquote>' + html.escape(m['text'][:700]) + '</blockquote>')
    elif m.get('subject'):
        lines.append(html.escape(m['subject']))
    if cl:
        lines.append(f'Клиент уже в CRM: {client_line(cl)}')
    return '\n'.join(lines)


def _avito_note(m):
    head = ' · '.join(x for x in (m.get('sender'), m.get('item') and f'«{m["item"]}»') if x)
    return '\n'.join(x for x in ('Сообщение с Авито (почта)' + (f' · {head}' if head else ''), m.get('text') or m.get('subject') or '') if x)


AVITO_SAME_TALK = 24 * 3600     # сообщения одного разговора в течение суток — не новое обращение, а продолжение


def _avito_key(m):
    """Чем узнать того же человека в следующих письмах: прямая ссылка на чат, иначе «имя + объявление»."""
    link = avito_mail.chat_key(m.get('link'))
    if link:
        return 'amk:' + link.rstrip('/')
    who = re.sub(r'\s+', ' ', (m.get('sender') or '').strip().lower()) or '?'    # «?» — имени в письме нет
    return 'amk:' + who + '|' + re.sub(r'\s+', ' ', (m.get('item') or '').strip().lower())


def _avito_find(m):
    link = avito_mail.chat_key(m.get('link'))
    cl = db.find_by_avito(link) if link else None
    key = _avito_key(m)
    if not cl and key:
        cid = db.meta_get(key)
        cl = db.client(int(cid)) if cid and str(cid).isdigit() else None
        if cl and key.startswith('amk:?|') and not (cl['last_lead'] and db.now() - float(cl['last_lead']) < 3600):
            cl = None        # без имени и ссылки узнаём человека только в течение часа, дальше — новая карточка
    return cl, key


def _avito_card_link(m):
    """Ссылка для кнопки «Чат на Авито» в карточке: прямая на чат; если в письме её нет — ссылка из письма (не общая папка)."""
    link = avito_mail.chat_key(m.get('link'))
    if link:
        return link
    raw = (m.get('link') or '').strip()
    return raw if raw.startswith('https://') and raw.rstrip('/') != avito_mail.INBOX_URL and len(raw) < 500 else ''


async def avito_notify(bot, m):
    """Одно письмо «новое сообщение» → лид в CRM сразу (без кнопки «Добавить»).
    Новый человек — новая карточка в «Новых» (источник Авито, ссылка на чат, текст в истории).
    Уже есть в CRM — сообщение ложится в историю его карточки."""
    link = m.get('link') or avito_mail.INBOX_URL
    cl, key = _avito_find(m)
    db.meta_set('avito_last', json.dumps({'t': db.now(), 'subject': m.get('subject', '')}, ensure_ascii=False))
    if cl:
        same_talk = cl['last_lead'] and db.now() - float(cl['last_lead']) < AVITO_SAME_TALK
        if same_talk:
            db.add_avito_msg(cl['id'], m.get('text') or m.get('subject') or '')
        else:
            db.add_avito_lead(cl['id'], None, _avito_note(m), False)
        if key and not db.meta_get(key):
            db.meta_set(key, cl['id'])
        if not cl['avito_link'] and _avito_card_link(m):
            db.update_client(cl['id'], None, avito_link=_avito_card_link(m))
        cl = db.client(cl['id'])
        head = '💬 <b>Сообщение на Авито</b>' if same_talk else '🔁 <b>Повторное обращение · Авито</b>'
        is_new = False
    else:
        name = m.get('sender') or 'Клиент с Авито'
        cid = db.create_client(name, '', 'avito', None, None, '', m.get('item', ''), '')
        if _avito_card_link(m):
            db.update_client(cid, None, avito_link=_avito_card_link(m))
        db.add_avito_lead(cid, None, _avito_note(m), True)
        if key:
            db.meta_set(key, cid)
        db.meta_set('last_lead', db.now())
        cl = db.client(cid)
        head = '🆕 <b>Новая заявка · Авито</b>'
        is_new = True
    lines = [head, client_line(cl) + (f' · «{html.escape(m["item"])}»' if m.get('item') else '')]
    if m.get('text'):
        lines.append('<blockquote>' + html.escape(m['text'][:700]) + '</blockquote>')
    elif m.get('subject'):
        lines.append(html.escape(m['subject']))
    owner = db.user(cl['owner_id']) if cl['owner_id'] else None
    if owner:
        lines.append(f'Ответственный: {html.escape(owner["name"])}')
    elif is_new:
        lines.append('<i>Уже в воронке CRM, в «Новых»</i>')
    rows = [[('✋ Взял в работу', f'take:{cl["id"]}')] if not owner else [],
            [('💬 Открыть чат на Авито', link)],
            [('Открыть клиента в CRM', url(f'/c/{cl["id"]}'))]]
    targets = [owner] if owner and owner['tg_chat'] else db.tg_users()
    for u in targets:
        await send(bot, u['tg_chat'], '\n'.join(lines), kb(rows))


async def _avito_admins(bot, text, markup=None):
    users = db.tg_users()
    admins = [u for u in users if u['role'] == 'admin'] or users    # если админ не подключил Telegram — всем
    for u in admins:
        await send(bot, u['tg_chat'], text, markup)


ALERTS = {
    'moderation': ('⚠️ <b>Авито: объявление не прошло модерацию</b>', 'Исправьте объявление — пока оно не показывается покупателям.', '📝 Открыть на Авито'),
    'expire': ('⏳ <b>Авито: объявление заканчивается или снято</b>', 'Продлите или активируйте снова, чтобы не терять заявки.', '📝 Открыть на Авито'),
    'review': ('⭐ <b>Новый отзыв на Авито</b>', 'Ответьте на отзыв — покупатели читают ответы.', '⭐ Открыть отзыв'),
    'wallet': ('💳 <b>Авито: заканчиваются деньги на кошельке</b>', 'Пополните кошелёк, иначе продвижение остановится.', '💳 Открыть кошелёк'),
}


async def avito_alert(bot, m):
    head, hint, btn = ALERTS[m['kind']]
    lines = [head]
    if m.get('item'):
        lines.append(f'«{html.escape(m["item"])}»')
    if m['kind'] == 'review' and m.get('rating'):
        r = int(m['rating'])
        lines.append('Оценка: ' + '★' * r + '☆' * (5 - r) + (' — ответьте поскорее!' if r <= 3 else ''))
    body = m.get('text') or m.get('subject') or ''
    if body:
        lines.append('<blockquote>' + html.escape(body[:500]) + '</blockquote>')
    lines.append(f'<i>{hint}</i>')
    db.meta_set('avito_alert_last', json.dumps({'t': db.now(), 'kind': m['kind'], 'subject': m.get('subject', '')}, ensure_ascii=False))
    await _avito_admins(bot, '\n'.join(lines), kb([[(btn, m.get('link') or 'https://www.avito.ru/profile')]]))


def _avito_other(m):
    """Прочие письма Авито не пересылаем, но запоминаем темы — видно в /avito, можно добавить нужные."""
    other = json.loads(db.meta_get('am_other', '[]') or '[]')
    other = (other + [[db.now(), m.get('subject', '')]])[-15:]
    db.meta_set('am_other', json.dumps(other, ensure_ascii=False))


async def avito_loop(app):
    bot = app['bot']
    st = app['avito_mail'] = {'status': 'off'}
    await asyncio.sleep(10)
    while True:
        cfg = avito_mail.config()
        if not cfg:
            st.update(status='off')
        else:
            try:
                state = json.loads(db.meta_get('am_state', '{}') or '{}')
                if state.get('_user') != cfg[0]:
                    state = {'_user': cfg[0]}           # сменили ящик — начинаем с текущего места, без старых писем
                found = await asyncio.to_thread(avito_mail.fetch_new, state)
                db.meta_set('am_state', json.dumps(state))
                seen = json.loads(db.meta_get('am_seen', '[]') or '[]')
                for m in found:
                    if m.get('msgid') and m['msgid'] in seen:
                        continue
                    seen = (seen + [m['msgid']])[-300:] if m.get('msgid') else seen
                    kind = m.get('kind', 'message')
                    if kind == 'message':
                        await avito_notify(bot, m)
                    elif kind in ALERTS:
                        await avito_alert(bot, m)
                    else:
                        _avito_other(m)
                db.meta_set('am_seen', json.dumps(seen))
                if st.get('status') != 'ok' and db.meta_get('am_ok_user') != cfg[0]:
                    db.meta_set('am_ok_user', cfg[0])
                    await _avito_admins(bot, f'✅ Почта Авито подключена: {html.escape(cfg[0])}\n'
                                             'Новые сообщения с Авито будут приходить сюда в течение 1–2 минут.')
                if db.meta_get('am_alerts_on') != cfg[0]:
                    db.meta_set('am_alerts_on', cfg[0])
                    await _avito_admins(bot, '🔔 Теперь сюда же приходят письма Авито о модерации и окончании объявлений, '
                                             'новых отзывах и деньгах на кошельке.')
                st.update(status='ok', checked=db.now(), error='')
            except Exception as e:
                err = str(e)[:200] or e.__class__.__name__
                log.warning('Avito mail check failed: %s', err)
                st.update(status='error', error=err, failed=db.now())
                if db.now() - float(db.meta_get('am_alert', '0') or 0) > AVITO_ALERT_EVERY:
                    db.meta_set('am_alert', db.now())
                    hint = ('Похоже, неверный пароль. Нужен именно «пароль приложения» для почты, а не обычный пароль, '
                            'и в настройках ящика должен быть включён доступ по IMAP.') if 'auth' in err.lower() or 'login' in err.lower() or 'credentials' in err.lower() else ''
                    await _avito_admins(bot, f'⚠️ Не получается проверить почту Авито ({html.escape(cfg[0])}).\n{hint}\n<i>{html.escape(err)}</i>')
        await asyncio.sleep(AVITO_TICK)


# ------------------------------------------------------------------ сайт громовлес.рф: работает ли он
SITE_TICK = 120            # проверка раз в 2 минуты
SITE_FAILS = 3             # тревога после 3 неудач подряд (~5 мин): короткий перезапуск при обновлении — не тревога
SITE_REMIND = 3600         # пока сайт лежит — напоминание раз в час
SITE_DEFAULT = 'https://xn--b1abhxdlbnp.xn--p1ai'


def site_base():
    from urllib.parse import urlsplit
    raw = (os.getenv('SITE_URL') or '').strip().rstrip('/') or SITE_DEFAULT
    u = urlsplit(raw if '://' in raw else 'https://' + raw)
    try:
        host = u.hostname.encode('idna').decode('ascii')
    except Exception:
        return SITE_DEFAULT
    return f'{u.scheme or "https"}://{host}' + (f':{u.port}' if u.port else '')


def _mins(sec):
    m = max(1, int(round(sec / 60)))
    return f'{m} мин' if m < 60 else f'{m // 60} ч {m % 60:02d} мин'


async def site_probe(session, base):
    """'' — сайт работает; иначе короткое описание ошибки. Проверяем главную и /health."""
    import aiohttp
    for path in ('/health', '/'):
        try:
            async with session.get(base + path, timeout=aiohttp.ClientTimeout(total=25), allow_redirects=True,
                                   headers={'User-Agent': 'GromovCRM-monitor/1.0'}) as r:
                await r.read()
                if r.status != 200:
                    return f'{path} → ответ {r.status}'
        except asyncio.TimeoutError:
            return f'{path} → нет ответа 25 сек'
        except aiohttp.ClientSSLError:
            return f'{path} → ошибка SSL-сертификата'
        except aiohttp.ClientConnectorError:
            return f'{path} → не удаётся подключиться к серверу'
        except Exception as e:
            return f'{path} → {e.__class__.__name__}: {str(e)[:120]}'
    return ''


async def site_loop(app):
    import aiohttp
    bot = app['bot']
    st = app['site'] = {'status': 'checking'}
    fails = 0
    await asyncio.sleep(30)
    async with aiohttp.ClientSession() as session:
        while True:
            base = site_base()
            try:
                err = await site_probe(session, base)
                now = db.now()
                down_since = float(db.meta_get('site_down_since', '0') or 0)
                if not err:
                    fails = 0
                    st.update(status='ok', checked=now, error='')
                    if down_since:
                        db.meta_set('site_down_since', '')
                        await _avito_admins(bot, f'🟢 <b>Сайт снова работает</b>\n{html.escape(base)} был недоступен примерно {_mins(now - down_since)}.')
                else:
                    fails += 1
                    st.update(status='down' if fails >= SITE_FAILS else 'checking', checked=now, error=err)
                    log.warning('Site check failed (%s): %s', fails, err)
                    if fails >= SITE_FAILS:
                        first = not down_since
                        if first:
                            down_since = now - SITE_TICK * (SITE_FAILS - 1)
                            db.meta_set('site_down_since', down_since)
                        if first or now - float(db.meta_get('site_alert', '0') or 0) > SITE_REMIND:
                            db.meta_set('site_alert', now)
                            await _avito_admins(bot, ('🔴 <b>Сайт не отвечает</b>' if first else '🔴 <b>Сайт всё ещё не работает</b>') +
                                                f' — уже {_mins(now - down_since)}\n{html.escape(base)}\n<i>{html.escape(err)}</i>\n\n'
                                                'Что сделать: Amvera → проект bana-1 → «Логи» (посмотреть ошибку) → «Перезапустить». '
                                                'Когда сайт заработает, придёт сообщение 🟢.',
                                                kb([[('Открыть сайт', base)], [('Открыть Amvera', 'https://cloud.amvera.ru/')]]))
            except Exception:
                log.exception('site monitor tick failed')
            await asyncio.sleep(SITE_TICK)


@dp.callback_query(F.data.startswith('am:'))
async def avito_add(cb: CallbackQuery):
    u = await staff(cb)
    if not u:
        return
    n = cb.data.split(':')[1]
    raw = db.meta_get(f'am:{n}')
    if not raw:
        return await cb.answer('Сообщение не найдено', show_alert=True)
    m = json.loads(raw)
    link = avito_mail.chat_key(m.get('link'))
    cl = db.find_by_avito(link) if link else None
    if cl:
        db.add_avito_lead(cl['id'], u['id'], _avito_note(m), False)
        cid, note = cl['id'], f'Уже был в CRM: {cl["name"]}'
    else:
        name = m.get('sender') or 'Клиент с Авито'
        cid = db.create_client(name, '', 'avito', u['id'], u['id'], '', m.get('item', ''), '')
        if link:
            db.update_client(cid, u['id'], avito_link=link)
        db.add_avito_lead(cid, u['id'], _avito_note(m), True)
        db.meta_set('last_lead', db.now())
        note = f'➕ Добавлен в CRM · {u["name"]}'
    db.meta_set(f'am:{n}', '')
    await cb.answer('Готово')
    try:
        await cb.message.edit_text(cb.message.html_text + f'\n\n<i>{html.escape(note)}</i>', parse_mode='HTML', disable_web_page_preview=True,
                                   reply_markup=kb([[('💬 Открыть чат на Авито', m.get('link') or avito_mail.INBOX_URL)],
                                                    [('Открыть клиента в CRM', url(f'/c/{cid}'))]]))
    except Exception:
        pass
    for o in db.tg_users():
        if o['id'] != u['id']:
            await send(cb.bot, o['tg_chat'], f'✋ {html.escape(u["name"])} взял сообщение с Авито' + (f' ({html.escape(m["sender"])})' if m.get('sender') else ''))


@dp.message(Command('avito'))
async def avito_cmd(message: Message):
    if not db.user_by_chat(message.chat.id):
        return await message.answer('Сначала подключите Telegram в CRM → «Настройки».')
    cfg = avito_mail.config()
    st = _APP.get('avito_mail') or {}
    if not cfg:
        text = ('Почта Авито не подключена.\nВ Amvera → проект gromov-crm → «Переменные» добавьте секреты '
                '<b>AVITO_MAIL</b> (адрес ящика) и <b>AVITO_MAIL_PASSWORD</b> (пароль приложения) и перезапустите проект.')
    elif st.get('status') == 'ok':
        last = json.loads(db.meta_get('avito_last', 'null') or 'null')
        alert = json.loads(db.meta_get('avito_alert_last', 'null') or 'null')
        other = json.loads(db.meta_get('am_other', '[]') or '[]')[-5:]
        names = {'moderation': 'модерация', 'expire': 'окончание объявления', 'review': 'отзыв', 'wallet': 'кошелёк'}
        text = (f'✅ Почта Авито работает: {html.escape(cfg[0])}\nПроверка — раз в минуту.'
                + (f'\nПоследнее сообщение покупателя: {db.fmt_dt(last["t"])}' if last else '\nСообщений покупателей пока не было.')
                + (f'\nПоследнее служебное: {names.get(alert["kind"], "")} · {db.fmt_dt(alert["t"])}' if alert else '')
                + ('\n\nДругие письма Авито (не пересылаются):\n' + '\n'.join(f'• {db.fmt_dt(t)} — {html.escape(sj[:80])}' for t, sj in other) if other else ''))
    else:
        text = f'⚠️ Почта {html.escape(cfg[0])}: {html.escape(st.get("error") or "ещё не проверялась, подождите минуту")}'
    await message.answer(text, parse_mode='HTML')


@dp.message(F.text)
async def other_text(message: Message):
    if db.user_by_chat(message.chat.id):
        return await message.answer('Команды: /tasks — задачи на сегодня, /avito — проверка почты Авито. Работа с клиентами — на сайте CRM.')
    _diag('other-text', False)
    await message.answer('Чтобы подключить уведомления, отправьте сюда <b>6 цифр</b> из CRM: «Настройки» → «Telegram-уведомления».',
                         parse_mode='HTML')


@dp.callback_query(F.data.startswith('take:'))
async def take(cb: CallbackQuery):
    u = await staff(cb)
    if not u:
        return
    cid = int(cb.data.split(':')[1])
    cl = db.take_client(cid, u['id'])
    if cl and cl['owner_id'] and cl['owner_id'] != u['id']:
        other = db.user(cl['owner_id'])
        return await cb.answer(f'Уже взял: {other["name"] if other else "другой сотрудник"}', show_alert=True)
    await cb.answer('Клиент ваш')
    await strip(cb, f'✋ Взял: {u["name"]}')
    for o in db.tg_users():
        if o['id'] != u['id']:
            await send(cb.bot, o['tg_chat'], f'✋ {html.escape(u["name"])} взял клиента {client_line(cl)}')


@dp.callback_query(F.data.startswith('call:'))
async def call_later(cb: CallbackQuery):
    u = await staff(cb)
    if not u:
        return
    _, cid, code = cb.data.split(':')
    cid = int(cid)
    db.take_client(cid, u['id'])
    due = when(code)
    db.add_task(cid, u['id'], 'Написать клиенту', due, u['id'])
    await cb.answer('Напомню')
    await strip(cb, f'⏰ {u["name"]}: написать клиенту {db.fmt_dt(due)}')


@dp.callback_query(F.data.startswith('done:'))
async def done(cb: CallbackQuery):
    u = await staff(cb)
    if not u:
        return
    t = db.complete_task(int(cb.data.split(':')[1]), u['id'])
    await cb.answer('Готово' if t else 'Задача уже закрыта')
    await strip(cb, f'✅ Выполнено · {u["name"]}' if t else 'Задача уже закрыта')


@dp.callback_query(F.data.startswith('snz:'))
async def snooze(cb: CallbackQuery):
    u = await staff(cb)
    if not u:
        return
    _, tid, code = cb.data.split(':')
    due = when(code)
    t = db.snooze_task(int(tid), due, u['id'])
    await cb.answer('Перенесено' if t else 'Задача уже закрыта')
    await strip(cb, f'↷ Перенесено на {db.fmt_dt(due)}' if t else 'Задача уже закрыта')


# ---------------------------------------------------------------- фоновые задачи
def digest_text(u):
    rows = [t for t in db.task_list(u['id']) if db.msk(t['due']).date() <= datetime.now(db.MSK).date()]
    if not rows:
        return ''
    late = [t for t in rows if t['due'] < db.now() - 60]
    lines = [f'☀️ <b>Задачи на сегодня: {len(rows)}</b>' + (f' (просрочено: {len(late)})' if late else '')]
    for t in rows[:25]:
        mark = '🔴' if t in late else '•'
        who = f' — {html.escape(t["client_name"])}' if t['client_name'] else ''
        lines.append(f'{mark} {db.msk(t["due"]):%H:%M} {html.escape(t["title"])}{who}')
    return '\n'.join(lines)


async def scheduler(app):
    bot = app['bot']
    while True:
        try:
            for t in db.due_tasks():
                db.mark_notified(t['id'])
                await remind(bot, t)
            d = datetime.now(db.MSK)
            today = d.strftime('%Y-%m-%d')
            if d.hour >= DIGEST_HOUR and db.meta_get('digest') != today:
                db.meta_set('digest', today)
                for u in db.tg_users():
                    text = digest_text(u)
                    if text:
                        await send(bot, u['tg_chat'], text, kb([[('Открыть задачи', url('/tasks'))]]))
            if d.hour >= BACKUP_HOUR and db.meta_get('backup') != today:
                db.meta_set('backup', today)
                data = await asyncio.to_thread(db.backup_bytes)
                for u in db.tg_users():
                    if u['role'] == 'admin':
                        try:
                            await bot.send_document(u['tg_chat'], BufferedInputFile(data, f'crm-backup-{today}.sqlite3'),
                                                    caption='Резервная копия CRM за сегодня. Храните этот файл — по нему всё можно восстановить.')
                        except Exception:
                            log.warning('Backup send failed')
        except Exception:
            log.exception('scheduler tick failed')
        await asyncio.sleep(30)


async def lifecycle(app):
    global _APP
    _APP = app
    token = os.getenv('CRM_BOT_TOKEN', '').strip()
    app['bot'] = None
    app['bot_status'] = 'disabled'
    tasks = []
    if token:
        bot = Bot(token)
        app['bot'] = bot
        try:
            me = await bot.get_me()
            app['bot_username'] = me.username
            app['bot_status'] = 'polling'
            await bot.delete_webhook(drop_pending_updates=False)
            tasks.append(asyncio.create_task(dp.start_polling(bot, handle_signals=False)))
        except Exception:
            log.exception('CRM bot start failed')
            app['bot_status'] = 'error'
        tasks.append(asyncio.create_task(scheduler(app)))
        tasks.append(asyncio.create_task(avito_loop(app)))
        tasks.append(asyncio.create_task(site_loop(app)))
    else:
        log.info('CRM bot disabled: set CRM_BOT_TOKEN')
    yield
    for t in tasks:
        t.cancel()
    if app['bot']:
        await app['bot'].session.close()
