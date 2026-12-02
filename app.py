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
import ui_contract
from kp.contract import FIELDS as _CT_FIELDS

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
    r = web.Response(text=text, content_type='text/html', status=status)
    r.enable_compression()      # страницы CRM сжимаются (gzip) — быстрее на мобильном интернете
    return r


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
    found = db.find_by_avito_any(args.get('q', ''))
    if len(found) == 1:                       # вставили ссылку на чат Авито — сразу карточка клиента
        raise web.HTTPSeeOther(f'/c/{found[0]["id"]}')
    args['avito_q'] = '1' if db.avito_token(args.get('q', '')) else ''
    args['avito_n'] = len(found)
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
    return html(ui.avito_page(db.users(), request['user'], link=request.query.get('link', '')[:400], **kw(request)))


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
    from kp import render3d, roofcalc
    mq = render3d.to_query(render3d.from_result(r))
    roof = roofcalc.calc(r['L'], r['W'], r.get('floors', 1), r.get('ridge') or 0, p)
    return web.json_response({'ok': True, 'roof': roof, 'items': s.items_for(r), 'total': int(round(r['total'])), 'object': s.object_line(r),
                              'model_q': mq, 'model_url': render3d.pretty_url(render3d.site_url() + '/model?' + mq),
                              'staff_q': render3d.staff_query(render3d.staff_from(r, p))})


RC_KEYS = ('L', 'W', 'floors', 'ridge', 'roof_ridge', 'roof_over', 'roof_rate', 'roof_area', 'lumber_parts',
           'lumber_m3_roof', 'lumber_m3_floor', 'lumber_m3_ceiling', 'lumber_m3', 'lumber_price', 'lumber_sum',
           'roof_type', 'roof_ver', 'ver_floor', 'extension_mode', 'extension_side', 'veranda_length')


def roof_type_text(p):
    """«двускатная» / «односкатная, единая над срубом и верандой» — в договор (п. «Тип и форма крыши»)."""
    from kp import roofcalc
    vr = roofcalc.veranda(p or {})
    return ('односкатная' if (p or {}).get('roof_type') == 'shed' else 'двускатная') + \
        (', единая над срубом и верандой' if vr['vl'] and vr['roof'] else '')


async def roof_calc_api(request):
    # кровельные работы и пиломатериалы для формы договора (та же методика, что в КП) — только для сотрудников
    from kp import roofcalc
    q = {k: request.query.get(k, '') for k in RC_KEYS}
    L, W = roofcalc._f(q['L'], 0), roofcalc._f(q['W'], 0)
    if not (L >= 1 and W >= 1):
        return web.json_response({'ok': False, 'error': 'Нет размеров сруба — откройте «Свои значения» и укажите длину и ширину.'})
    try:
        roof = roofcalc.calc(L, W, 2 if q['floors'] == '2' else 1, roofcalc._f(q['ridge'], 0), q)
    except (ValueError, ZeroDivisionError):
        return web.json_response({'ok': False, 'error': 'Проверьте значения'})
    return web.json_response({'ok': True, 'roof': roof})


async def kp_staff_png(request):
    # 3D «для нас» (только сотрудники): снаружи с крышей / сверху без крыши — пол и потолок; проёмы двери и окон
    from kp import render3d
    S = render3d.from_query(request.query)
    if not S.get('staff'):
        raise web.HTTPBadRequest()
    try:
        data = await asyncio.to_thread(render3d.staff_png, S, request.query.get('view', 'out'), 1200, 800)
    except Exception:
        log.exception('staff.png failed')
        raise web.HTTPInternalServerError()
    return web.Response(body=data, content_type='image/png', headers={'Cache-Control': 'private, max-age=86400'})


async def kp_staff_3d(request):
    # вращаемая 3D «для нас» (только сотрудники): страница с three.js; геометрия — /kp/staff3d.bin
    from kp import render3d
    S = render3d.from_query(request.query)
    if not S.get('staff'):
        raise web.HTTPBadRequest(text='Нет параметров модели — откройте из КП')
    return html(ui_kp.staff_3d_page(S, embed=request.query.get('embed') == '1'))


