"""CRM «Громов Лес»: веб-интерфейс + приём заявок из калькулятора + служебный Telegram-бот."""
import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import time
from pathlib import Path

from aiohttp import web

import adgen
import avito
import db
import tgbot
import ui
import ui_ad
import ui_kp

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('crm')
_STATE = {}
ROOT = Path(__file__).parent
COOKIE = 'gl_crm'


def secret():
    s = os.getenv('CRM_SECRET') or db.meta_get('secret')
    if not s:
        s = secrets.token_hex(32)
        db.meta_set('secret', s)
    return s


def csrf_for(token):
    return hmac.new(secret().encode(), (token or '').encode(), hashlib.sha256).hexdigest()[:32]


PUBLIC = ('/login', '/static/', '/health', '/api/')


@web.middleware
async def auth(request, handler):
    request['user'] = None
    token = request.cookies.get(COOKIE)
    if not request.path.startswith(PUBLIC):
        u = db.session_user(token)
        if not u:
            if request.method == 'GET':
                raise web.HTTPFound('/login')
            raise web.HTTPForbidden(text='Войдите заново')
        request['user'] = u
        request['csrf'] = csrf_for(token)
        if request.method == 'POST':
            data = await request.post() if request.content_type != 'application/json' else {}
            got = data.get('csrf') or request.headers.get('X-CSRF', '')
            if not hmac.compare_digest(str(got), request['csrf']):
                raise web.HTTPForbidden(text='Страница устарела — обновите её и повторите.')
        if not db.meta_get('base_url') or request.method == 'GET':
            base = os.getenv('CRM_URL') or f'{request.headers.get("X-Forwarded-Proto", request.scheme)}://{request.host}'
            if base != db.meta_get('base_url'):
                db.meta_set('base_url', base)
    resp = await handler(request)
    resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('Referrer-Policy', 'same-origin')
    return resp


def kw(request, **extra):
    u = request['user']
    overdue = sum(1 for t in db.task_list(u['id']) if t['due'] < db.now())
    tgwarn = not u['tg_chat'] and bool(request.app.get('bot_username'))
    return dict(csrf=request['csrf'], overdue=overdue, flash=request.query.get('ok', ''), tgwarn=tgwarn, **extra)


def html(text, status=200):
    return web.Response(text=text, content_type='text/html', status=status)


def back(to, msg=''):
    from urllib.parse import quote
    raise web.HTTPSeeOther(to + (('&' if '?' in to else '?') + 'ok=' + quote(msg) if msg else ''))


def to_int(v):
    digits = ''.join(ch for ch in str(v or '') if ch.isdigit())
    return int(digits) if digits else 0


# ---------------------------------------------------------------- вход
async def login_get(request):
    return html(ui.login_page())


async def login_post(request):
    data = await request.post()
    ip = request.headers.get('X-Forwarded-For', request.remote or '').split(',')[0].strip()
    fails = request.app['fails']
    if fails.get(ip, 0) >= 8:
        return html(ui.login_page('Слишком много попыток. Подождите 10 минут.'), 429)
    token = db.login(data.get('login', ''), data.get('password', ''))
    if not token:
        fails[ip] = fails.get(ip, 0) + 1
        asyncio.get_running_loop().call_later(600, lambda: fails.pop(ip, None))
        return html(ui.login_page('Неверный логин или пароль'), 401)
    resp = web.HTTPSeeOther('/')
    resp.set_cookie(COOKIE, token, max_age=60 * 86400, httponly=True, samesite='Lax',
                    secure=request.headers.get('X-Forwarded-Proto', request.scheme) == 'https')
    raise resp


async def logout(request):
    db.logout(request.cookies.get(COOKIE))
    resp = web.HTTPSeeOther('/login')
    resp.del_cookie(COOKIE)
    raise resp


