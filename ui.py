"""HTML-страницы CRM (без шаблонизатора: f-строки + экранирование).

Внимание: Amvera — Python 3.11, поэтому внутри выражений f-строк нельзя использовать
обратную косую черту и те же кавычки, что снаружи.
"""
import json
import urllib.parse
from datetime import datetime, timedelta
from html import escape as e

import db
import msgs

LOGO = ('<svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true"><path d="M4 26 16 6l12 20z" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M9 26h14M11 21h10M13 16h6" stroke="currentColor" stroke-width="2"/></svg>')

MAX_ICON = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12 2.5C6.8 2.5 2.6 6.4 2.6 11.3c0 2.6 1.2 4.9 3.1 6.5'
            'l-.6 3.4 3.6-1.7c1 .3 2.1.4 3.3.4 5.2 0 9.4-3.9 9.4-8.6S17.2 2.5 12 2.5Zm-3.6 11.9H6.9V8.2h1.5v6.2Zm4.3 0h-1.5V8.2h1.5v6.2Zm4.4 0h-1.5V8.2h1.5v6.2Z"/></svg>')

STAGE_COLORS = {'new': '#b07a3c', 'contacted': '#8a8f4a', 'discuss': '#6f8a52', 'quote': '#4f7a5c', 'meeting': '#3f6e6a',
                'contract': '#2f5f4a', 'production': '#5a4a32', 'delivery': '#7a5a2f', 'won': '#3f7a3a', 'lost': '#a2583f'}

KIND_LABELS = [('all', 'Всё'), ('note', 'Заметки'), ('touch', 'Связь'), ('quote', 'КП'), ('stage', 'Этапы'), ('task', 'Задачи')]
KIND_GROUP = {'note': 'note', 'touch': 'touch', 'lead': 'touch', 'avito': 'touch', 'quote': 'quote', 'stage': 'stage', 'task': 'task', 'task_done': 'task'}
KIND_ICON = {'note': '✎', 'touch': '✉', 'lead': '★', 'avito': 'А', 'quote': '₽', 'stage': '➜', 'task': '⏰', 'task_done': '✓', 'system': '•'}


def initials(name):
    parts = (name or '').split()
    return ''.join(p[0] for p in parts[:2]).upper() or '—'