async def kp_staff_bin(request):
    from kp import render3d
    S = render3d.from_query(request.query)
    if not S.get('staff'):
        raise web.HTTPBadRequest()
    gz = 'gzip' in request.headers.get('Accept-Encoding', '')
    try:
        data = await asyncio.to_thread(render3d.staff_mesh_gz if gz else render3d.staff_mesh_bytes, S)
    except Exception:
        log.exception('staff3d.bin failed')
        raise web.HTTPInternalServerError()
    hd = {'Cache-Control': 'private, max-age=86400', 'Vary': 'Accept-Encoding'}
    if gz:
        hd['Content-Encoding'] = 'gzip'
    return web.Response(body=data, content_type='application/octet-stream', headers=hd)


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
    model_q, text, staff_q = '', '', ''
    try:
        from kp import render3d
        s = _kp_service()
        r = s.calculate({k: str(v) for k, v in (payload.get('params') or {}).items()})
        model_q = render3d.to_query(render3d.from_result(r))
        try:
            staff_q = render3d.staff_query(render3d.staff_from(r, {k: str(v) for k, v in (payload.get('params') or {}).items()}))
        except Exception:
            staff_q = ''
        text = s.client_text(r, payload.get('items', []), payload.get('client_name') or '',
                             payload.get('valid_until') or '', render3d.site_url() + '/model?' + model_q, payload.get('note') or '')
    except Exception:
        log.exception('kp text failed')
    return html(ui_kp.kp_done_page(q, payload, request['user'], model_q=model_q, text=text, staff_q=staff_q, **kw(request)))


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


# ---------------------------------------------------------------- договоры
CT_FIELDS = [k for k, _, _ in _CT_FIELDS]


def _ct_items(data):
    from kp import contract as K
    return K.ct_items(data)


def _quote_for(q):
    import json
    pl = json.loads(q['payload']) if q and q['payload'] else None
    if not pl:
        return None, None, None
    s = _kp_service()
    try:
        r = s.calculate({k: str(v) for k, v in pl['params'].items()})
    except (ValueError, KeyError, TypeError):
        r = None
    from kp import roofcalc
    items = [(str(l), int(a)) for l, a, *_ in pl.get('items', [])]
    # кровельные работы и пиломатериалы из КП идут в договор отдельно (крыша — п. 5.1, пиломатериалы — доп. работы)
    items, pl['_roof'], pl['_lumber'] = roofcalc.split_items(items)
    return pl, r, items