# ---------------------------------------------------------------- воронка и клиенты
async def board(request):
    args = dict(request.query)
    owner = args.get('owner') or None
    cols = db.board(args.get('q', ''), owner, args.get('source') or None)
    summary = db.board_summary(int(owner) if owner and owner.isdigit() else None)
    return html(ui.board_page(cols, db.users(), args, user=request['user'], summary=summary, **kw(request)))


async def client_get(request):
    cid = int(request.match_info['id'])
    cl = db.client(cid)
    if not cl:
        raise web.HTTPNotFound(text='Клиент не найден')
    return html(ui.client_page(cl, db.events(cid), db.client_tasks(cid), db.quotes(cid), db.users(), request['user'], **kw(request)))


async def client_edit(request):
    cid = int(request.match_info['id'])
    d = await request.post()
    owner = d.get('owner_id')
    db.update_client(cid, request['user']['id'], name=d.get('name', '').strip()[:80] or 'Без имени', phone=d.get('phone', '').strip()[:30],
                     owner_id=int(owner) if owner else None, source=d.get('source') if d.get('source') in db.SOURCES else 'other',
                     amount=to_int(d.get('amount')), city=d.get('city', '').strip()[:80], object=d.get('object', '').strip()[:200],
                     comment=d.get('comment', '').strip()[:2000],
                     max_link=(lambda v: v if v.startswith(('https://max.ru/', 'https://web.max.ru/')) else '')(d.get('max_link', '').strip()[:300]),
                     avito_link=_avito_link(d.get('avito_link')))
    back(f'/c/{cid}', 'Сохранено')


async def client_stage(request):
    cid = int(request.match_info['id'])
    d = await request.post()
    db.set_stage(cid, d.get('stage', ''), request['user']['id'], d.get('reason', '').strip()[:200])
    back(f'/c/{cid}')


async def api_stage(request):
    """Перетаскивание карточки на доске (fetch, JSON)."""
    if not hmac.compare_digest(request.headers.get('X-CSRF', ''), request['csrf']):
        raise web.HTTPForbidden()
    body = await request.json()
    ok = db.set_stage(int(request.match_info['id']), body.get('stage', ''), request['user']['id'], body.get('reason', '')[:200])
    return web.json_response({'ok': ok})


async def client_note(request):
    cid = int(request.match_info['id'])
    d = await request.post()
    if d.get('text', '').strip():
        db.add_note(cid, request['user']['id'], d['text'][:4000])
    back(f'/c/{cid}')


async def client_take(request):
    cid = int(request.match_info['id'])
    cl = db.take_client(cid, request['user']['id'])
    if cl and cl['owner_id'] == request['user']['id']:
        back(f'/c/{cid}', 'Клиент закреплён за вами')
    back(f'/c/{cid}', 'У клиента уже есть ответственный')


async def client_touch(request):
    cid = int(request.match_info['id'])
    d = await request.post()
    kind = d.get('kind', '')
    if kind not in db.TOUCHES or not db.client(cid):
        back(f'/c/{cid}')
    label = db.touch(cid, request['user']['id'], kind, d.get('text', '')[:300])
    back(f'/c/{cid}', 'В историю: ' + label)


async def api_touch(request):
    """Отметка «написали клиенту» из кнопки MAX / шаблонов (fetch, JSON)."""
    if not hmac.compare_digest(request.headers.get('X-CSRF', ''), request['csrf']):
        raise web.HTTPForbidden()
    body = await request.json()
    cid = int(request.match_info['id'])
    kind = body.get('kind', 'wrote')
    if kind not in db.TOUCHES or not db.client(cid):
        return web.json_response({'ok': False})
    label = db.touch(cid, request['user']['id'], kind, str(body.get('text', ''))[:300])
    return web.json_response({'ok': True, 'label': label})


