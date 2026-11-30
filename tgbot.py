"""Служебный Telegram-бот CRM: новые заявки, напоминания о задачах, утренний список, резервная копия.

Только для сотрудников: чат привязывается к пользователю CRM по одноразовому коду (Настройки → Подключить Telegram).
"""
import asyncio
import json
import html
import logging
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import db

log = logging.getLogger('crm.tg')
dp = Dispatcher()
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


@dp.message(F.text)
async def other_text(message: Message):
    if db.user_by_chat(message.chat.id):
        return await message.answer('Команды: /tasks — задачи на сегодня. Работа с клиентами — на сайте CRM.')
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
    else:
        log.info('CRM bot disabled: set CRM_BOT_TOKEN')
    yield
    for t in tasks:
        t.cancel()
    if app['bot']:
        await app['bot'].session.close()
