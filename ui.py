"""HTML-страницы CRM (без шаблонизатора: f-строки + экранирование)."""
from datetime import datetime, timedelta
from html import escape as e

import db

LOGO = ('<svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true"><path d="M4 26 16 6l12 20z" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M9 26h14M11 21h10M13 16h6" stroke="currentColor" stroke-width="2"/></svg>')


def initials(name):
    parts = (name or '').split()
    return ''.join(p[0] for p in parts[:2]).upper() or '—'


def page(title, body, user=None, active='', csrf='', overdue=0, flash=''):
    nav = ''
    if user:
        items = [('board', '/', 'Воронка', '▦'), ('tasks', '/tasks', 'Задачи', '✓'), ('kp', '/kp', 'КП', '₽'),
                 ('new', '/clients/new', 'Клиент', '+'), ('stats', '/stats', 'Статистика', '∑'), ('settings', '/settings', 'Настройки', '⚙')]
        links = ''.join(f'<a href="{href}" class="{"on" if active == key else ""}"><span class="ic">{ic}</span><span>{label}</span>'
                        + (f'<b class="badge">{overdue}</b>' if key == 'tasks' and overdue else '') + '</a>'
                        for key, href, label, ic in items)
        nav = (f'<header class="top"><a class="brand" href="/">{LOGO}<span>Громов Лес <i>CRM</i></span></a>'
               f'<nav class="nav">{links}</nav>'
               f'<form method="post" action="/logout" class="who"><input type="hidden" name="csrf" value="{csrf}">'
               f'<span class="avatar" title="{e(user["name"])}">{e(initials(user["name"]))}</span><button class="link">Выйти</button></form></header>')
    fl = f'<div class="flash">{e(flash)}</div>' if flash else ''
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow"><meta name="theme-color" content="#24382b">
<title>{e(title)} · Громов Лес CRM</title><link rel="stylesheet" href="/static/app.css?v=10"></head>
<body data-csrf="{csrf}">{nav}<main class="wrap">{fl}{body}</main><script src="/static/app.js?v=10"></script></body></html>'''


def login_page(error=''):
    body = f'''<div class="login"><div class="login-card">
<div class="login-logo">{LOGO}<div><b>Громов Лес</b><span>CRM · заявки и клиенты</span></div></div>
{f'<div class="err">{e(error)}</div>' if error else ''}
<form method="post" action="/login"><label>Логин<input name="login" autocomplete="username" autofocus required></label>
<label>Пароль<input name="password" type="password" autocomplete="current-password" required></label>
<button class="btn primary wide">Войти</button></form></div></div>'''
    return page('Вход', body)


def source_badge(src):
    return f'<span class="src src-{e(src or "other")}">{e(db.SOURCES.get(src, "Другое"))}</span>'


def due_badge(ts):
    if not ts:
        return ''
    cls = 'late' if ts < db.now() else 'today' if db.msk(ts).date() == datetime.now(db.MSK).date() else ''
    return f'<span class="due {cls}">⏰ {e(db.fmt_dt(ts))}</span>'


def board_page(cols, users, args, **kw):
    q = args.get('q', '')
    owner = args.get('owner', '')
    source = args.get('source', '')
    opts_owner = ''.join(f'<option value="{u["id"]}"{" selected" if str(u["id"]) == owner else ""}>{e(u["name"])}</option>' for u in users)
    opts_src = ''.join(f'<option value="{k}"{" selected" if k == source else ""}>{e(v)}</option>' for k, v in db.SOURCES.items())
    columns = chips = ''
    for key, name in db.STAGES:
        items = cols.get(key, [])
        total = sum(r['amount'] or 0 for r in items)
        cards = ''.join(card(r) for r in items) or '<div class="empty">Пусто</div>'
        chips += f'<a href="#s-{key}" class="sn sn-{key}">{e(name)} <b>{len(items)}</b></a>'
        columns += (f'<section class="col col-{key}" id="s-{key}" data-stage="{key}"><div class="col-h"><b>{e(name)}</b><span class="cnt">{len(items)}</span>'
                    f'<span class="sum">{db.rub(total) if total else ""}</span></div><div class="cards">{cards}</div></section>')
    body = f'''<div class="toolbar"><h1>Воронка продаж</h1>