async def client_task(request):
    cid = int(request.match_info['id'])
    d = await request.post()
    due = db.parse_local(d.get('due', ''))
    if not due:
        back(f'/c/{cid}', 'Укажите дату и время задачи')
    uid = int(d['user_id']) if d.get('user_id') else request['user']['id']
    db.add_task(cid, uid, d.get('title', '')[:200], due, request['user']['id'])
    back(f'/c/{cid}', 'Задача добавлена — напомним в Telegram')


async def task_done(request):
    t = db.complete_task(int(request.match_info['id']), request['user']['id'])
    ref = request.headers.get('Referer', '')
    to = f'/c/{t["client_id"]}' if t and t['client_id'] and '/c/' in ref else '/tasks' + ('?scope=all' if 'scope=all' in ref else '')
    back(to, 'Задача выполнена' if t else '')


async def new_get(request):
    return html(ui.new_client_page(db.users(), request['user'], **kw(request)))


async def new_post(request):
    d = await request.post()
    me = request['user']
    name = d.get('name', '').strip()[:80]
    if not name:
        return html(ui.new_client_page(db.users(), me, error='Укажите имя', **kw(request)))
    phone = d.get('phone', '').strip()[:30]
    dup = db.find_by_phone(phone) if phone else None
    if dup and dup['stage'] not in ('won', 'lost'):
        db.add_note(dup['id'], me['id'], 'Повторное обращение' + (f' ({db.SOURCES.get(d.get("source"), "")})' if d.get('source') else '')
                    + (': ' + d.get('comment', '').strip() if d.get('comment', '').strip() else ''))
        back(f'/c/{dup["id"]}', 'Клиент с этим телефоном уже есть — открыли его карточку')
    owner = int(d['owner_id']) if d.get('owner_id') else me['id']
    cid = db.create_client(name, phone, d.get('source', 'other'), me['id'], owner, d.get('city', '')[:80], d.get('object', '')[:200],
                           d.get('comment', '')[:2000], to_int(d.get('amount')))
    if d.get('task'):
        db.add_task(cid, owner, 'Связаться с клиентом', db.now() + 3600, me['id'])
    back(f'/c/{cid}', 'Клиент добавлен')


def _avito_link(v):
    v = (v or '').strip()[:400]
    return v.split('?')[0] if v.startswith(('https://www.avito.ru/', 'https://avito.ru/', 'https://m.avito.ru/')) else ''


async def avito_get(request):
    return html(ui.avito_page(db.users(), request['user'], **kw(request)))


async def avito_parse(request):
    body = await request.json()
    return web.json_response(avito.parse(str(body.get('text', ''))))


async def avito_post(request):
    d = await request.post()
    me = request['user']
    chat = d.get('chat', '').strip()[:20000]
    parsed = avito.parse(chat)
    name = d.get('name', '').strip()[:80] or parsed['name'] or 'Клиент с Авито'
    phone = d.get('phone', '').strip()[:30]
    link = _avito_link(d.get('avito_link')) or parsed['chat_link'] or parsed['ad_link']
    obj, city = d.get('object', '').strip()[:200], d.get('city', '').strip()[:80]
    owner = int(d['owner_id']) if d.get('owner_id', '').isdigit() else me['id']
    due = db.parse_local(d.get('due', '')) if d.get('task') else None
    dup = (db.find_by_phone(phone) if phone else None) or (db.find_by_avito(link) if link else None)
    if dup:
        cid = dup['id']
        db.add_avito_lead(cid, me['id'], chat, False)
        fill = {k: v for k, v in (('phone', phone), ('object', obj), ('city', city), ('avito_link', link)) if v and not dup[k]}
        if fill:
            db.update_client(cid, me['id'], **fill)
        if dup['stage'] == 'lost':
            db.set_stage(cid, 'new', me['id'])
        if due and not db.client_tasks(cid):
            db.add_task(cid, dup['owner_id'] or owner, 'Ответить клиенту на Авито', due, me['id'])
        back(f'/c/{cid}', 'Этот клиент уже был в CRM — добавили переписку в его карточку')
    cid = db.create_client(name, phone, 'avito', me['id'], owner, city, obj, d.get('comment', '').strip()[:2000])
    if link:
        db.update_client(cid, me['id'], avito_link=link)
    db.add_avito_lead(cid, me['id'], chat, True)
    if due:
        db.add_task(cid, owner, 'Ответить клиенту на Авито', due, me['id'])
    back(f'/c/{cid}', 'Клиент с Авито добавлен' + (' — напомним ответить в Telegram' if due else ''))