async def contract_new(request):
    import json
    from datetime import datetime, timedelta
    from kp import contract as K
    me = request['user']
    qd = request.query
    ct = db.contract_row(int(qd['from'])) if qd.get('from', '').isdigit() else None
    if ct:
        data = json.loads(ct['data'])
        q = db.quote_row(ct['quote_id']) if ct['quote_id'] else None
        cl = db.client(ct['client_id'])
        items = [(str(l), int(a)) for l, a in data.get('items') or []]
        r = None
        if data.get('params'):
            try:
                r = _kp_service().calculate(data['params'])
            except (ValueError, KeyError, TypeError):
                r = None
        v = dict(data)
    else:
        q = db.quote_row(int(qd['quote'])) if qd.get('quote', '').isdigit() else None
        if not q and qd.get('client', '').isdigit():
            q = next((x for x in db.quotes(int(qd['client'])) if x['payload']), None)
            q = db.quote_row(q['id']) if q else None
        if not q or not q['payload'] or not q['client_id']:
            back(f'/c/{qd["client"]}' if qd.get('client', '').isdigit() else '/', 'Сначала сделайте КП для клиента — договор собирается из него')
        cl = db.client(q['client_id'])
        pl, r, items = _quote_for(q)
        prev = db.client_contracts(cl['id'])
        v = {k: '' for k in CT_FIELDS}
        if prev:  # паспорт и адреса — из прошлого договора этого клиента
            pd = json.loads(prev[0]['data'])
            for k in ('fio', 'birth', 'passport', 'passport_by', 'passport_date', 'reg_addr', 'phone', 'obj_addr', 'wood'):
                v[k] = pd.get(k, '')
        v['fio'] = v['fio'] or (cl['name'] if len((cl['name'] or '').split()) >= 2 else '')
        v['phone'] = v['phone'] or cl['phone'] or ''
        v['obj_addr'] = v['obj_addr'] or cl['city'] or ''
        dl = next((a for l, a in items if l.startswith('Доставка')), 0)
        v['delivery_mode'] = 'own' if dl else 'pickup'
        v['delivery_cost'] = str(dl or '')
        v['assembly'] = '1' if any(l.startswith('Сборка') and a for l, a in items) else ''
        v['price'] = str(sum(a for _, a in items) + pl['_roof'] + pl['_lumber'])
        v['adv_items'] = [l for l, a in items if str(l).startswith(K.ADV_PREFIX)]
        v['advance'] = str(K.advance_for(K.advance_base(items)))
        v['number'] = db.next_contract_number()
        v['date'] = datetime.now().strftime('%d.%m.%Y')
        v['deadline'] = (datetime.now() + timedelta(days=30)).strftime('%d.%m.%Y')
        v['extras'] = []
        if pl['_roof']:
            v.update(roof='1', roof_price=str(pl['_roof']), roof_type=roof_type_text(pl.get('params') or {}))
        if pl['_lumber']:
            from kp import roofcalc
            rc = roofcalc.from_params(pl.get('params') or {})
            v['extras'] = [{'kind': 'lumber', 'name': 'Пиломатериалы', 'price': str(pl['_lumber']),
                            'desc': rc['lumber_desc'] if rc else ''}]
    if not cl:
        raise web.HTTPNotFound(text='Клиент не найден')
    if r:
        v['_geo'] = {'L': r.get('L'), 'W': r.get('W'), 'floors': r.get('floors', 1), 'ridge': r.get('ridge') or 0}
    if not ct:   # свои значения крыши и пиломатериалов из КП
        pp = (pl or {}).get('params') or {}
        if r and (r.get('delivery') or {}).get('distance'):
            v['delivery_km'] = str(int(r['delivery']['distance']))
        v['rc'] = {k: str(pp.get(k) or '') for k in RC_KEYS if k not in ('L', 'W', 'floors', 'ridge')}
        if pp and 'roof_ver' not in pp:   # КП до 02.12 — крыша считалась только над срубом
            v['rc']['roof_ver'] = '0'
    if q is None:
        q = {'id': ct['quote_id'] if ct else '', 'number': ''}
    obj_line = _kp_service().object_line(r) if r else ''
    return html(ui_contract.contract_form(cl, q, items, obj_line, v, me, contract_id=ct['id'] if ct else None, **kw(request)))