<form class="filters" method="get"><input type="search" name="q" value="{e(q)}" placeholder="Имя, телефон, город…">
<select name="owner" onchange="this.form.submit()"><option value="">Все ответственные</option><option value="none"{" selected" if owner == "none" else ""}>Без ответственного</option>{opts_owner}</select>
<select name="source" onchange="this.form.submit()"><option value="">Все источники</option>{opts_src}</select></form>
<a class="btn primary desk" href="/clients/new">+ Клиент</a></div>
<nav class="stage-nav mob">{chips}</nav>
<p class="hint desk">Перетащите карточку в другую колонку, чтобы сменить этап. «Сдано» и «Отказ» — за последние 30 дней.</p>
<div class="board">{columns}</div>'''
    return page('Воронка', body, active='board', **kw)


def card(r):
    meta = ' · '.join(x for x in (r['object'], r['city']) if x)
    return (f'<a class="card" draggable="true" data-id="{r["id"]}" href="/c/{r["id"]}">'
            f'<div class="card-top"><b>{e(r["name"])}</b>{source_badge(r["source"])}</div>'
            + (f'<div class="card-meta">{e(meta)}</div>' if meta else '')
            + (f'<div class="card-sum">{db.rub(r["amount"])}</div>' if r['amount'] else '')
            + f'<div class="card-foot">{due_badge(r["next_due"]) or "<span class=nodue>нет задачи</span>"}'
            f'<span class="avatar sm" title="{e(r["owner_name"] or "Без ответственного")}">{e(initials(r["owner_name"])) if r["owner_name"] else "?"}</span></div></a>')


def quick_times():
    d = datetime.now(db.MSK)
    def f(x):
        return x.strftime('%Y-%m-%dT%H:%M')
    t = d.replace(second=0, microsecond=0)
    return [('Через час', f(t + timedelta(hours=1))), ('Сегодня 18:00', f(t.replace(hour=18, minute=0))),
            ('Завтра 10:00', f((t + timedelta(days=1)).replace(hour=10, minute=0))),
            ('Через 3 дня', f((t + timedelta(days=3)).replace(hour=10, minute=0))),
            ('Через неделю', f((t + timedelta(days=7)).replace(hour=10, minute=0)))]


def max_button(phone, link='', cls='btn max', label='Написать в MAX'):
    """Одна кнопка связи с клиентом. Ссылки на MAX по номеру не существует: если ссылки на профиль нет,
    кнопка копирует номер и открывает MAX — там «Найти по номеру» → вставить."""
    if not phone and not link:
        return ''
    return (f'<button type="button" class="{cls}" data-max-phone="{e(phone or "")}" data-max-link="{e(link or "")}">'
            f'{MAX_ICON}<span>{e(label)}</span></button>')


MAX_ICON = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12 2.5C6.8 2.5 2.6 6.4 2.6 11.3c0 2.6 1.2 4.9 3.1 6.5'
            'l-.6 3.4 3.6-1.7c1 .3 2.1.4 3.3.4 5.2 0 9.4-3.9 9.4-8.6S17.2 2.5 12 2.5Zm-3.6 11.9H6.9V8.2h1.5v6.2Zm4.3 0h-1.5V8.2h1.5v6.2Zm4.4 0h-1.5V8.2h1.5v6.2Z"/></svg>')


def task_form(action, csrf, users, me, with_client=None):
    times = quick_times()
    btns = ''.join(f'<button type="button" class="chip{" on" if i == 2 else ""}" data-when="{v}">{e(l)}</button>' for i, (l, v) in enumerate(times))
    presets = ''.join(f'<button type="button" class="chip" data-title="{e(t)}">{e(t)}</button>'
                      for t in ('Написать клиенту', 'Отправить КП', 'Уточнить размеры', 'Напомнить о предоплате', 'Согласовать доставку'))
    who = ''.join(f'<option value="{u["id"]}"{" selected" if u["id"] == me["id"] else ""}>{e(u["name"])}</option>' for u in users)
    return f'''<form method="post" action="{action}" class="task-form"><input type="hidden" name="csrf" value="{csrf}">