AD_THUMBS = {}


async def ad_get(request):
    p = {**ui_kp.DEFAULTS, **request.query}
    try:
        variant = int(p.get('variant', '1'))
    except ValueError:
        variant = 1
    ad, err = None, ''
    try:
        ad = adgen.build(p, variant)
    except (ValueError, TypeError, KeyError) as exc:
        err = str(exc) if isinstance(exc, ValueError) else 'Проверьте параметры'
    if p.get('partial'):
        return html(ui_ad.result_html(ad, err))
    return html(ui_ad.ad_page(p, ad, request['user'], error=err, **kw(request)))


def _ad_file(name):
    if name not in adgen.PHOTOS:
        raise web.HTTPNotFound()
    return adgen.PHOTO_DIR / name


async def ad_photo(request):
    path = _ad_file(request.match_info['name'])
    if request.query.get('w'):
        if path.name not in AD_THUMBS:
            from io import BytesIO
            from PIL import Image
            im = Image.open(path)
            im.thumbnail((360, 360))
            buf = BytesIO()
            im.convert('RGB').save(buf, 'JPEG', quality=78)
            AD_THUMBS[path.name] = buf.getvalue()
        return web.Response(body=AD_THUMBS[path.name], content_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})
    return web.FileResponse(path, headers={'Cache-Control': 'private, max-age=86400',
                                           'Content-Disposition': f'attachment; filename="{path.name}"'})


async def ad_zip(request):
    import io
    import zipfile
    try:
        variant = int(request.query.get('v', '1'))
    except ValueError:
        variant = 1
    variant = variant if variant in (1, 2, 3) else 1
    k = (variant - 1) * 3
    names = (adgen.PHOTOS[k:] + adgen.PHOTOS[:k])[:10]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as z:
        for i, n in enumerate(names, 1):
            z.write(adgen.PHOTO_DIR / n, f'{i:02d}-{n}')
    return web.Response(body=buf.getvalue(), content_type='application/zip',
                        headers={'Content-Disposition': f'attachment; filename="avito-foto-v{variant}.zip"'})


async def tasks(request):
    scope = request.query.get('scope', '')
    me = request['user']
    rows = db.task_list(None if scope == 'all' else me['id'])
    return html(ui.tasks_page(rows, db.users(), me, scope=scope, **kw(request)))


async def stats(request):
    days = to_int(request.query.get('days')) or 30
    days = days if days in (7, 30, 90, 365) else 30
    return html(ui.stats_page(db.stats(days), request['user'], **kw(request)))


# ---------------------------------------------------------------- КП
def _kp_service():
    from kp import service
    return service


async def kp_get(request):
    import json
    me = request['user']
    client, params, items, note = None, {}, None, ''
    if request.query.get('client', '').isdigit():
        client = db.client(int(request.query['client']))
    if request.query.get('from', '').isdigit():
        q = db.quote_row(int(request.query['from']))
        if q and q['payload']:
            pl = json.loads(q['payload'])
            params = pl.get('params') or {}
            items = pl.get('items')
            note = pl.get('note', '')
            if q['client_id'] and not client:
                client = db.client(q['client_id'])
    return html(ui_kp.kp_page(params, me, client=client, items=items, note=note, recent=db.recent_crm_quotes(), **kw(request)))