async def contract_make(request):
    import json
    from kp import contract as K
    d = await request.post()
    me = request['user']
    cid = int(d.get('client_id') or 0)
    cl = db.client(cid) if cid else None
    if not cl:
        back('/', 'Клиент не найден')
    ctid = int(d['contract_id']) if d.get('contract_id', '').isdigit() else None
    old = db.contract_row(ctid) if ctid else None
    if old:
        od = json.loads(old['data'])
        params, items, qid = od.get('params'), od.get('items'), old['quote_id']
    else:
        qid = int(d['quote_id']) if d.get('quote_id', '').isdigit() else None
        q = db.quote_row(qid) if qid else None
        if not q or q['client_id'] != cid:
            back(f'/c/{cid}', 'КП не найдено')
        pl, _, its = _quote_for(q)
        params, items = (pl or {}).get('params'), [[l, a] for l, a in (its or [])]
    # суммы позиций КП можно поправить в форме договора
    labels, amounts = d.getall('item_label', []), d.getall('item_amount', [])
    known = {str(l) for l, _ in (items or [])} | {'Сборка сруба'}
    if items and len(labels) == len(amounts) and all(str(l) in known for l in labels):
        items = [[str(l), to_int(a)] for l, a in zip(labels, amounts)]
    data = {k: str(d.get(k, '')).strip()[:400] for k in CT_FIELDS}
    data['rc'] = {k: str(d.get('rc_' + k, '')).strip()[:40] for k in RC_KEYS}
    data['assembly'] = '1' if d.get('assembly') else ''
    data['roof'] = '1' if d.get('roof') else ''
    for k in ('price', 'advance', 'delivery_cost', 'roof_price', 'srub_cost'):
        data[k] = str(to_int(d.get(k)))
    data['srub_cost'] = str(K.srub_cost(items or []))
    labels_set = {str(l) for l, _ in (items or [])}
    data['adv_items'] = [x for x in d.getall('adv_item', []) if x in labels_set]
    data['adv_base'] = str(K.advance_base(items or [], data['adv_items']))
    data['delivery_km'] = str(to_int(d.get('delivery_km')) or '')
    if not to_int(data['advance']):
        data['advance'] = str(K.advance_for(int(data['adv_base'])))
    # площадь крыши и ставка — в текст договора (п. 5.1), если цена кровельных работ = площадь × ставка
    data['roof_area'] = data['roof_rate'] = ''
    if data['roof']:
        from kp import roofcalc
        rq = data['rc']
        L, W = roofcalc._f(rq.get('L'), 0), roofcalc._f(rq.get('W'), 0)
        if L >= 1 and W >= 1:
            try:
                R = roofcalc.calc(L, W, 2 if rq.get('floors') == '2' else 1, roofcalc._f(rq.get('ridge'), 0), rq)
                if R['rate'] and abs(round(R['area'] * R['rate']) - to_int(data['roof_price'])) <= 1 and not R['roof_own']:
                    data['roof_area'], data['roof_rate'] = str(R['area']), str(R['rate'])
            except (ValueError, ZeroDivisionError, KeyError):
                pass
    data['extras'] = [{'kind': k, 'name': n.strip()[:200], 'desc': ds.strip()[:400], 'price': to_int(pr)}
                      for k, n, ds, pr in zip(d.getall('extra_kind', []), d.getall('extra_name', []),
                                              d.getall('extra_desc', []), d.getall('extra_price', [])) if n.strip()]
    data['params'], data['items'] = params, items
    number = data['number'] or db.next_contract_number()
    data['number'] = number
    new_id = db.save_contract(cid, qid, number, to_int(data['price']), data, me['id'], ctid)
    if d.get('to_stage') and cl['stage'] in ('new', 'contacted', 'discuss', 'quote', 'meeting'):
        db.set_stage(cid, 'contract', me['id'])
    back(f'/contract/{new_id}', 'Договор сформирован')


def _ct_load(request):
    import json
    ct = db.contract_row(int(request.match_info['id']))
    if not ct:
        raise web.HTTPNotFound(text='Договор не найден')
    return ct, json.loads(ct['data'])


async def contract_view(request):
    ct, data = _ct_load(request)
    return html(ui_contract.contract_done_page(ct, data, db.client(ct['client_id']), request['user'], items=_ct_items(data), **kw(request)))


async def contract_paid(request):
    from kp import contract as K
    ct, data = _ct_load(request)
    d = await request.post()
    key = d.get('key', '')
    pay = {k: (lab, amt) for k, lab, _, amt in K.pay_schedule(data, _ct_items(data))}
    if key not in pay:
        back(f'/contract/{ct["id"]}', 'Неизвестный платёж')
    db.contract_paid(ct['id'], key, pay[key][0], pay[key][1], d.get('on') == '1', request['user']['id'])
    back(d.get('back') if str(d.get('back', '')).startswith('/c/') else f'/contract/{ct["id"]}',
         'Оплата отмечена' if d.get('on') == '1' else 'Отметка снята')


def _docx_response(body, name):
    from urllib.parse import quote
    ascii_name = ''.join(ch if ch.isascii() and (ch.isalnum() or ch in '-_.') else '_' for ch in name)
    return web.Response(body=body, content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                        headers={'Content-Disposition': f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(name)}',
                                 'Cache-Control': 'private, no-store'})


def _ct_r(data):
    if not data.get('params'):
        return None
    try:
        return _kp_service().calculate({k: str(v) for k, v in data['params'].items()})
    except (ValueError, KeyError, TypeError):
        return None