<div class="tf-l">Что сделать</div><div class="chips">{presets}</div>
<input name="title" placeholder="Или напишите своё…" required maxlength="200">
<div class="tf-l">Когда напомнить</div><div class="chips">{btns}</div>
<div class="row"><input type="datetime-local" name="due" value="{times[2][1]}" required title="Другое время">
<select name="user_id" title="Кому">{who}</select><button class="btn primary">Поставить задачу</button></div></form>'''


def client_page(cl, evs, tasks, qts, users, me, csrf, **kw):
    order = [k for k, _ in db.STAGES if k != 'lost']
    cur = cl['stage']
    idx = order.index(cur) if cur in order else -1
    nxt = order[idx + 1] if 0 <= idx < len(order) - 1 else None
    owner_opts = '<option value="">Не назначен</option>' + ''.join(
        f'<option value="{u["id"]}"{" selected" if u["id"] == cl["owner_id"] else ""}>{e(u["name"])}</option>' for u in users)
    src_opts = ''.join(f'<option value="{k}"{" selected" if k == cl["source"] else ""}>{e(v)}</option>' for k, v in db.SOURCES.items())
    phone = cl['phone'] or ''
    max_link = cl['max_link'] if 'max_link' in cl.keys() else ''
    owner_name = next((u['name'] for u in users if u['id'] == cl['owner_id']), None)

    # --- этап
    steps = ''.join(
        f'<button form="stage-form" name="stage" value="{k}" class="st{" on" if k == cur else ""}{" done" if idx >= 0 and i < idx else ""}" title="Перевести в «{e(n)}»">'
        f'<i>{"✓" if idx >= 0 and i < idx else i + 1}</i><span>{e(n)}</span></button>'
        for i, (k, n) in enumerate((k, n) for k, n in db.STAGES if k != 'lost'))
    if cur == 'lost':
        stage_main = (f'<div class="lost">Отказ{": " + e(cl["lost_reason"]) if cl["lost_reason"] else ""}</div>'
                      f'<button form="stage-form" name="stage" value="discuss" class="btn">↩ Вернуть в работу</button>')
    elif nxt:
        stage_main = (f'<button form="stage-form" name="stage" value="{nxt}" class="btn primary">Следующий этап: {e(db.STAGE_NAMES[nxt])} →</button>'
                      f'<button type="button" class="btn ghost-red" data-open="lost-dlg">Отказ</button>')
    else:
        stage_main = '<div class="won">🎉 Сделка завершена</div>'

    # --- задачи
    task_items = ''.join(
        f'<li class="task{" late" if t["due"] < db.now() else ""}"><form method="post" action="/t/{t["id"]}/done"><input type="hidden" name="csrf" value="{csrf}">'
        f'<button class="check" title="Отметить выполненной">✓</button></form><div><b>{e(t["title"])}</b>'
        f'<span>{"Просрочено · " if t["due"] < db.now() else ""}{e(db.fmt_dt(t["due"]))} · {e(t["user_name"] or "все")}</span></div></li>' for t in tasks)
    if not task_items and cur not in ('won', 'lost'):
        task_items = '<li class="warn">Нет следующего шага. Поставьте задачу — бот напомнит в Telegram.</li>'

    # --- КП
    def quote_li(q):
        crm = q['source'] == 'crm'
        title = ('КП' if crm else 'Расчёт клиента') + (f' № GL-{e(q["number"])}' if q['number'] else '')
        acts = ((f'<a class="btn sm" href="/kp/{q["id"]}.pdf" target="_blank">📄 Открыть PDF</a>' if crm else '')
                + (f'<a class="btn sm" href="/kp?from={q["id"]}">✎ Изменить и сделать новое</a>' if q['payload'] else ''))
        return (f'<li><div class="q-top"><b>{title}</b><span class="q-sum">{db.rub(q["total"])}</span></div>'
                f'<div class="muted small">{e(db.fmt_dt(q["created"]))}{"" if crm else " · клиент посчитал сам на сайте или в боте"}</div>'
                + (f'<div class="row q-act">{acts}</div>' if acts else '')
                + (f'<details><summary>Подробнее</summary><pre>{e(q["summary"])}</pre></details>' if q['summary'] else '') + '</li>')
    quote_items = ''.join(quote_li(q) for q in qts) or '<li class="muted">КП ещё не делали.</li>'

    ev_items = ''.join(f'<li class="ev ev-{e(ev["kind"])}"><div class="ev-h"><b>{e(ev["user_name"] or "Система")}</b><span>{e(db.fmt_dt(ev["created"]))}</span></div>'
                       f'<div class="ev-t">{e(ev["text"])}</div></li>' for ev in evs)

    def info(label, value):
        return f'<div class="kv"><span>{label}</span><b>{value}</b></div>'
    info_rows = (info('Телефон', f'<button type="button" class="copy" data-copy="{e(phone)}" title="Скопировать">{e(phone)} ⧉</button>' if phone else '—')
                 + info('Объект', e(cl['object']) or '—') + info('Город', e(cl['city']) or '—')
                 + info('Сумма сделки', db.rub(cl['amount']) if cl['amount'] else '—')
                 + info('Ответственный', e(owner_name or 'не назначен')) + info('Откуда пришёл', e(db.SOURCES.get(cl['source'], 'Другое')))
                 + (info('Комментарий', e(cl['comment'])) if cl['comment'] else ''))

    body = f'''<a class="back" href="/">← Воронка</a>