async def kp_calc(request):
    if not hmac.compare_digest(request.headers.get('X-CSRF', ''), request['csrf']):
        raise web.HTTPForbidden()
    p = await request.json()
    s = _kp_service()
    try:
        r = s.calculate({k: str(v) for k, v in p.items()})
    except (ValueError, KeyError, TypeError) as exc:
        return web.json_response({'ok': False, 'error': str(exc) or 'Проверьте параметры'})
    from kp import render3d
    mq = render3d.to_query(render3d.from_result(r))
    return web.json_response({'ok': True, 'items': s.items_for(r), 'total': int(round(r['total'])), 'object': s.object_line(r),
                              'model_q': mq, 'model_url': render3d.site_url() + '/model?' + mq})


async def kp_model_png(request):
    # картинка 3D-модели для калькулятора КП (та же, что в PDF и у клиента по ссылке)
    from kp import render3d
    S = render3d.from_query(request.query)
    try:
        data = await asyncio.to_thread(render3d.png, S, 1200, 800)
    except Exception:
        log.exception('model.png failed')
        raise web.HTTPInternalServerError(text='render failed')
    return web.Response(body=data, content_type='image/png', headers={'Cache-Control': 'private, max-age=86400'})


async def kp_make(request):
    import json
    d = await request.post()
    me = request['user']
    s = _kp_service()
    try:
        params = json.loads(d.get('params_json') or '{}')
        items = [(str(l)[:90], int(a), 1 if len(x) and x[0] else 0) for l, a, *x in json.loads(d.get('items_json') or '[]')]
        if not items:
            raise ValueError('Нет позиций')
        r = s.calculate({k: str(v) for k, v in params.items()})
    except (ValueError, KeyError, TypeError) as exc:
        back('/kp', f'Не получилось: {exc}')
    note = d.get('note', '').strip()[:600]
    name = d.get('client_name', '').strip()[:60]
    mode = d.get('client_mode', 'none')
    cid = None
    if mode == 'existing' and d.get('client_id', '').isdigit() and db.client(int(d['client_id'])):
        cid = int(d['client_id'])
    elif mode == 'new' and (name or d.get('client_phone', '').strip()):
        phone = d.get('client_phone', '').strip()[:30]
        dup = db.find_by_phone(phone) if phone else None
        if dup and dup['stage'] != 'won':
            cid = dup['id']
        else:
            cid = db.create_client(name or 'Без имени', phone, d.get('source', 'other'), me['id'], me['id'], obj=s.object_line(r))
    number = 'K' + secrets.token_hex(3).upper()
    total = sum(a for _, a, _ in items)
    payload = {'params': params, 'items': [[l, a, c] for l, a, c in items], 'note': note, 'client_name': name,
               'valid_until': (__import__('datetime').datetime.now() + __import__('datetime').timedelta(days=3)).strftime('%d.%m.%Y')}
    summary = s.summary(r) + '\n' + '\n'.join(f'{l}: {db.rub(a)}' for l, a, _ in items) + (f'\nКомментарий: {note}' if note else '')
    qid = db.save_crm_quote(cid, number, total, summary, payload, me['id'])
    if cid:
        cl = db.client(cid)
        if not cl['object']:
            db.update_client(cid, me['id'], object=s.object_line(r))
        if d.get('to_quote_stage') or mode == 'new':
            if cl['stage'] in ('new', 'contacted', 'discuss'):
                db.set_stage(cid, 'quote', me['id'])
    back(f'/kp/{qid}', 'КП сформировано')


async def kp_view(request):
    import json
    q = db.quote_row(int(request.match_info['id']))
    if not q or not q['payload']:
        raise web.HTTPNotFound(text='КП не найдено')
    payload = json.loads(q['payload'])
    model_q = ''
    try:
        from kp import render3d
        model_q = render3d.to_query(render3d.from_result(_kp_service().calculate({k: str(v) for k, v in (payload.get('params') or {}).items()})))
    except Exception:
        pass
    return html(ui_kp.kp_done_page(q, payload, request['user'], model_q=model_q, **kw(request)))