def ago(ts):
    if not ts:
        return ''
    s = max(0, db.now() - float(ts))
    if s < 90:
        return 'только что'
    if s < 3600:
        return f'{int(s // 60)} мин назад'
    if s < 86400:
        return f'{int(s // 3600)} ч назад'
    d = int(s // 86400)
    return f'{d} дн назад' if d < 30 else db.fmt_dt(ts, False)


def days_in(ts):
    if not ts:
        return 0
    return int(max(0, db.now() - float(ts)) // 86400)


def col(row, key, default=None):
    return row[key] if key in row.keys() and row[key] is not None else default


def hidden(csrf):
    return f'<input type="hidden" name="csrf" value="{csrf}">'


def panel(title, body, icon='', actions='', cls='', pid=''):
    ic = f'<span class="pi">{icon}</span>' if icon else ''
    idattr = f' id="{pid}"' if pid else ''
    return (f'<section class="panel {cls}"{idattr}><header class="ph"><h2>{ic}{title}</h2>'
            f'<div class="pa">{actions}</div></header><div class="pb">{body}</div></section>')


def page(title, body, user=None, active='', csrf='', overdue=0, flash='', tgwarn=False):
    nav = banner = ''
    if user:
        items = [('board', '/', 'Воронка', '▦'), ('tasks', '/tasks', 'Задачи', '✓'), ('kp', '/kp', 'КП', '₽'), ('ad', '/avito-ad', 'Авито', 'А'),
                 ('new', '/clients/new', 'Клиент', '+'), ('stats', '/stats', 'Статистика', '∑'), ('settings', '/settings', 'Настройки', '⚙')]
        links = ''
        for key, href, label, ic in items:
            badge = f'<b class="badge">{overdue}</b>' if key == 'tasks' and overdue else ''
            on = ' class="on"' if active == key else ''
            links += f'<a href="{href}"{on}><span class="ic">{ic}</span><span>{label}</span>{badge}</a>'
        nav = (f'<header class="top"><a class="brand" href="/">{LOGO}<span>Громов Лес <i>CRM</i></span></a>'
               f'<nav class="nav">{links}</nav>'
               '<form class="gsearch desk" method="get" action="/"><input type="search" name="q" placeholder="Поиск: имя, телефон, ссылка Авито…" autocomplete="off"></form>'
               f'<form method="post" action="/logout" class="who">{hidden(csrf)}'
               f'<span class="avatar" title="{e(user["name"])}">{e(initials(user["name"]))}</span><span class="who-n desk">{e(user["name"])}</span>'
               '<button class="link">Выйти</button></form></header>')
        if tgwarn:
            banner = ('<div class="tgwarn"><span>🔔 <b>Подключите Telegram</b> — туда будут приходить новые заявки и напоминания о задачах.</span>'
                      '<a class="btn sm primary" href="/settings#tg">Подключить</a></div>')
    fl = f'<div class="flash">{e(flash)}</div>' if flash else ''
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow"><meta name="theme-color" content="#24382b">
<title>{e(title)} · Громов Лес CRM</title><link rel="stylesheet" href="/static/app.css?v=43"></head>
<body data-csrf="{csrf}">{nav}<main class="wrap">{banner}{fl}{body}</main><script src="/static/app.js?v=39"></script></body></html>'''


def login_page(error=''):
    err = f'<div class="err">{e(error)}</div>' if error else ''
    body = f'''<div class="login"><div class="login-card">
<div class="login-logo">{LOGO}<div><b>Громов Лес</b><span>CRM · заявки и клиенты</span></div></div>
{err}
<form method="post" action="/login"><label>Логин<input name="login" autocomplete="username" autofocus required></label>
<label>Пароль<input name="password" type="password" autocomplete="current-password" required></label>
<button class="btn primary wide">Войти</button></form></div></div>'''
    return page('Вход', body)


def source_badge(src):
    return f'<span class="src src-{e(src or "other")}">{e(db.SOURCES.get(src, "Другое"))}</span>'


def due_badge(ts, title=''):
    if not ts:
        return ''
    late = ts < db.now()
    cls = 'late' if late else 'today' if db.msk(ts).date() == datetime.now(db.MSK).date() else ''
    t = f' · {e(title)}' if title else ''
    return f'<span class="due {cls}">{"🔴" if late else "⏰"} {e(db.fmt_dt(ts))}{t}</span>'


def max_button(phone, link='', cls='btn max', label='Написать в MAX', cid=None):
    """Ссылки на чат MAX по номеру не существует: если ссылки на профиль клиента нет,
    кнопка копирует номер и открывает MAX — там «Найти по номеру» → вставить."""
    if not phone and not link:
        return ''
    c = f' data-cid="{cid}"' if cid else ''
    return (f'<button type="button" class="{cls}" data-max-phone="{e(phone or "")}" data-max-link="{e(link or "")}"{c}>'
            f'{MAX_ICON}<span>{e(label)}</span></button>')


# ---------------------------------------------------------------- воронка
def board_page(cols, users, args, user=None, summary=None, **kw):
    q = args.get('q', '')
    owner = args.get('owner', '')
    source = args.get('source', '')
    me_id = str(user['id']) if user else ''
    opts_owner = ''.join(f'<option value="{u["id"]}"{" selected" if str(u["id"]) == owner else ""}>{e(u["name"])}</option>' for u in users)
    opts_src = ''.join(f'<option value="{k}"{" selected" if k == source else ""}>{e(v)}</option>' for k, v in db.SOURCES.items())
    columns = chips = ''
    for key, name in db.STAGES:
        items = cols.get(key, [])
        total = sum(r['amount'] or 0 for r in items)
        cards = ''.join(card(r) for r in items) or '<div class="empty">Пусто</div>'
        color = STAGE_COLORS.get(key, '#5f7a52')
        chips += f'<a href="#s-{key}" class="sn" style="--c:{color}">{e(name)} <b>{len(items)}</b></a>'
        sum_html = db.rub(total) if total else ''
        columns += (f'<section class="col col-{key}" id="s-{key}" data-stage="{key}" style="--c:{color}"><div class="col-h"><b>{e(name)}</b>'
                    f'<span class="cnt">{len(items)}</span><span class="sum">{sum_html}</span></div><div class="cards">{cards}</div></section>')
    s = summary or {}
    kpis = ''
    if summary:
        kpis = (f'<div class="kpi-strip">'
                f'<a class="k k-new" href="#s-new"><span>Новые заявки</span><b>{s["new"]}</b></a>'
                f'<a class="k {"k-bad" if s["late"] else ""}" href="/tasks"><span>Просроченные задачи</span><b>{s["late"]}</b></a>'
                f'<div class="k {"k-warn" if s["no_task"] else ""}"><span>Клиенты без задачи</span><b>{s["no_task"]}</b></div>'
                f'<div class="k"><span>В работе</span><b>{s["open"]}</b><i>{db.rub(s["open_sum"]) if s["open_sum"] else ""}</i></div></div>')
    mine_on = owner == me_id and me_id
    reset = '<a class="link-reset" href="/">Сбросить</a>' if (q or owner or source) else ''
    av_note = ''
    if args.get('avito_q'):
        av_note = (f'<div class="flash">По этой ссылке Авито найдено клиентов: {args.get("avito_n")} — выберите нужного ниже.</div>' if args.get('avito_n')
                   else '<div class="flash">Клиента с этим чатом Авито в CRM нет. '
                        f'<a class="btn avito" href="/clients/avito?link={urllib.parse.quote(q)}">+ Добавить клиента с Авито</a></div>')
    body = f'''<div class="toolbar"><h1>Воронка продаж</h1>
<a class="btn avito" href="/clients/avito">+ Клиент с Авито</a><a class="btn primary" href="/clients/new">+ Новый клиент</a></div>
{kpis}{av_note}
<form class="filters" method="get"><input type="search" name="q" value="{e(q)}" placeholder="Имя, телефон, город, ссылка на чат Авито…">
<a class="chip{" on" if mine_on else ""}" href="{"/" if mine_on else "/?owner=" + me_id}">Мои клиенты</a>
<select name="owner" onchange="this.form.submit()"><option value="">Все ответственные</option><option value="none"{" selected" if owner == "none" else ""}>Без ответственного</option>{opts_owner}</select>
<select name="source" onchange="this.form.submit()"><option value="">Все источники</option>{opts_src}</select>{reset}</form>
<nav class="stage-nav mob">{chips}</nav>
<p class="hint desk">Перетащите карточку в другую колонку, чтобы сменить этап. Красная полоска — просрочена задача, жёлтая — нет следующего шага.</p>
<div class="board">{columns}</div>'''
    return page('Воронка', body, active='board', user=user, **kw)


def card(r):
    meta = ' · '.join(x for x in (r['object'], r['city']) if x)
    closed = r['stage'] in ('won', 'lost')
    late = r['next_due'] and r['next_due'] < db.now()
    cls = 'late' if late else ('notask' if not r['next_due'] and not closed else '')
    flags = ''
    leads = col(r, 'leads', 0) or 0
    last_lead = col(r, 'last_lead')
    if leads > 1 and last_lead and db.now() - last_lead < 3 * 86400:
        flags += f'<span class="flag flag-rep">🔁 повторная · {e(ago(last_lead))}</span>'
    elif r['stage'] == 'new':
        flags += f'<span class="flag flag-new">новая · {e(ago(r["created"]))}</span>'
    if not closed and r['stage'] != 'new':
        d = days_in(r['stage_changed'])
        if d >= 1:
            flags += f'<span class="flag">{d} дн на этапе</span>'
    foot = due_badge(r['next_due'], r['next_title']) if r['next_due'] else ('' if closed else '<span class="nodue">⚠ нет задачи</span>')
    owner = r['owner_name']
    av = (f'<span class="avatar sm" title="{e(owner)}">{e(initials(owner))}</span>' if owner
          else '<span class="avatar sm none" title="Без ответственного">?</span>')
    return (f'<a class="card {cls}" draggable="true" data-id="{r["id"]}" href="/c/{r["id"]}">'
            f'<div class="card-top"><b>{e(r["name"])}</b>{source_badge(r["source"])}</div>'
            + (f'<div class="flags">{flags}</div>' if flags else '')
            + (f'<div class="card-meta">{e(meta)}</div>' if meta else '')
            + (f'<div class="card-sum">{db.rub(r["amount"])}</div>' if r['amount'] else '')
            + f'<div class="card-foot">{foot}{av}</div></a>')


# ---------------------------------------------------------------- задачи (форма)
def quick_times():
    d = datetime.now(db.MSK)

    def f(x):
        return x.strftime('%Y-%m-%dT%H:%M')
    t = d.replace(second=0, microsecond=0)
    return [('Через час', f(t + timedelta(hours=1))), ('Сегодня 18:00', f(t.replace(hour=18, minute=0) if t.hour < 18 else t + timedelta(hours=2))),
            ('Завтра 10:00', f((t + timedelta(days=1)).replace(hour=10, minute=0))),
            ('Через 3 дня', f((t + timedelta(days=3)).replace(hour=10, minute=0))),
            ('Через неделю', f((t + timedelta(days=7)).replace(hour=10, minute=0)))]


def task_form(action, csrf, users, me, with_client=None):
    times = quick_times()
    btns = ''.join(f'<button type="button" class="chip{" on" if i == 2 else ""}" data-when="{v}">{e(lab)}</button>' for i, (lab, v) in enumerate(times))
    presets = ''.join(f'<button type="button" class="chip" data-title="{e(t)}">{e(t)}</button>'
                      for t in ('Написать клиенту', 'Отправить КП', 'Уточнить размеры', 'Напомнить о КП', 'Пригласить на производство', 'Согласовать доставку'))
    who = ''.join(f'<option value="{u["id"]}"{" selected" if u["id"] == me["id"] else ""}>{e(u["name"])}</option>' for u in users)
    return f'''<form method="post" action="{action}" class="task-form">{hidden(csrf)}
<div class="tf-l">1. Что сделать</div><div class="chips">{presets}</div>
<input name="title" placeholder="Или напишите своё…" required maxlength="200">
<div class="tf-l">2. Когда напомнить в Telegram</div><div class="chips">{btns}</div>
<div class="row"><input type="datetime-local" name="due" value="{times[2][1]}" required title="Точное время">
<select name="user_id" title="Кому">{who}</select></div>
<button class="btn primary">Поставить задачу</button></form>'''


def task_row(t, csrf, show_client=False):
    late = t['due'] < db.now()
    client = ''
    if show_client and t['client_id']:
        st = db.STAGE_NAMES.get(col(t, 'client_stage', ''), '')
        client = (f'<span class="t-cl"><a class="t-client" href="/c/{t["client_id"]}">{e(t["client_name"])}</a>'
                  + (f'<span class="t-stage">{e(st)}</span>' if st else '') + '</span>')
    mx = ''
    if show_client and t['client_id']:
        mx = max_button(col(t, 'client_phone', ''), col(t, 'client_max', ''), 'btn sm max icon-only', 'MAX', t['client_id'])
    return (f'<li class="task{" late" if late else ""}"><form method="post" action="/t/{t["id"]}/done">{hidden(csrf)}'
            f'<button class="check" title="Отметить выполненной">✓</button></form>'
            f'<div class="t-body"><b>{e(t["title"])}</b>{client}'
            f'<span class="t-meta">{"Просрочено · " if late else ""}{e(db.fmt_dt(t["due"]))} · {e(t["user_name"] or "все")}</span></div>{mx}</li>')


# ---------------------------------------------------------------- карточка клиента
def client_page(cl, evs, tasks, qts, users, me, csrf, **kw):
    cid = cl['id']
    order = [k for k, _ in db.STAGES if k != 'lost']
    cur = cl['stage']
    idx = order.index(cur) if cur in order else -1
    nxt = order[idx + 1] if 0 <= idx < len(order) - 1 else None
    phone = cl['phone'] or ''
    max_link = col(cl, 'max_link', '')
    owner_name = next((u['name'] for u in users if u['id'] == cl['owner_id']), None)
    last_total = next((q['total'] for q in qts if q['total']), 0)

    # ---- шапка
    flags = source_badge(cl['source'])
    leads = col(cl, 'leads', 0) or 0
    if leads > 1:
        flags += f'<span class="flag flag-rep">🔁 заявок: {leads}</span>'
    sub = ' · '.join(e(x) for x in (cl['object'], cl['city']) if x)
    phone_html = (f'<button type="button" class="cc-phone copy" data-copy="{e(phone)}" title="Нажмите, чтобы скопировать">{e(phone)} <small>⧉ копировать</small></button>'
                  if phone else '<span class="muted">Телефон не указан</span>')
    last_touch = col(cl, 'last_touch')
    contact_line = (f'Последний контакт: <b>{e(ago(last_touch))}</b>' if last_touch else 'Контактов ещё не было')
    take_btn = (f'<form method="post" action="/c/{cid}/take" class="inline">{hidden(csrf)}'
                '<button class="btn sm primary">✋ Взять себе</button></form>')
    head = f'''<section class="cc-head">
  <div class="cc-who"><div class="cc-av" style="--c:{STAGE_COLORS.get(cur, "#b07a3c")}">{e(initials(cl["name"]))}</div><div class="cc-info">
    <div class="cc-flags">{flags}</div>
    <h1>{e(cl["name"])}</h1>
    {f'<div class="cc-sub">{sub}</div>' if sub else ''}
    {phone_html}
  </div></div>
  <div class="cc-side">
    <div class="cc-stat"><span>Сумма сделки</span><b>{db.rub(cl["amount"]) if cl["amount"] else "—"}</b></div>
    <div class="cc-stat"><span>Ответственный</span><b>{e(owner_name) if owner_name else take_btn}</b></div>
    <div class="cc-stat"><span>Клиент с нами</span><b>{e(db.fmt_dt(cl["created"], False))}</b></div>
  </div>
</section>'''

    # ---- этап
    steps = ''
    for i, k in enumerate(order):
        n = db.STAGE_NAMES[k]
        done = idx >= 0 and i < idx
        steps += (f'<button form="stage-form" name="stage" value="{k}" class="st{" on" if k == cur else ""}{" done" if done else ""}" title="Перевести в «{e(n)}»">'
                  f'<i>{"✓" if done else i + 1}</i><span>{e(n)}</span></button>')
    if cur == 'lost':
        reason = ': ' + e(cl['lost_reason']) if cl['lost_reason'] else ''
        stage_main = (f'<div class="lost">Отказ{reason}</div>'
                      '<button form="stage-form" name="stage" value="discuss" class="btn">↩ Вернуть в работу</button>')
    elif nxt:
        stage_main = (f'<button form="stage-form" name="stage" value="{nxt}" class="btn primary">Дальше: {e(db.STAGE_NAMES[nxt])} →</button>'
                      '<button type="button" class="btn ghost-red" data-open="lost-dlg">Отказ</button>')
    else:
        stage_main = '<div class="won">🎉 Сделка завершена</div>'
    in_stage = days_in(cl['stage_changed'])
    stage_title = f'Этап: <span class="cur">{e(db.STAGE_NAMES.get(cur, cur))}</span>' + (f'<small class="in-stage">{in_stage} дн на этапе</small>' if in_stage else '')
    stage = (f'<form id="stage-form" method="post" action="/c/{cid}/stage">{hidden(csrf)}</form>'
             + panel(stage_title, f'<div class="stepper">{steps}</div>', '◎', f'<div class="row">{stage_main}</div>', 'z-stage'))
    reasons = ''.join(f'<button type="button" class="chip" data-reason="{r}">{r}</button>' for r in ('Дорого', 'Выбрал другого', 'Передумал', 'Не отвечает', 'Далеко', 'Тест'))
    lost_dlg = (f'<dialog id="lost-dlg"><form method="post" action="/c/{cid}/stage">{hidden(csrf)}<input type="hidden" name="stage" value="lost">'
                f'<h3>Почему отказ?</h3><div class="chips">{reasons}</div>'
                '<input name="reason" placeholder="Причина" maxlength="200"><div class="row"><button class="btn primary">Отказ</button>'
                '<button type="button" class="btn" data-close>Отмена</button></form></dialog>')

    # ---- связь с клиентом
    tpl_data = [{'id': tid, 'title': title, 'kind': kind, 'text': msgs.fill(text, cl, last_total)} for tid, title, kind, text in msgs.TEMPLATES]
    tpl_json = json.dumps(tpl_data, ensure_ascii=False).replace('</', '<' + '\\/')
    touch_btns = ''.join(
        f'<button form="touch-form" name="kind" value="{k}" class="tb tb-{k}">{e(v)}</button>'
        for k, v in db.TOUCHES.items())
    avito_link = col(cl, 'avito_link', '')
    avito_btn = (f'<a class="btn big avito" href="{e(avito_link)}" target="_blank" rel="noopener">Чат на Авито ↗</a>' if avito_link else '')
    comm_body = f'''<div class="comm-main">{max_button(phone, max_link, "btn max big", "Написать в MAX", cid)}{avito_btn}
<button type="button" class="btn big" data-open="tpl-dlg">📝 Шаблоны сообщений</button>
<a class="btn big" href="/kp?client={cid}">₽ Сделать КП</a></div>
<div class="comm-last">{contact_line}</div>
<form id="touch-form" method="post" action="/c/{cid}/touch">{hidden(csrf)}</form>
<div class="tf-l">Отметьте результат связи — попадёт в историю:</div>
<div class="touches">{touch_btns}</div>'''
    comm = panel('Связь с клиентом', comm_body, '✉', '', 'z-comm')
    tpl_list = ''.join(f'<button type="button" class="tpl-i{" on" if i == 0 else ""}" data-tpl="{t["id"]}">{e(t["title"])}</button>' for i, t in enumerate(tpl_data))
    tpl_dlg = f'''<dialog id="tpl-dlg" class="wide"><div class="tpl">
<h3>Шаблоны сообщений</h3><p class="muted small">Имя клиента и данные подставлены. Поправьте текст, если нужно, и отправьте в MAX.</p>
<div class="tpl-grid"><div class="tpl-list">{tpl_list}</div>
<div class="tpl-edit"><textarea id="tpl-text" rows="8"></textarea>
<div class="row"><button type="button" class="btn max" id="tpl-send" data-cid="{cid}" data-max-phone="{e(phone)}" data-max-link="{e(max_link or "")}">{MAX_ICON}<span>Скопировать и открыть MAX</span></button>
<button type="button" class="btn" id="tpl-copy">Только скопировать</button><button type="button" class="btn" data-close>Закрыть</button></div></div></div></div></dialog>
<script id="tpl-data" type="application/json">{tpl_json}</script>'''

    # ---- задачи
    task_items = ''.join(task_row(t, csrf) for t in tasks)
    if not task_items:
        task_items = ('<li class="warn">Нет следующего шага. Поставьте задачу — бот напомнит в Telegram.</li>' if cur not in ('won', 'lost')
                      else '<li class="muted">Открытых задач нет.</li>')
    tasks_panel = panel('Следующий шаг', f'<ul class="tasks">{task_items}</ul>'
                        f'<details class="add-task"{" open" if not tasks and cur not in ("won", "lost") else ""}><summary class="btn">+ Новая задача с напоминанием</summary>'
                        f'{task_form(f"/c/{cid}/task", csrf, users, me)}</details>', '⏰', '', 'z-tasks')

    # ---- история
    ev_items = ''
    for ev in evs:
        kind = ev['kind']
        grp = KIND_GROUP.get(kind, 'other')
        ev_items += (f'<li class="ev ev-{e(kind)}" data-g="{grp}"><span class="ev-i">{KIND_ICON.get(kind, "•")}</span><div class="ev-c">'
                     f'<div class="ev-h"><b>{e(ev["user_name"] or "Система")}</b><span>{e(db.fmt_dt(ev["created"]))}</span></div>'
                     f'<div class="ev-t">{e(ev["text"])}</div></div></li>')
    filt = ''.join(f'<button type="button" class="chip{" on" if k == "all" else ""}" data-hist="{k}">{v}</button>' for k, v in KIND_LABELS)
    hist_body = (f'<form method="post" action="/c/{cid}/note" class="note-form">{hidden(csrf)}'
                 '<textarea name="text" rows="2" placeholder="Заметка: о чём договорились, что важно клиенту…" required maxlength="4000"></textarea>'
                 '<button class="btn primary">Добавить заметку</button></form>'
                 f'<div class="chips hist-f">{filt}</div><ul class="timeline">{ev_items}</ul>')
    hist = panel('История', hist_body, '☰', '', 'z-hist')

    # ---- о клиенте
    def info(label, value):
        return f'<div class="kv"><span>{label}</span><b>{value}</b></div>'
    phone_v = f'<button type="button" class="copy" data-copy="{e(phone)}" title="Скопировать">{e(phone)} ⧉</button>' if phone else '—'
    max_v = f'<a href="{e(max_link)}" target="_blank" rel="noopener">профиль в MAX</a>' if max_link else '<span class="muted">не указан</span>'
    avito_v = info('Авито', f'<a href="{e(avito_link)}" target="_blank" rel="noopener">открыть чат / объявление ↗</a>') if avito_link else ''
    info_rows = (info('Телефон', phone_v) + info('MAX', max_v) + avito_v + info('Объект', e(cl['object']) or '—') + info('Город', e(cl['city']) or '—')
                 + info('Сумма сделки', db.rub(cl['amount']) if cl['amount'] else '—')
                 + info('Ответственный', e(owner_name or 'не назначен')) + info('Откуда пришёл', e(db.SOURCES.get(cl['source'], 'Другое')))
                 + (info('Комментарий', e(cl['comment'])) if cl['comment'] else ''))
    owner_opts = '<option value="">Не назначен</option>' + ''.join(
        f'<option value="{u["id"]}"{" selected" if u["id"] == cl["owner_id"] else ""}>{e(u["name"])}</option>' for u in users)
    src_opts = ''.join(f'<option value="{k}"{" selected" if k == cl["source"] else ""}>{e(v)}</option>' for k, v in db.SOURCES.items())
    edit = f'''<form method="post" action="/c/{cid}/edit" class="fields" id="edit-box" hidden>{hidden(csrf)}
<label>Имя<input name="name" value="{e(cl["name"])}" required maxlength="80"></label>
<label>Телефон<input name="phone" value="{e(phone)}" maxlength="30" inputmode="tel"></label>
<label class="full">Объект<input name="object" value="{e(cl["object"])}" placeholder="Баня 6×4, веранда 2×4" maxlength="200"></label>
<label>Город<input name="city" value="{e(cl["city"])}" maxlength="80"></label>
<label>Сумма сделки, ₽<input name="amount" value="{cl["amount"] or ""}" inputmode="numeric"></label>
<label>Ответственный<select name="owner_id">{owner_opts}</select></label>
<label>Откуда пришёл<select name="source">{src_opts}</select></label>
<label class="full">Ссылка на профиль MAX клиента (если прислал)<input name="max_link" value="{e(max_link or "")}" placeholder="https://max.ru/u/…" maxlength="300"></label>
<label class="full">Ссылка на чат или объявление Авито<input name="avito_link" value="{e(avito_link or "")}" placeholder="https://www.avito.ru/…" maxlength="400"></label>
<label class="full">Комментарий<textarea name="comment" rows="3" maxlength="2000">{e(cl["comment"])}</textarea></label>
<div class="full row"><button class="btn primary">Сохранить</button><button type="button" class="btn" data-toggle="edit-box">Отмена</button></div></form>'''
    about = panel('О клиенте', f'<div class="kvs" id="info-box">{info_rows}</div>{edit}', '👤',
                  '<button type="button" class="btn sm" data-toggle="edit-box">✎ Изменить</button>', 'z-about')

    # ---- КП
    def quote_li(q):
        crm = q['source'] == 'crm'
        title = ('КП' if crm else 'Расчёт клиента') + (f' № GL-{e(q["number"])}' if q['number'] else '')
        acts = ((f'<a class="btn sm" href="/kp/{q["id"]}.pdf" target="_blank">📄 PDF</a>' if crm else '')
                + (f'<a class="btn sm" href="/kp?from={q["id"]}">✎ Изменить и сделать КП</a>' if q['payload'] else '')
                + (f'<a class="btn sm" href="/contract/new?quote={q["id"]}">📝 Договор</a>' if q['payload'] else ''))
        note = '' if crm else ' · клиент посчитал сам на сайте или в боте'
        details = f'<details><summary>Подробнее</summary><pre>{e(q["summary"])}</pre></details>' if q['summary'] else ''
        return (f'<li><div class="q-top"><b>{title}</b><span class="q-sum">{db.rub(q["total"])}</span></div>'
                f'<div class="muted small">{e(db.fmt_dt(q["created"]))}{note}</div>'
                + (f'<div class="row q-act">{acts}</div>' if acts else '') + details + '</li>')
    quote_items = ''.join(quote_li(q) for q in qts) or '<li class="muted">КП ещё не делали.</li>'
    kp = panel('КП и расчёты', f'<ul class="quotes">{quote_items}</ul>', '₽', f'<a class="btn sm" href="/kp?client={cid}">+ Новое КП</a>', 'z-kp')
    cts = db.client_contracts(cid)

    def _ct_paid(c):
        import json
        from kp import contract as K
        try:
            txt, due = K.pay_status(json.loads(c['data']))
        except Exception:
            return ''
        return f'<span class="ct-paid{" due" if due else ""}">{e(txt)}</span>'
    ct_items = ''.join(
        f'<li><div class="q-top"><a href="/contract/{c["id"]}"><b>Договор № {e(c["number"])}</b></a><span class="q-sum">{db.rub(c["price"])}</span></div>'
        f'<div class="muted small">{e(db.fmt_dt(c["updated"] or c["created"]))} · {_ct_paid(c)}</div>'
        f'<div class="row q-act"><a class="btn sm" href="/contract/{c["id"]}.docx" download>📄 Договор</a>'
        f'<a class="btn sm" href="/contract/{c["id"]}/act/srub.docx" download>📋 Акт приёмки</a>'
        f'<a class="btn sm" href="/contract/{c["id"]}">Все документы</a></div></li>' for c in cts)
    has_q = any(q['payload'] for q in qts)
    kp += panel('Договоры', f'<ul class="quotes">{ct_items or "<li class=muted>Договор ещё не составляли. Нажмите «📝 Договор» у нужного КП.</li>"}</ul>', '📝',
                f'<a class="btn sm" href="/contract/new?client={cid}">+ Договор</a>' if has_q else '', 'z-ct')

    body = (f'<a class="back" href="/">← Воронка</a>{head}{stage}{lost_dlg}'
            f'<div class="grid2"><div>{comm}{tasks_panel}{hist}</div><div>{about}{kp}</div></div>{tpl_dlg}')
    return page(cl['name'], body, active='board', csrf=csrf, user=me, **kw)


def new_client_page(users, me, csrf, error='', **kw):
    src_opts = ''.join(f'<option value="{k}"{" selected" if k == "avito" else ""}>{e(v)}</option>' for k, v in db.SOURCES.items() if k not in ('site', 'telegram', 'max'))
    owner_opts = ''.join(f'<option value="{u["id"]}"{" selected" if u["id"] == me["id"] else ""}>{e(u["name"])}</option>' for u in users)
    err = f'<div class="err">{e(error)}</div>' if error else ''
    form = f'''<form method="post" action="/clients/new" class="fields">{hidden(csrf)}
<label>Имя<input name="name" required maxlength="80" autofocus></label>
<label>Телефон<input name="phone" maxlength="30" inputmode="tel" placeholder="+7…"></label>
<label>Откуда пришёл<select name="source">{src_opts}</select></label>
<label>Ответственный<select name="owner_id">{owner_opts}</select></label>
<label>Город<input name="city" maxlength="80"></label>
<label>Сумма, ₽<input name="amount" inputmode="numeric"></label>
<label class="full">Объект<input name="object" placeholder="Баня 6×4, дом 8×8…" maxlength="200"></label>
<label class="full">Комментарий<textarea name="comment" rows="3" placeholder="Что спрашивал, ссылка на объявление…" maxlength="2000"></textarea></label>
<label class="full check-row"><input type="checkbox" name="task" checked> Поставить задачу «Связаться с клиентом» через час</label>
<button class="btn primary">Добавить клиента</button></form>'''
    body = (f'<a class="back" href="/">← Воронка</a><div class="toolbar"><h1>Новый клиент</h1>'
            '<a class="btn avito" href="/clients/avito">Клиент с Авито — вставить переписку →</a></div>'
            '<p class="hint">Например, клиент написал на Авито или в MAX. Заявки с сайта и ботов попадают сюда сами. '
            'Если клиент с таким телефоном уже есть — откроем его карточку, дубля не будет.</p>'
            f'{err}<div class="narrow">{panel("Данные клиента", form, "👤")}</div>')
    return page('Новый клиент', body, active='new', csrf=csrf, user=me, **kw)


def avito_page(users, me, csrf, link='', **kw):
    owner_opts = ''.join(f'<option value="{u["id"]}"{" selected" if u["id"] == me["id"] else ""}>{e(u["name"])}</option>' for u in users)
    times = quick_times()
    soon = (datetime.now(db.MSK) + timedelta(minutes=15)).strftime('%Y-%m-%dT%H:%M')
    chips = [('Через 15 мин', soon)] + times[:3]
    btns = ''.join(f'<button type="button" class="chip{" on" if i == 0 else ""}" data-when="{v}">{e(lab)}</button>' for i, (lab, v) in enumerate(chips))
    left = '''<ol class="av-steps"><li>Откройте чат с клиентом на Авито (на компьютере — avito.ru → «Сообщения»).</li>
<li>Выделите переписку мышкой (или <b>Ctrl+A</b>) и скопируйте — <b>Ctrl+C</b>. С телефона: зажмите сообщение → «Копировать».</li>
<li>Вставьте сюда — поля «Проверьте и сохраните» заполнятся сами. Проверьте их и нажмите «Сохранить клиента».</li></ol>
<textarea name="chat" id="av-chat" form="av-form" rows="16" placeholder="Вставьте сюда переписку с Авито…&#10;&#10;Можно и без переписки — просто заполните поля вручную." maxlength="20000"></textarea>
<p class="muted small" id="av-found"></p>'''
    right = f'''<form method="post" action="/clients/avito" class="fields" id="av-form">{hidden(csrf)}
<label>Имя<input name="name" id="av-name" maxlength="80" placeholder="Как подписан на Авито"></label>
<label>Телефон<input name="phone" id="av-phone" maxlength="30" inputmode="tel" placeholder="если клиент написал"></label>
<label class="full">Объект<input name="object" id="av-object" maxlength="200" placeholder="Баня 6×4…"></label>
<label>Город<input name="city" id="av-city" maxlength="80"></label>
<label>Ответственный<select name="owner_id">{owner_opts}</select></label>
<label class="full">Ссылка на чат или объявление Авито<input name="avito_link" id="av-link" maxlength="400" value="{e(link)}" placeholder="https://www.avito.ru/… (скопируйте из адресной строки)"></label>
<label class="full">Комментарий<textarea name="comment" rows="2" maxlength="2000" placeholder="Что важно клиенту…"></textarea></label>
<label class="full check-row"><input type="checkbox" name="task" checked> Напомнить в Telegram ответить клиенту</label>
<div class="full"><div class="chips">{btns}</div><input type="datetime-local" name="due" value="{soon}" class="av-due"></div>
<button class="btn primary big">Сохранить клиента</button></form>
<p class="muted small">Если клиент с таким телефоном или ссылкой уже есть — переписка добавится в его карточку, дубля не будет.</p>'''
    body = ('<a class="back" href="/">← Воронка</a><h1>Клиент с Авито</h1>'
            f'<div class="grid2 av">{panel("1. Вставьте переписку", left, "А", "", "z-avito")}{panel("2. Проверьте и сохраните", right, "✓", "", "z-comm")}</div>')
    return page('Клиент с Авито', body, active='new', csrf=csrf, user=me, **kw)


def tasks_page(rows, users, me, csrf, scope, **kw):
    today = datetime.now(db.MSK).date()
    groups = {'Просрочено': [], 'Сегодня': [], 'Завтра': [], 'Позже': []}
    for t in rows:
        d = db.msk(t['due']).date()
        key = 'Просрочено' if t['due'] < db.now() else 'Сегодня' if d == today else 'Завтра' if d == today + timedelta(days=1) else 'Позже'
        groups[key].append(t)
    icons = {'Просрочено': '🔴', 'Сегодня': '☀', 'Завтра': '→', 'Позже': '…'}
    out = ''
    for g, items in groups.items():
        if not items:
            continue
        lis = ''.join(task_row(t, csrf, True) for t in items)
        out += panel(f'{g} <span class="cnt">{len(items)}</span>', f'<ul class="tasks">{lis}</ul>', icons[g], '', 'z-late' if g == 'Просрочено' else '')
    tabs = (f'<div class="tabs"><a href="/tasks" class="{"on" if scope != "all" else ""}">Мои</a>'
            f'<a href="/tasks?scope=all" class="{"on" if scope == "all" else ""}">Все</a></div>')
    empty = panel('Задач нет', '<p class="muted">Все задачи выполнены. Отличная работа!</p>', '✓')
    body = f'<div class="toolbar"><h1>Задачи</h1>{tabs}</div><div class="narrow-l">' + (out or empty) + '</div>'
    return page('Задачи', body, active='tasks', csrf=csrf, user=me, **kw)


def stats_page(s, me, csrf, **kw):
    days = s.get('days', 30)
    conv = f'{(s["deals"] / s["total"] * 100):.0f}%' if s['total'] else '—'
    period = ''.join(f'<a href="/stats?days={d}" class="{"on" if d == days else ""}">{d} дн</a>' for d in (7, 30, 90, 365))
    # воронка
    stages = [(k, n) for k, n in db.STAGES]
    mx = max([s['by_stage'].get(k, (0, 0))[0] for k, _ in stages] + [1])
    funnel = ''
    for k, n in stages:
        cnt, summ = s['by_stage'].get(k, (0, 0))
        w = max(2, int(cnt / mx * 100))
        funnel += (f'<div class="fn"><span class="fn-n">{e(n)}</span><div class="fn-bar"><i style="width:{w}%;background:{STAGE_COLORS.get(k)}"></i></div>'
                   f'<b>{cnt}</b><span class="fn-s">{db.rub(summ) if summ else ""}</span></div>')
    src_rows = ''.join(f'<tr><td>{e(db.SOURCES.get(r["source"], r["source"]))}</td><td class="num">{r["n"]}</td></tr>' for r in s['by_source'])
    own_rows = ''.join(f'<tr><td>{e(r["oname"])}</td><td class="num">{r["n"]}</td><td class="num">{r["deals"]}</td><td class="num">{db.rub(r["deals_sum"]) if r["deals_sum"] else "—"}</td></tr>'
                       for r in s['by_owner'])
    lost_rows = ''.join(f'<tr><td>{e(r["r"])}</td><td class="num">{r["n"]}</td></tr>' for r in s['lost'])
    nodata = '<tr><td colspan="4" class="muted">Пока нет данных</td></tr>'
    body = f'''<div class="toolbar"><h1>Статистика</h1><div class="tabs">{period}</div></div>
<div class="kpis">
<div class="kpi"><span>Новых клиентов</span><b>{s["total"]}</b></div>
<div class="kpi"><span>Дошли до договора</span><b>{s["deals"]}</b><i>конверсия {conv}</i></div>
<div class="kpi"><span>Сумма договоров</span><b>{db.rub(s["deals_sum"])}</b></div>
<div class="kpi"><span>В работе (до договора)</span><b>{db.rub(s["pipeline"])}</b></div>
<div class="kpi"><span>КП сделано в CRM</span><b>{s["quotes"]}</b></div>
<div class="kpi"><span>Отказов</span><b>{s["lost_n"]}</b></div></div>
<div class="grid2"><div>{panel("Воронка сейчас", f'<div class="funnel">{funnel}</div><p class="muted small">Открытые сделки и закрытые за период.</p>', "▦")}
{panel("Сотрудники", f'<table class="tbl"><tr><th>Ответственный</th><th class="num">Клиентов</th><th class="num">Договоров</th><th class="num">Сумма</th></tr>{own_rows or nodata}</table>', "👤")}</div>
<div>{panel("Откуда клиенты", f'<table class="tbl"><tr><th>Источник</th><th class="num">Клиентов</th></tr>{src_rows or nodata}</table>', "★")}
{panel("Причины отказов", f'<table class="tbl"><tr><th>Причина</th><th class="num">Сколько</th></tr>{lost_rows or nodata}</table>', "✕")}</div></div>'''
    return page('Статистика', body, active='stats', csrf=csrf, user=me, **kw)


def settings_page(users, me, csrf, bot_name='', code_link='', code='', **kw):
    is_admin = me['role'] == 'admin'
    if me['tg_chat']:
        tg = ('<p class="ok-line">✓ Telegram подключён — новые заявки и напоминания приходят в бот'
              + (f' @{e(bot_name)}' if bot_name else '') + '.</p>'
              f'<form method="post" action="/settings/tg">{hidden(csrf)}<button class="btn sm">Подключить другой Telegram</button></form>')
    elif not bot_name:
        tg = '<p class="warn">Служебный бот ещё не настроен (нет токена CRM_BOT_TOKEN).</p>'
    else:
        pretty = f'{code[:3]} {code[3:]}' if code else ''
        tg = f'''<div class="tg-link" id="tg-box">
<p class="warn">Telegram не подключён — новые заявки и напоминания о задачах сейчас никуда не приходят.</p>
<div class="tg-steps">
 <div class="tg-step"><b>1</b><div>Откройте нашего бота <b>@{e(bot_name)}</b>:<br>
  <a class="btn primary" href="{e(code_link)}" target="_blank" rel="noopener">Открыть @{e(bot_name)}</a>
  <span class="muted small">или найдите его в поиске Telegram</span></div></div>
 <div class="tg-step"><b>2</b><div>Отправьте боту этот код (просто сообщением):
  <button type="button" class="tg-code copy" data-copy="{e(code)}" title="Скопировать">{e(pretty)} <small>⧉</small></button></div></div>
 <div class="tg-step"><b>3</b><div>Бот ответит <b>«✅ Готово»</b>, а здесь появится зелёная галочка.</div></div>
</div>
<div class="tg-qr"><img src="/settings/tg-qr.svg" width="150" height="150" alt="QR-код для телефона"><span class="muted small">CRM открыта на компьютере?<br>Наведите камеру телефона.</span></div>
<p class="tg-wait muted small" id="tg-wait">⏳ Жду подключения…</p></div>'''
    rows = ''
    for u in users:
        act = ''
        if is_admin and u['id'] != me['id']:
            act = (f'<form method="post" action="/settings/users/{u["id"]}/toggle">{hidden(csrf)}'
                   f'<button class="link">{"Отключить" if u["active"] else "Включить"}</button></form>')
        rows += (f'<tr><td><span class="avatar sm">{e(initials(u["name"]))}</span> {e(u["name"])}</td><td>{e(u["login"])}</td>'
                 f'<td>{"админ" if u["role"] == "admin" else "сотрудник"}</td><td>{"✓" if u["tg_chat"] else "—"}</td>'
                 f'<td>{"активен" if u["active"] else "отключён"}</td><td>{act}</td></tr>')
    add = f'''<form method="post" action="/settings/users" class="fields">{hidden(csrf)}
<label>Имя<input name="name" required maxlength="60" placeholder="Олег Николаевич"></label><label>Логин<input name="login" required maxlength="30" pattern="[A-Za-z0-9_.-]+" placeholder="oleg"></label>
<label>Пароль<input name="password" type="text" required minlength="8"></label>
<label>Роль<select name="role"><option value="manager">Сотрудник</option><option value="admin">Админ</option></select></label>
<button class="btn primary">Добавить сотрудника</button></form>'''
    team = (panel('Команда', f'<table class="tbl"><tr><th>Имя</th><th>Логин</th><th>Роль</th><th>Telegram</th><th>Статус</th><th></th></tr>{rows}</table>', '👥')
            + panel('Добавить сотрудника', add + '<p class="muted small">Логин — латиницей. Сотрудник потом сам подключает свой Telegram в «Настройках».</p>', '+')) if is_admin else ''
    pw = (f'<form method="post" action="/settings/password" class="fields">{hidden(csrf)}'
          '<label>Новый пароль<input name="password" type="password" required minlength="8" autocomplete="new-password"></label><button class="btn primary">Сменить</button></form>')
    body = (f'<h1>Настройки</h1><div class="grid2"><div>{panel("Telegram-уведомления", tg, "🔔", "", "z-tg", "tg")}{panel("Сменить пароль", pw, "🔒")}</div>'
            f'<div>{team}</div></div>')
    return page('Настройки', body, active='settings', csrf=csrf, user=me, **kw)