<section class="cc-head panel">
  <div class="cc-who"><div class="cc-av">{e(initials(cl["name"]))}</div><div>
    <h1>{e(cl["name"])}</h1>
    <div class="sub">{source_badge(cl["source"])}{(" <span>" + e(cl["object"]) + "</span>") if cl["object"] else ""}{(" · <span>" + e(cl["city"]) + "</span>") if cl["city"] else ""}</div>
    {f'<button type="button" class="cc-phone copy" data-copy="{e(phone)}" title="Нажмите, чтобы скопировать">{e(phone)} <small>⧉ копировать</small></button>' if phone else ''}
  </div></div>
  <div class="cc-act">{max_button(phone, max_link, "btn max big")}<a class="btn big" href="/kp?client={cl["id"]}">₽ Сделать КП</a></div>
</section>

<form id="stage-form" method="post" action="/c/{cl["id"]}/stage"><input type="hidden" name="csrf" value="{csrf}"></form>
<section class="panel cc-stage">
  <div class="panel-h"><h2>Этап сделки: <span class="cur">{e(db.STAGE_NAMES.get(cur, cur))}</span></h2><div class="row">{stage_main}</div></div>
  <div class="stepper">{steps}</div>
</section>
<dialog id="lost-dlg"><form method="post" action="/c/{cl["id"]}/stage"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="stage" value="lost">
<h3>Почему отказ?</h3><div class="chips">{''.join(f'<button type="button" class="chip" data-reason="{r}">{r}</button>' for r in ("Дорого", "Выбрал другого", "Передумал", "Не отвечает", "Далеко"))}</div>
<input name="reason" placeholder="Причина" maxlength="200"><div class="row"><button class="btn primary">Отказ</button><button type="button" class="btn" data-close>Отмена</button></div></form></dialog>

<div class="grid2">
<div>
<section class="panel"><h2>Что сделать дальше</h2><ul class="tasks">{task_items}</ul>
<details class="add-task"{" open" if not tasks else ""}><summary class="btn">+ Новая задача с напоминанием</summary>{task_form(f"/c/{cl['id']}/task", csrf, users, me)}</details></section>
<section class="panel"><h2>Заметки и история</h2>
<form method="post" action="/c/{cl["id"]}/note" class="note-form"><input type="hidden" name="csrf" value="{csrf}">
<textarea name="text" rows="2" placeholder="О чём договорились, что важно клиенту…" required maxlength="4000"></textarea><button class="btn primary">Добавить заметку</button></form>
<ul class="timeline">{ev_items}</ul></section>
</div>
<div>
<section class="panel"><div class="panel-h"><h2>О клиенте</h2><button type="button" class="btn sm" data-toggle="edit-box">✎ Изменить</button></div>
<div class="kvs" id="info-box">{info_rows}</div>
<form method="post" action="/c/{cl["id"]}/edit" class="fields" id="edit-box" hidden><input type="hidden" name="csrf" value="{csrf}">
<label>Имя<input name="name" value="{e(cl["name"])}" required maxlength="80"></label>
<label>Телефон<input name="phone" value="{e(phone)}" maxlength="30" inputmode="tel"></label>
<label class="full">Объект<input name="object" value="{e(cl["object"])}" placeholder="Баня 6×4, веранда 2×4" maxlength="200"></label>
<label>Город<input name="city" value="{e(cl["city"])}" maxlength="80"></label>
<label>Сумма сделки, ₽<input name="amount" value="{cl["amount"] or ""}" inputmode="numeric"></label>
<label>Ответственный<select name="owner_id">{owner_opts}</select></label>
<label>Откуда пришёл<select name="source">{src_opts}</select></label>
<label class="full">Ссылка на MAX клиента (если есть)<input name="max_link" value="{e(max_link or "")}" placeholder="https://max.ru/u/…" maxlength="300"></label>
<label class="full">Комментарий<textarea name="comment" rows="3" maxlength="2000">{e(cl["comment"])}</textarea></label>
<div class="full row"><button class="btn primary">Сохранить</button><button type="button" class="btn" data-toggle="edit-box">Отмена</button></div></form></section>
<section class="panel"><div class="panel-h"><h2>КП и расчёты</h2><a class="btn sm" href="/kp?client={cl["id"]}">+ Новое КП</a></div><ul class="quotes">{quote_items}</ul></section>
</div></div>'''
    return page(cl['name'], body, active='board', csrf=csrf, user=me, **kw)


def new_client_page(users, me, csrf, error='', **kw):
    src_opts = ''.join(f'<option value="{k}"{" selected" if k == "avito" else ""}>{e(v)}</option>' for k, v in db.SOURCES.items() if k not in ('site', 'telegram', 'max'))
    owner_opts = ''.join(f'<option value="{u["id"]}"{" selected" if u["id"] == me["id"] else ""}>{e(u["name"])}</option>' for u in users)
    body = f'''<a class="back" href="/">← Воронка</a><h1>Новый клиент</h1>