async def kp_pdf(request):
    import json
    q = db.quote_row(int(request.match_info['id']))
    if not q or not q['payload']:
        raise web.HTTPNotFound(text='КП не найдено')
    pl = json.loads(q['payload'])
    s = _kp_service()
    data, _ = await asyncio.to_thread(s.build_pdf, pl['params'], [(l, a) for l, a, *_ in pl['items']], q['number'],
                                      pl.get('client_name') or '', pl.get('note', ''), pl.get('valid_until', ''))
    fname = f'Gromov-Les-KP-GL-{q["number"]}.pdf'
    return web.Response(body=data, content_type='application/pdf',
                        headers={'Content-Disposition': f'inline; filename="{fname}"', 'Cache-Control': 'private, no-store'})


# ---------------------------------------------------------------- настройки
async def settings(request):
    me = request['user']
    bot_name = request.app.get('bot_username', '')
    code = db.tg_code(me['id']) if bot_name and not me['tg_chat'] else ''
    link = f'https://t.me/{bot_name}?start={code}' if code else ''
    k = kw(request)
    k['tgwarn'] = False
    return html(ui.settings_page(db.users(active_only=False), me, bot_name=bot_name, code_link=link, code=code, **k))


async def tg_status(request):
    u = db.user(request['user']['id'])
    return web.json_response({'linked': bool(u and u['tg_chat'])}, headers={'Cache-Control': 'no-store'})


async def tg_qr(request):
    """QR-код ссылки на бот — удобно отсканировать телефоном, если CRM открыта на компьютере."""
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    bot_name = request.app.get('bot_username', '')
    if not bot_name:
        raise web.HTTPNotFound()
    w = QrCodeWidget(f'https://t.me/{bot_name}?start={db.tg_code(request["user"]["id"])}')
    b = w.getBounds()
    size = 200
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
    d.add(w)
    return web.Response(body=renderSVG.drawToString(d).encode(), content_type='image/svg+xml', headers={'Cache-Control': 'no-store'})


async def settings_tg(request):
    """Отвязать текущий Telegram, чтобы подключить другой аккаунт."""
    db.unlink_tg(request['user']['id'])
    raise web.HTTPSeeOther('/settings#tg')


async def settings_password(request):
    d = await request.post()
    if len(d.get('password', '')) < 8:
        back('/settings', 'Пароль — минимум 8 символов')
    db.set_password(request['user']['id'], d['password'])
    raise web.HTTPSeeOther('/login')


def admin_only(request):
    if request['user']['role'] != 'admin':
        raise web.HTTPForbidden(text='Только для администратора')


async def settings_users(request):
    admin_only(request)
    d = await request.post()
    login_ = d.get('login', '').strip().lower()
    if not login_ or len(d.get('password', '')) < 8 or not d.get('name', '').strip():
        back('/settings', 'Заполните имя, логин и пароль (от 8 символов)')
    try:
        db.add_user(login_, d['name'], d['password'], 'admin' if d.get('role') == 'admin' else 'manager')
    except Exception:
        back('/settings', 'Такой логин уже есть')
    back('/settings', f'Сотрудник добавлен. Передайте ему логин {login_} и пароль')


async def settings_toggle(request):
    admin_only(request)
    uid = int(request.match_info['id'])
    u = db.user(uid)
    if u and uid != request['user']['id']:
        db.set_active(uid, not u['active'])
    back('/settings')