def _surname(data):
    return (str(data.get('fio') or '').split() or ['клиент'])[0]


async def contract_docx(request):
    from kp import contract as K, render3d
    ct, data = _ct_load(request)
    r = _ct_r(data)
    png, url = None, ''
    if r:
        try:  # 3D-модель — Приложение № 2 (ориентир для ручной рубки)
            png = await asyncio.to_thread(render3d.result_png, r, 1200, 800)
            url = render3d.site_url() + '/model?' + render3d.to_query(render3d.from_result(r))
        except Exception:
            log.exception('contract model render failed')
    body = await asyncio.to_thread(K.build_docx, data, r, _ct_items(data), png, url)
    return _docx_response(body, f'Договор {ct["number"]} {_surname(data)}.docx')


async def contract_act(request):
    from kp import contract as K
    ct, data = _ct_load(request)
    kind = request.match_info['kind']
    if kind not in K.ACT_KINDS:
        raise web.HTTPNotFound(text='Нет такого акта')
    body = await asyncio.to_thread(K.build_act_docx, data, kind)
    return _docx_response(body, f'{K.ACT_KINDS[kind]} {ct["number"]} {_surname(data)}.docx')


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
                              'last_rejected_min_ago': ago(_STATE.get('lead_rejected')),
                              'avito_mail': (request.app.get('avito_mail') or {}).get('status', 'off'),
                              'avito_mail_checked_min_ago': ago((request.app.get('avito_mail') or {}).get('checked')),
                              'site': (request.app.get('site') or {}).get('status', 'off'),
                              'site_checked_min_ago': ago((request.app.get('site') or {}).get('checked')),
                              'avito_last_min_ago': ago((lambda v: __import__('json').loads(v)['t'] if v else None)(db.meta_get('avito_last')))})


async def static(request):
    name = request.match_info['name']
    path = ROOT / 'static' / name
    if '/' in name or not path.is_file():
        raise web.HTTPNotFound()
    if path.suffix in ('.js', '.css', '.svg') and 'gzip' in request.headers.get('Accept-Encoding', ''):
        body = _GZ.get(name)
        mt = path.stat().st_mtime
        if not body or body[0] != mt:     # сжимаем один раз, держим в памяти (three.js 690 КБ → ~175 КБ)
            import gzip
            body = _GZ[name] = (mt, gzip.compress(path.read_bytes(), 6))
        ct = {'.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml'}[path.suffix]
        return web.Response(body=body[1], headers={'Content-Type': ct + '; charset=utf-8', 'Content-Encoding': 'gzip',
                                                   'Vary': 'Accept-Encoding', 'Cache-Control': 'public, max-age=604800'})
    return web.FileResponse(path, headers={'Cache-Control': 'public, max-age=86400'})


_GZ = {}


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
    r.add_get('/kp/model.png', kp_model_png); r.add_get('/kp/staff.png', kp_staff_png); r.add_get('/kp/3d', kp_staff_3d); r.add_get('/kp/staff3d.bin', kp_staff_bin); r.add_get('/kp', kp_get); r.add_post('/kp/calc', kp_calc); r.add_post('/kp/make', kp_make)
    r.add_get('/kp/{id:\\d+}', kp_view); r.add_get('/kp/{id:\\d+}.pdf', kp_pdf)
    r.add_get('/roofcalc', roof_calc_api); r.add_get('/contract/new', contract_new); r.add_post('/contract/make', contract_make)
    r.add_get('/contract/{id:\\d+}', contract_view); r.add_get('/contract/{id:\\d+}.docx', contract_docx)
    r.add_get('/contract/{id:\\d+}/act/{kind}.docx', contract_act)
    r.add_post('/contract/{id:\\d+}/paid', contract_paid)
    r.add_post('/api/lead', api_lead); r.add_get('/health', health)
    r.add_get('/static/{name}', static)
    app.cleanup_ctx.append(tgbot.lifecycle)
    return app


if __name__ == '__main__':
    web.run_app(make_app(), host='0.0.0.0', port=int(os.getenv('PORT', '80')), access_log=None)