<p class="hint">Например, клиент написал на Авито или позвонил. Заявки с сайта и ботов попадают сюда сами.</p>
{f'<div class="err">{e(error)}</div>' if error else ''}
<section class="panel narrow"><form method="post" action="/clients/new" class="fields"><input type="hidden" name="csrf" value="{csrf}">
<label>Имя<input name="name" required maxlength="80" autofocus></label>
<label>Телефон<input name="phone" maxlength="30" inputmode="tel" placeholder="+7…"></label>
<label>Источник<select name="source">{src_opts}</select></label>
<label>Ответственный<select name="owner_id">{owner_opts}</select></label>
<label>Город<input name="city" maxlength="80"></label>
<label>Сумма, ₽<input name="amount" inputmode="numeric"></label>
<label class="full">Объект<input name="object" placeholder="Баня 6×4, дом 8×8…" maxlength="200"></label>
<label class="full">Комментарий<textarea name="comment" rows="3" placeholder="Что спрашивал, ссылка на объявление…" maxlength="2000"></textarea></label>
<label class="full check-row"><input type="checkbox" name="task" checked> Поставить задачу «Связаться» на через час</label>
<button class="btn primary">Добавить клиента</button></form></section>'''
    return page('Новый клиент', body, active='new', csrf=csrf, user=me, **kw)


def tasks_page(rows, users, me, csrf, scope, **kw):
    today = datetime.now(db.MSK).date()
    groups = {'Просрочено': [], 'Сегодня': [], 'Завтра': [], 'Позже': []}
    for t in rows:
        d = db.msk(t['due']).date()
        key = 'Просрочено' if t['due'] < db.now() else 'Сегодня' if d == today else 'Завтра' if d == today + timedelta(days=1) else 'Позже'
        groups[key].append(t)
    out = ''
    for g, items in groups.items():
        if not items:
            continue
        lis = ''.join(
            f'<li class="task{" late" if g == "Просрочено" else ""}"><form method="post" action="/t/{t["id"]}/done"><input type="hidden" name="csrf" value="{csrf}">'
            f'<button class="check" title="Выполнено">✓</button></form><div><b>{e(t["title"])}</b>'
            f'<span>{e(db.fmt_dt(t["due"]))} · {e(t["user_name"] or "все")}'
            + (f' · <a href="/c/{t["client_id"]}">{e(t["client_name"])}</a>' if t['client_id'] else '') + '</span></div>'
            + max_button(t['client_phone'], t['client_max'] if 'client_max' in t.keys() else '', 'btn sm max', 'MAX') + '</li>' for t in items)
        out += f'<section class="panel"><h2>{g} <span class="cnt">{len(items)}</span></h2><ul class="tasks">{lis}</ul></section>'
    tabs = (f'<div class="tabs"><a href="/tasks" class="{"on" if scope != "all" else ""}">Мои</a>'
            f'<a href="/tasks?scope=all" class="{"on" if scope == "all" else ""}">Все</a></div>')
    body = f'<div class="toolbar"><h1>Задачи</h1>{tabs}</div>' + (out or '<section class="panel"><p class="muted">Задач нет. Отличная работа!</p></section>')
    return page('Задачи', body, active='tasks', csrf=csrf, user=me, **kw)


def stats_page(s, me, csrf, **kw):
    rows = ''.join(f'<tr><td>{e(db.SOURCES.get(r["source"], r["source"]))}</td><td>{r["n"]}</td></tr>' for r in s['by_source'])
    conv = f'{(s["deals"] / s["total"] * 100):.0f}%' if s['total'] else '—'
    body = f'''<h1>Статистика за 30 дней</h1><div class="kpis">