# ---------------------------------------------------------------- API для калькулятора и ботов
async def api_lead(request):
    key = os.getenv('CRM_API_KEY', '')
    key = key.strip()
    if not key or not hmac.compare_digest(request.headers.get('X-CRM-Key', '').strip(), key):
        _STATE['lead_rejected'] = time.time()
        log.warning('Lead rejected: %s', 'CRM_API_KEY not set' if not key else 'wrong X-CRM-Key')
        return web.json_response({'ok': False, 'error': 'forbidden'}, status=403)
    try:
        p = await request.json()
    except ValueError:
        return web.json_response({'ok': False, 'error': 'bad json'}, status=400)
    if not isinstance(p, dict) or not (p.get('phone') or p.get('name')):
        return web.json_response({'ok': False, 'error': 'name or phone required'}, status=400)
    cid, is_new = db.ingest_lead(p)
    db.meta_set('last_lead', str(time.time()))
    asyncio.create_task(tgbot.notify_lead(request.app, cid, is_new, p))
    return web.json_response({'ok': True, 'client_id': cid, 'new': is_new})


async def health(request):
    def ago(ts):
        return int((time.time() - float(ts)) / 60) if ts else None
    return web.json_response({'status': 'ok', 'telegram': request.app.get('bot_status', 'disabled'),
                              'api_key_set': bool(os.getenv('CRM_API_KEY', '').strip()),
                              'telegram_linked': len(db.tg_users()),
                              'telegram_last_try': (lambda v: __import__('json').loads(v) if v else None)(db.meta_get('tg_last_try')),
                              'last_lead_min_ago': ago(db.meta_get('last_lead')),
                              'last_rejected_min_ago': ago(_STATE.get('lead_rejected'))})


async def static(request):
    name = request.match_info['name']
    path = ROOT / 'static' / name
    if '/' in name or not path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={'Cache-Control': 'public, max-age=86400'})


def make_app():
    db.init()
    app = web.Application(middlewares=[auth], client_max_size=2 * 1024 * 1024)
    app['fails'] = {}
    r = app.router
    r.add_get('/login', login_get); r.add_post('/login', login_post); r.add_post('/logout', logout)
    r.add_get('/', board); r.add_get('/c/{id:\\d+}', client_get)
    r.add_post('/c/{id:\\d+}/edit', client_edit); r.add_post('/c/{id:\\d+}/stage', client_stage)
    r.add_post('/c/{id:\\d+}/note', client_note); r.add_post('/c/{id:\\d+}/task', client_task)
    r.add_post('/c/{id:\\d+}/touch', client_touch); r.add_post('/c/{id:\\d+}/take', client_take); r.add_post('/ui/touch/{id:\\d+}', api_touch)
    r.add_post('/ui/stage/{id:\\d+}', api_stage)
    r.add_post('/t/{id:\\d+}/done', task_done)
    r.add_get('/clients/new', new_get); r.add_post('/clients/new', new_post)
    r.add_get('/avito-ad', ad_get); r.add_get('/ad/photo/{name}', ad_photo); r.add_get('/ad/photos.zip', ad_zip)
    r.add_get('/clients/avito', avito_get); r.add_post('/clients/avito', avito_post); r.add_post('/ui/avito-parse', avito_parse)
    r.add_get('/tasks', tasks); r.add_get('/stats', stats)
    r.add_get('/settings', settings); r.add_post('/settings/tg', settings_tg); r.add_get('/ui/tg-status', tg_status); r.add_get('/settings/tg-qr.svg', tg_qr); r.add_post('/settings/password', settings_password)
    r.add_post('/settings/users', settings_users); r.add_post('/settings/users/{id:\\d+}/toggle', settings_toggle)
    r.add_get('/kp/model.png', kp_model_png); r.add_get('/kp', kp_get); r.add_post('/kp/calc', kp_calc); r.add_post('/kp/make', kp_make)
    r.add_get('/kp/{id:\\d+}', kp_view); r.add_get('/kp/{id:\\d+}.pdf', kp_pdf)
    r.add_post('/api/lead', api_lead); r.add_get('/health', health)
    r.add_get('/static/{name}', static)
    app.cleanup_ctx.append(tgbot.lifecycle)
    return app


if __name__ == '__main__':
    web.run_app(make_app(), host='0.0.0.0', port=int(os.getenv('PORT', '80')), access_log=None)