<div class="kpi"><span>Новых клиентов</span><b>{s["total"]}</b></div>
<div class="kpi"><span>Дошли до договора</span><b>{s["deals"]}</b><i>{conv}</i></div>
<div class="kpi"><span>Сумма договоров</span><b>{db.rub(s["deals_sum"])}</b></div>
<div class="kpi"><span>В работе (до договора)</span><b>{db.rub(s["pipeline"])}</b></div></div>
<section class="panel narrow"><h2>Откуда клиенты</h2><table class="tbl"><tr><th>Источник</th><th>Клиентов</th></tr>{rows or "<tr><td colspan=2 class=muted>Пока нет данных</td></tr>"}</table></section>'''
    return page('Статистика', body, active='stats', csrf=csrf, user=me, **kw)


def settings_page(users, me, csrf, bot_name='', code_link='', **kw):
    is_admin = me['role'] == 'admin'
    tg = (f'<p>Telegram подключён ✓ — уведомления и напоминания приходят в бот.</p>' if me['tg_chat'] else
          '<p>Подключите Telegram, чтобы получать новые заявки и напоминания о задачах.</p>')
    if bot_name:
        tg += (f'<a class="btn primary" href="{e(code_link)}" target="_blank" rel="noopener">Подключить Telegram</a>' if code_link else
               f'<form method="post" action="/settings/tg"><input type="hidden" name="csrf" value="{csrf}"><button class="btn primary">'
               f'{"Переподключить" if me["tg_chat"] else "Подключить"} Telegram</button></form>')
    else:
        tg += '<p class="muted">Служебный бот ещё не настроен (нет токена).</p>'
    rows = ''.join(f'<tr><td>{e(u["name"])}</td><td>{e(u["login"])}</td><td>{"админ" if u["role"] == "admin" else "сотрудник"}</td>'
                   f'<td>{"✓" if u["tg_chat"] else "—"}</td><td>{"активен" if u["active"] else "отключён"}</td>'
                   + (f'<td><form method="post" action="/settings/users/{u["id"]}/toggle"><input type="hidden" name="csrf" value="{csrf}">'
                      f'<button class="link">{"Отключить" if u["active"] else "Включить"}</button></form></td>' if is_admin and u["id"] != me["id"] else '<td></td>')
                   + '</tr>' for u in users)
    admin = f'''<section class="panel"><h2>Команда</h2><table class="tbl"><tr><th>Имя</th><th>Логин</th><th>Роль</th><th>Telegram</th><th>Статус</th><th></th></tr>{rows}</table>
<h3>Добавить сотрудника</h3><form method="post" action="/settings/users" class="fields"><input type="hidden" name="csrf" value="{csrf}">
<label>Имя<input name="name" required maxlength="60"></label><label>Логин<input name="login" required maxlength="30" pattern="[A-Za-z0-9_.-]+"></label>
<label>Пароль<input name="password" type="text" required minlength="8"></label>
<label>Роль<select name="role"><option value="manager">Сотрудник</option><option value="admin">Админ</option></select></label>
<button class="btn primary">Добавить</button></form></section>''' if is_admin else ''
    body = f'''<h1>Настройки</h1><div class="grid2"><div><section class="panel"><h2>Telegram</h2>{tg}</section>
<section class="panel"><h2>Сменить пароль</h2><form method="post" action="/settings/password" class="fields"><input type="hidden" name="csrf" value="{csrf}">
<label>Новый пароль<input name="password" type="password" required minlength="8" autocomplete="new-password"></label><button class="btn primary">Сменить</button></form></section></div>
<div>{admin}</div></div>'''
    return page('Настройки', body, active='settings', csrf=csrf, user=me, **kw)
