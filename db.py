"""База CRM «Громов Лес»: клиенты (сделки), расчёты, история, задачи, пользователи. SQLite на постоянном диске."""
import hashlib
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(os.getenv('DATA_DIR', '/data' if Path('/data').exists() else str(Path(__file__).parent / 'data')))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'crm.sqlite3'
MSK = timezone(timedelta(hours=3))   # Москва без перехода на летнее время

STAGES = [
    ('new', 'Новая заявка'), ('contacted', 'Связались'), ('discuss', 'Обсуждаем проект'),
    ('quote', 'КП отправлено'), ('meeting', 'Договорились о встрече'), ('contract', 'Договор / предоплата'), ('production', 'Рубим'),
    ('delivery', 'Доставка и сборка'), ('won', 'Сдано'), ('lost', 'Отказ'),
]
STAGE_NAMES = dict(STAGES)
OPEN_STAGES = [k for k, _ in STAGES if k not in ('won', 'lost')]
SOURCES = {'site': 'Сайт', 'telegram': 'Telegram', 'max': 'MAX', 'avito': 'Авито', 'phone': 'Звонок',
           'referral': 'Рекомендация', 'other': 'Другое'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, login TEXT UNIQUE, name TEXT, pw TEXT, role TEXT DEFAULT 'manager',
  tg_chat INTEGER, tg_code TEXT, active INTEGER DEFAULT 1, created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS clients(
  id INTEGER PRIMARY KEY, name TEXT, phone TEXT, phone_norm TEXT, source TEXT DEFAULT 'other',
  stage TEXT DEFAULT 'new', owner_id INTEGER, amount INTEGER DEFAULT 0, city TEXT DEFAULT '',
  object TEXT DEFAULT '', comment TEXT DEFAULT '', lost_reason TEXT DEFAULT '',
  created REAL, updated REAL, stage_changed REAL);
CREATE INDEX IF NOT EXISTS ix_clients_phone ON clients(phone_norm);
CREATE INDEX IF NOT EXISTS ix_clients_stage ON clients(stage);
CREATE TABLE IF NOT EXISTS quotes(
  id INTEGER PRIMARY KEY, client_id INTEGER, number TEXT, total INTEGER, summary TEXT, source TEXT, created REAL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_quotes ON quotes(client_id, number);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, client_id INTEGER, user_id INTEGER, kind TEXT, text TEXT, created REAL);
CREATE INDEX IF NOT EXISTS ix_events_client ON events(client_id);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, client_id INTEGER, user_id INTEGER, title TEXT, due REAL, done REAL,
  notified REAL, created REAL, created_by INTEGER);
CREATE INDEX IF NOT EXISTS ix_tasks_due ON tasks(done, due);
CREATE INDEX IF NOT EXISTS ix_tasks_client ON tasks(client_id, done, due);
CREATE INDEX IF NOT EXISTS ix_quotes_created ON quotes(created);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS contracts(
  id INTEGER PRIMARY KEY, client_id INTEGER, quote_id INTEGER, number TEXT, price INTEGER DEFAULT 0,
  data TEXT, user_id INTEGER, created REAL, updated REAL);
CREATE INDEX IF NOT EXISTS ix_contracts_client ON contracts(client_id);
"""


def conn():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA foreign_keys=ON')
    c.create_function('ulower', 1, lambda v: v.lower().replace('ё', 'е') if isinstance(v, str) else v, deterministic=True)  # lower() SQLite не знает русских букв
    return c


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute('PRAGMA table_info(quotes)')}
        if 'payload' not in cols:
            c.execute('ALTER TABLE quotes ADD COLUMN payload TEXT')
        if 'user_id' not in cols:
            c.execute('ALTER TABLE quotes ADD COLUMN user_id INTEGER')
        ccols = {r[1] for r in c.execute('PRAGMA table_info(clients)')}
        for col, ddl in (('max_link', "TEXT DEFAULT ''"), ('avito_link', "TEXT DEFAULT ''"), ('last_lead', 'REAL'), ('leads', 'INTEGER DEFAULT 0'), ('last_touch', 'REAL')):
            if col not in ccols:
                c.execute(f'ALTER TABLE clients ADD COLUMN {col} {ddl}')
        login = os.getenv('CRM_ADMIN_LOGIN', 'admin').strip().lower()
        password = os.getenv('CRM_ADMIN_PASSWORD', '')
        name = os.getenv('CRM_ADMIN_NAME', '').strip()
        row = c.execute('SELECT id FROM users WHERE login=?', (login,)).fetchone()
        if password:
            # пароль из секрета Amvera всегда главный: поменяли секрет → после перезапуска действует новый пароль
            if row:
                c.execute("UPDATE users SET pw=?, role='admin', active=1" + (', name=?' if name else '') + ' WHERE id=?',
                          (hash_pw(password), *((name,) if name else ()), row['id']))
            else:
                c.execute('INSERT INTO users(login,name,pw,role,created) VALUES(?,?,?,?,?)',
                          (login, name or 'Администратор', hash_pw(password), 'admin', time.time()))
        elif not c.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            import logging
            import secrets as _s
            tmp = _s.token_urlsafe(9)
            c.execute('INSERT INTO users(login,name,pw,role,created) VALUES(?,?,?,?,?)',
                      (login, name or 'Администратор', hash_pw(tmp), 'admin', time.time()))
            logging.getLogger('crm').warning('CRM_ADMIN_PASSWORD не задан. Временный вход: %s / %s', login, tmp)


# ---------------------------------------------------------------- время и форматирование
def now():
    return time.time()


def msk(ts):
    return datetime.fromtimestamp(ts, MSK)


def fmt_dt(ts, with_time=True):
    if not ts:
        return ''
    d = msk(ts)
    today = datetime.now(MSK).date()
    day = ('сегодня' if d.date() == today else 'завтра' if d.date() == today + timedelta(days=1)
           else 'вчера' if d.date() == today - timedelta(days=1) else d.strftime('%d.%m.%Y'))
    return f'{day} {d:%H:%M}' if with_time else day


def parse_local(value):
    """'2026-12-01T10:00' (время МСК из формы) → timestamp."""
    try:
        return datetime.strptime(value.strip()[:16], '%Y-%m-%dT%H:%M').replace(tzinfo=MSK).timestamp()
    except (ValueError, AttributeError):
        return None


def at_msk(days=0, hour=None, minute=0, plus_hours=0):
    d = datetime.now(MSK)
    if plus_hours:
        return (d + timedelta(hours=plus_hours)).timestamp()
    d = (d + timedelta(days=days)).replace(hour=hour if hour is not None else d.hour, minute=minute, second=0, microsecond=0)
    return d.timestamp()


def rub(n):
    return f'{int(n or 0):,}'.replace(',', ' ') + ' ₽'


def norm_phone(phone):
    digits = re.sub(r'\D', '', phone or '')
    return digits[-10:] if len(digits) >= 10 else digits


# ---------------------------------------------------------------- пользователи и сессии
def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + '$' + hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 200_000).hex()


def check_pw(password, stored):
    try:
        salt, _ = stored.split('$', 1)
    except (ValueError, AttributeError):
        return False
    return secrets.compare_digest(hash_pw(password, salt), stored)


def login(login_, password):
    with conn() as c:
        u = c.execute('SELECT * FROM users WHERE login=? AND active=1', (login_.strip().lower(),)).fetchone()
        if not u or not check_pw(password, u['pw']):
            return None
        token = secrets.token_urlsafe(32)
        c.execute('INSERT INTO sessions VALUES(?,?,?)', (token, u['id'], now()))
        return token


def session_user(token):
    if not token:
        return None
    with conn() as c:
        return c.execute('SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND u.active=1 AND s.created>?',
                         (token, now() - 60 * 86400)).fetchone()


def logout(token):
    with conn() as c:
        c.execute('DELETE FROM sessions WHERE token=?', (token,))


def users(active_only=True):
    with conn() as c:
        return c.execute('SELECT * FROM users' + (' WHERE active=1' if active_only else '') + ' ORDER BY id').fetchall()


def user(uid):
    with conn() as c:
        return c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()


def add_user(login_, name, password, role='manager'):
    with conn() as c:
        c.execute('INSERT INTO users(login,name,pw,role,created) VALUES(?,?,?,?,?)',
                  (login_.strip().lower(), name.strip(), hash_pw(password), role, now()))


def set_password(uid, password):
    with conn() as c:
        c.execute('UPDATE users SET pw=? WHERE id=?', (hash_pw(password), uid))
        c.execute('DELETE FROM sessions WHERE user_id=?', (uid,))


def set_active(uid, active):
    with conn() as c:
        c.execute('UPDATE users SET active=? WHERE id=?', (1 if active else 0, uid))
        if not active:
            c.execute('DELETE FROM sessions WHERE user_id=?', (uid,))


def tg_code(uid):
    """Код привязки Telegram: 6 цифр, не меняется при повторных нажатиях (чтобы старая ссылка не «протухала»)."""
    with conn() as c:
        r = c.execute('SELECT tg_code FROM users WHERE id=?', (uid,)).fetchone()
        if r and r['tg_code'] and r['tg_code'].isdigit() and len(r['tg_code']) == 6:
            return r['tg_code']
        while True:
            code = f'{secrets.randbelow(900000) + 100000}'
            if not c.execute('SELECT 1 FROM users WHERE tg_code=?', (code,)).fetchone():
                break
        c.execute('UPDATE users SET tg_code=? WHERE id=?', (code, uid))
    return code


def link_tg(code, chat_id):
    code = re.sub(r'\s', '', str(code or '')).lower()
    if not code:
        return None
    with conn() as c:
        u = c.execute('SELECT * FROM users WHERE tg_code=? AND active=1', (code,)).fetchone()
        if not u:
            return None
        c.execute('UPDATE users SET tg_chat=NULL WHERE tg_chat=?', (chat_id,))
        c.execute('UPDATE users SET tg_chat=?, tg_code=NULL WHERE id=?', (chat_id, u['id']))
        return u


def unlink_tg(uid):
    with conn() as c:
        c.execute('UPDATE users SET tg_chat=NULL WHERE id=?', (uid,))


def user_by_chat(chat_id):
    with conn() as c:
        return c.execute('SELECT * FROM users WHERE tg_chat=? AND active=1', (chat_id,)).fetchone()


def tg_users():
    with conn() as c:
        return c.execute('SELECT * FROM users WHERE active=1 AND tg_chat IS NOT NULL').fetchall()


# ---------------------------------------------------------------- клиенты
def event(c, client_id, user_id, kind, text):
    c.execute('INSERT INTO events(client_id,user_id,kind,text,created) VALUES(?,?,?,?,?)', (client_id, user_id, kind, text, now()))
    c.execute('UPDATE clients SET updated=? WHERE id=?', (now(), client_id))


def create_client(name, phone, source='other', user_id=None, owner_id=None, city='', obj='', comment='', amount=0):
    with conn() as c:
        cur = c.execute('INSERT INTO clients(name,phone,phone_norm,source,stage,owner_id,amount,city,object,comment,created,updated,stage_changed)'
                        ' VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (name.strip() or 'Без имени', phone.strip(), norm_phone(phone), source if source in SOURCES else 'other',
                         'new', owner_id, int(amount or 0), city.strip(), obj.strip(), comment.strip(), now(), now(), now()))
        cid = cur.lastrowid
        event(c, cid, user_id, 'system', f'Клиент добавлен · источник: {SOURCES.get(source, "Другое")}')
        return cid


def client(cid):
    with conn() as c:
        return c.execute('SELECT * FROM clients WHERE id=?', (cid,)).fetchone()


def find_by_phone(phone):
    p = norm_phone(phone)
    if len(p) < 10:
        return None
    with conn() as c:
        return c.execute("SELECT * FROM clients WHERE phone_norm=? ORDER BY stage IN ('won','lost'), updated DESC LIMIT 1", (p,)).fetchone()


def find_by_avito(link):
    link = (link or '').strip().split('?')[0].rstrip('/')
    if len(link) < 25:
        return None
    with conn() as c:
        return c.execute("SELECT * FROM clients WHERE avito_link<>'' AND rtrim(avito_link,'/')=? ORDER BY updated DESC LIMIT 1", (link,)).fetchone()


def add_avito_lead(cid, user_id, chat_text, is_new):
    """Обращение с Авито: переписка в историю, счётчик обращений, «последняя заявка»."""
    with conn() as c:
        head = 'Заявка · Авито' if is_new else '🔁 Повторное обращение · Авито'
        text = chat_text.strip()
        event(c, cid, user_id, 'avito', head + (':\n' + text[:4000] if text else ''))
        c.execute('UPDATE clients SET last_lead=?, leads=COALESCE(leads,0)+1, updated=? WHERE id=?', (now(), now(), cid))


def add_avito_msg(cid, chat_text):
    """Следующее сообщение в уже начатом разговоре на Авито: только в историю, без счётчика обращений."""
    with conn() as c:
        text = (chat_text or '').strip()
        event(c, cid, None, 'avito', '💬 Сообщение · Авито' + (':\n' + text[:4000] if text else ''))


def update_client(cid, user_id, **fields):
    allowed = {'name', 'phone', 'source', 'owner_id', 'amount', 'city', 'object', 'comment', 'lost_reason', 'max_link', 'avito_link'}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    if 'phone' in fields:
        fields['phone_norm'] = norm_phone(fields['phone'])
    with conn() as c:
        old = c.execute('SELECT * FROM clients WHERE id=?', (cid,)).fetchone()
        c.execute('UPDATE clients SET ' + ','.join(f'{k}=?' for k in fields) + ', updated=? WHERE id=?', (*fields.values(), now(), cid))
        if 'owner_id' in fields and old and old['owner_id'] != fields['owner_id']:
            u = c.execute('SELECT name FROM users WHERE id=?', (fields['owner_id'],)).fetchone()
            event(c, cid, user_id, 'system', 'Ответственный: ' + (u['name'] if u else 'не назначен'))


def set_stage(cid, stage, user_id, reason=''):
    if stage not in STAGE_NAMES:
        return False
    with conn() as c:
        old = c.execute('SELECT stage FROM clients WHERE id=?', (cid,)).fetchone()
        if not old or old['stage'] == stage:
            return False
        c.execute('UPDATE clients SET stage=?, stage_changed=?, lost_reason=? WHERE id=?',
                  (stage, now(), reason if stage == 'lost' else '', cid))
        event(c, cid, user_id, 'stage', f'{STAGE_NAMES[old["stage"]]} → {STAGE_NAMES[stage]}' + (f' · причина: {reason}' if reason else ''))
        if stage in ('won', 'lost'):   # сделка закрыта — открытые напоминания больше не нужны
            n = c.execute('UPDATE tasks SET done=? WHERE client_id=? AND done IS NULL', (now(), cid)).rowcount
            if n:
                event(c, cid, user_id, 'system', f'Открытые задачи закрыты автоматически ({n})')
        return True


def add_note(cid, user_id, text):
    with conn() as c:
        event(c, cid, user_id, 'note', text.strip())


def add_quote(cid, number, total, summary, source, payload=None, user_id=None):
    import json
    with conn() as c:
        try:
            c.execute('INSERT INTO quotes(client_id,number,total,summary,source,created,payload,user_id) VALUES(?,?,?,?,?,?,?,?)',
                      (cid, number or '', int(total or 0), summary or '', source, now(),
                       json.dumps(payload, ensure_ascii=False) if payload else None, user_id))
        except sqlite3.IntegrityError:
            return False
        c.execute('UPDATE clients SET amount=? WHERE id=? AND (amount IS NULL OR amount=0 OR stage IN (\'new\',\'contacted\',\'discuss\',\'quote\',\'meeting\'))',
                  (int(total or 0), cid))
        event(c, cid, user_id, 'quote', (f'КП № GL-{number} · {rub(total)}' if source == 'crm' else f'Расчёт № GL-{number} · {rub(total)}')
              if number else f'Расчёт · {rub(total)}')
        return True


def save_crm_quote(cid, number, total, summary, payload, user_id):
    """КП, сформированное в CRM (с клиентом или без). Возвращает id записи."""
    import json
    if cid:
        add_quote(cid, number, total, summary, 'crm', payload, user_id)
        with conn() as c:
            return c.execute('SELECT id FROM quotes WHERE client_id=? AND number=?', (cid, number)).fetchone()['id']
    with conn() as c:
        return c.execute('INSERT INTO quotes(client_id,number,total,summary,source,created,payload,user_id) VALUES(?,?,?,?,?,?,?,?)',
                         (None, number, int(total), summary, 'crm', now(), json.dumps(payload, ensure_ascii=False), user_id)).lastrowid


def quote_row(qid):
    with conn() as c:
        return c.execute('SELECT q.*, cl.name AS client_name, cl.phone AS client_phone, cl.max_link AS client_max, u.name AS user_name FROM quotes q '
                         'LEFT JOIN clients cl ON cl.id=q.client_id LEFT JOIN users u ON u.id=q.user_id WHERE q.id=?', (qid,)).fetchone()


def recent_crm_quotes(limit=15):
    with conn() as c:
        return c.execute("SELECT q.*, cl.name AS client_name FROM quotes q LEFT JOIN clients cl ON cl.id=q.client_id "
                         "WHERE q.source='crm' ORDER BY q.created DESC LIMIT ?", (limit,)).fetchall()


def quotes(cid):
    with conn() as c:
        return c.execute('SELECT * FROM quotes WHERE client_id=? ORDER BY created DESC', (cid,)).fetchall()


def events(cid):
    with conn() as c:
        return c.execute('SELECT e.*, u.name AS user_name FROM events e LEFT JOIN users u ON u.id=e.user_id WHERE client_id=? ORDER BY e.created DESC, e.id DESC',
                         (cid,)).fetchall()


def avito_token(q):
    """Из вставленной ссылки Авито — то, по чему узнать клиента: id чата (u2i-…) или номер объявления."""
    q = (q or '').strip()
    m = re.search(r'messenger/channel/([\w~-]{6,})', q) or re.fullmatch(r'((?:u2i|u2u|i2u)-[\w~-]{6,})', q)
    if m:
        return m.group(1)
    if 'avito.ru' in q.lower():
        m = re.search(r'_(\d{7,})(?:[/?#]|$)', q) or re.search(r'[/=](\d{7,})(?:[/?#&]|$)', q)
        if m:
            return m.group(1)
    return ''


def find_by_avito_any(q):
    """Все клиенты (в том числе закрытые), у которых ссылка Авито или комментарий содержит этот чат / объявление."""
    tok = avito_token(q)
    if not tok:
        return []
    like = '%' + tok + '%'
    with conn() as c:
        return c.execute("SELECT * FROM clients WHERE avito_link LIKE ? OR comment LIKE ? ORDER BY stage IN ('won','lost'), updated DESC",
                         (like, like)).fetchall()


def board(q='', owner=None, source=None, closed_days=30):
    sql = ('SELECT cl.*, u.name AS owner_name, '
           '(SELECT MIN(due) FROM tasks t WHERE t.client_id=cl.id AND t.done IS NULL) AS next_due, '
           '(SELECT title FROM tasks t WHERE t.client_id=cl.id AND t.done IS NULL ORDER BY due LIMIT 1) AS next_title '
           'FROM clients cl LEFT JOIN users u ON u.id=cl.owner_id WHERE 1=1')
    args = []
    tok = avito_token(q)
    if tok:
        sql += ' AND (cl.avito_link LIKE ? OR cl.comment LIKE ?)'
        args += ['%' + tok + '%'] * 2
    elif q:
        like = '%' + q.strip().lower().replace('ё', 'е') + '%'
        digits = norm_phone(q) if re.sub(r'\D', '', q) else ''
        sql += ' AND (ulower(cl.name) LIKE ? OR ulower(cl.city) LIKE ? OR ulower(cl.object) LIKE ? OR ulower(cl.comment) LIKE ?' + (' OR cl.phone_norm LIKE ?' if digits else '') + ')'
        args += [like] * 4 + (['%' + re.sub(r'\D', '', q)[-10:] + '%'] if digits else [])
    if owner == 'none':
        sql += ' AND cl.owner_id IS NULL'
    elif owner:
        sql += ' AND cl.owner_id=?'; args.append(int(owner))
    if source in SOURCES:
        sql += ' AND cl.source=?'; args.append(source)
    sql += " AND (cl.stage NOT IN ('won','lost') OR cl.stage_changed>?)"
    args.append(now() - closed_days * 86400)
    sql += ' ORDER BY cl.updated DESC'
    with conn() as c:
        rows = c.execute(sql, args).fetchall()
    cols = {k: [] for k, _ in STAGES}
    for r in rows:
        cols.setdefault(r['stage'], []).append(r)
    return cols


TOUCHES = {
    'wrote': '✉️ Написали клиенту в MAX',
    'answered': '💬 Клиент ответил',
    'noanswer': '⏳ Клиент не отвечает',
    'meeting': '📅 Договорились о встрече',
    'kp_sent': '📄 КП отправлено клиенту',
    'thinking': '🤔 Клиент думает',
}


def touch(cid, user_id, kind, text=''):
    """Касание: любая связь с клиентом. Пишется в историю, обновляет «последний контакт»."""
    label = TOUCHES.get(kind, '✉️ Связь с клиентом')
    with conn() as c:
        event(c, cid, user_id, 'touch', label + (f' · {text.strip()}' if text and text.strip() else ''))
        c.execute('UPDATE clients SET last_touch=? WHERE id=?', (now(), cid))
    return label


def board_summary(owner=None):
    with conn() as c:
        w = ' AND cl.owner_id=?' if owner else ''
        a = (owner,) if owner else ()
        new = c.execute(f"SELECT COUNT(*) FROM clients cl WHERE stage='new'{w}", a).fetchone()[0]
        no_task = c.execute(f"SELECT COUNT(*) FROM clients cl WHERE stage NOT IN ('won','lost'){w} AND NOT EXISTS "
                            "(SELECT 1 FROM tasks t WHERE t.client_id=cl.id AND t.done IS NULL)", a).fetchone()[0]
        late = c.execute('SELECT COUNT(*) FROM tasks t LEFT JOIN clients cl ON cl.id=t.client_id WHERE t.done IS NULL AND t.due<?'
                         + (' AND (t.user_id=? OR t.user_id IS NULL)' if owner else ''), (now(), *a)).fetchone()[0]
        pipe = c.execute(f"SELECT COUNT(*), COALESCE(SUM(amount),0) FROM clients cl WHERE stage NOT IN ('won','lost'){w}", a).fetchone()
    return {'new': new, 'no_task': no_task, 'late': late, 'open': pipe[0], 'open_sum': pipe[1]}


# ---------------------------------------------------------------- задачи
def add_task(cid, user_id, title, due, created_by=None):
    with conn() as c:
        cur = c.execute('INSERT INTO tasks(client_id,user_id,title,due,created,created_by) VALUES(?,?,?,?,?,?)',
                        (cid, user_id, title.strip() or 'Связаться с клиентом', due, now(), created_by))
        if cid:
            event(c, cid, created_by, 'task', f'Задача: {title.strip()} · {fmt_dt(due)}')
        return cur.lastrowid


def task(tid):
    with conn() as c:
        return c.execute('SELECT t.*, cl.name AS client_name, cl.phone AS client_phone FROM tasks t LEFT JOIN clients cl ON cl.id=t.client_id WHERE t.id=?',
                         (tid,)).fetchone()


def complete_task(tid, user_id):
    with conn() as c:
        t = c.execute('SELECT * FROM tasks WHERE id=? AND done IS NULL', (tid,)).fetchone()
        if not t:
            return None
        c.execute('UPDATE tasks SET done=? WHERE id=?', (now(), tid))
        if t['client_id']:
            event(c, t['client_id'], user_id, 'task_done', f'Выполнено: {t["title"]}')
        return t


def snooze_task(tid, due, user_id=None):
    with conn() as c:
        t = c.execute('SELECT * FROM tasks WHERE id=? AND done IS NULL', (tid,)).fetchone()
        if not t:
            return None
        c.execute('UPDATE tasks SET due=?, notified=NULL WHERE id=?', (due, tid))
        if user_id and not t['user_id']:
            c.execute('UPDATE tasks SET user_id=? WHERE id=?', (user_id, tid))
        return t


def client_tasks(cid, open_only=True):
    with conn() as c:
        return c.execute('SELECT t.*, u.name AS user_name FROM tasks t LEFT JOIN users u ON u.id=t.user_id WHERE client_id=?'
                         + (' AND done IS NULL' if open_only else '') + ' ORDER BY due', (cid,)).fetchall()


def task_list(user_id=None):
    sql = ('SELECT t.*, cl.name AS client_name, cl.phone AS client_phone, cl.max_link AS client_max, cl.stage AS client_stage, u.name AS user_name '
           'FROM tasks t LEFT JOIN clients cl ON cl.id=t.client_id LEFT JOIN users u ON u.id=t.user_id WHERE t.done IS NULL')
    args = []
    if user_id:
        sql += ' AND (t.user_id=? OR t.user_id IS NULL)'; args.append(user_id)
    with conn() as c:
        return c.execute(sql + ' ORDER BY t.due', args).fetchall()


def due_tasks():
    with conn() as c:
        return c.execute('SELECT t.*, cl.name AS client_name, cl.phone AS client_phone FROM tasks t LEFT JOIN clients cl ON cl.id=t.client_id '
                         'WHERE t.done IS NULL AND t.notified IS NULL AND t.due<=?', (now(),)).fetchall()


def mark_notified(tid):
    with conn() as c:
        c.execute('UPDATE tasks SET notified=? WHERE id=?', (now(), tid))


def take_client(cid, user_id):
    """«Взял в работу»: ответственный + этап «Связались» для новой заявки + задачи без исполнителя → ему."""
    with conn() as c:
        cl = c.execute('SELECT * FROM clients WHERE id=?', (cid,)).fetchone()
        if not cl:
            return None
        if cl['owner_id'] and cl['owner_id'] != user_id:
            return cl
        c.execute('UPDATE clients SET owner_id=? WHERE id=?', (user_id, cid))
        c.execute('UPDATE tasks SET user_id=? WHERE client_id=? AND user_id IS NULL AND done IS NULL', (user_id, cid))
        u = c.execute('SELECT name FROM users WHERE id=?', (user_id,)).fetchone()
        event(c, cid, user_id, 'system', f'Взял в работу: {u["name"] if u else ""}')
    return client(cid)


# ---------------------------------------------------------------- приём заявки из калькулятора / ботов
def ingest_lead(p):
    """Заявка с сайта/ботов. Возвращает (client_id, is_new_client)."""
    name = str(p.get('name') or '').strip()[:80]
    phone = str(p.get('phone') or '').strip()[:30]
    source = p.get('source') if p.get('source') in SOURCES else 'site'
    q = p.get('quote') or {}
    existing = find_by_phone(phone)
    is_new = not existing or existing['stage'] == 'won'
    if is_new:
        cid = create_client(name, phone, source, city=str(p.get('city') or ''), obj=str(p.get('object') or ''),
                            comment=str(p.get('comment') or ''), amount=q.get('total') or 0)
        with conn() as c:
            c.execute('UPDATE clients SET last_lead=?, leads=1 WHERE id=?', (now(), cid))
            if p.get('comment'):
                event(c, cid, None, 'lead', f'Заявка · {SOURCES.get(source, "")} · {p.get("comment")}')
        add_task(cid, None, 'Связаться с новым клиентом', now() + 15 * 60)
    else:
        cid = existing['id']
        with conn() as c:
            event(c, cid, None, 'lead', f'🔁 Повторная заявка · {SOURCES.get(source, "")}' + (f' · {p.get("comment")}' if p.get('comment') else ''))
            c.execute('UPDATE clients SET last_lead=?, leads=COALESCE(leads,1)+1 WHERE id=?', (now(), cid))
            if p.get('object') and not existing['object']:
                c.execute('UPDATE clients SET object=? WHERE id=?', (str(p['object']), cid))
            if p.get('city') and not existing['city']:
                c.execute('UPDATE clients SET city=? WHERE id=?', (str(p['city']), cid))
            has_task = c.execute('SELECT 1 FROM tasks WHERE client_id=? AND done IS NULL AND due<=?', (cid, now() + 3 * 3600)).fetchone()
        if existing['stage'] == 'lost':
            set_stage(cid, 'new', None)
        if not has_task:
            add_task(cid, existing['owner_id'], 'Повторная заявка — связаться с клиентом', now() + 15 * 60)
    if q:
        payload = None
        if isinstance(q.get('params'), dict) and isinstance(q.get('items'), list):
            # расчёт клиента можно открыть в «КП», поправить и отправить
            payload = {'params': {str(k): str(v) for k, v in q['params'].items()},
                       'items': [[str(i[0])[:90], int(i[1]), 0] for i in q['items'] if isinstance(i, (list, tuple)) and len(i) >= 2],
                       'note': '', 'client_name': name}
        add_quote(cid, str(q.get('number') or ''), q.get('total') or 0, str(q.get('summary') or ''), source, payload)
    return cid, is_new


def stats(days=30):
    since = now() - days * 86400
    with conn() as c:
        by_source = c.execute('SELECT source, COUNT(*) n FROM clients WHERE created>? GROUP BY source ORDER BY n DESC', (since,)).fetchall()
        total = c.execute('SELECT COUNT(*) FROM clients WHERE created>?', (since,)).fetchone()[0]
        won = c.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM clients WHERE stage IN ('contract','production','delivery','won') AND created>?", (since,)).fetchone()
        pipeline = c.execute("SELECT COALESCE(SUM(amount),0) FROM clients WHERE stage IN ('new','contacted','discuss','quote','meeting')").fetchone()[0]
        by_stage = {r['stage']: (r['n'], r['s']) for r in c.execute(
            "SELECT stage, COUNT(*) n, COALESCE(SUM(amount),0) s FROM clients WHERE stage NOT IN ('won','lost') OR stage_changed>? GROUP BY stage", (since,))}
        lost = c.execute("SELECT COALESCE(NULLIF(lost_reason,''),'Без причины') r, COUNT(*) n FROM clients WHERE stage='lost' AND stage_changed>? "
                         "GROUP BY r ORDER BY n DESC", (since,)).fetchall()
        by_owner = c.execute("SELECT COALESCE(u.name,'Не назначен') AS oname, COUNT(*) n, "
                             "SUM(CASE WHEN cl.stage IN ('contract','production','delivery','won') THEN 1 ELSE 0 END) deals, "
                             "COALESCE(SUM(CASE WHEN cl.stage IN ('contract','production','delivery','won') THEN cl.amount END),0) deals_sum "
                             "FROM clients cl LEFT JOIN users u ON u.id=cl.owner_id WHERE cl.created>? GROUP BY oname ORDER BY n DESC", (since,)).fetchall()
        quotes = c.execute("SELECT COUNT(*) FROM quotes WHERE source='crm' AND created>?", (since,)).fetchone()[0]
        lost_n = c.execute("SELECT COUNT(*) FROM clients WHERE stage='lost' AND stage_changed>?", (since,)).fetchone()[0]
    return {'total': total, 'by_source': by_source, 'deals': won[0], 'deals_sum': won[1], 'pipeline': pipeline, 'days': days,
            'by_stage': by_stage, 'lost': lost, 'lost_n': lost_n, 'by_owner': by_owner, 'quotes': quotes}


def meta_get(k, default=None):
    with conn() as c:
        r = c.execute('SELECT v FROM meta WHERE k=?', (k,)).fetchone()
        return r['v'] if r else default


def meta_set(k, v):
    with conn() as c:
        c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (k, str(v)))


def backup_bytes():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'crm-backup.sqlite3'
        src = sqlite3.connect(DB)
        dst = sqlite3.connect(path)
        with dst:
            src.backup(dst)
        src.close(); dst.close()
        return path.read_bytes()


# ---------------------------------------------------------------- договоры
def next_contract_number():
    """«26-001»: год + порядковый номер в году."""
    yy = datetime.now().strftime('%y')
    with conn() as c:
        rows = c.execute("SELECT number FROM contracts WHERE number LIKE ?", (yy + '-%',)).fetchall()
    seq = max([int(r['number'].split('-')[1]) for r in rows if r['number'].split('-')[1].isdigit()] + [0]) + 1
    return f'{yy}-{seq:03d}'


def save_contract(cid, qid, number, price, data, user_id, contract_id=None):
    import json
    js = json.dumps(data, ensure_ascii=False)
    with conn() as c:
        if price:   # сумма сделки = цена договора (воронка и статистика считают по ней)
            c.execute('UPDATE clients SET amount=?, updated=? WHERE id=?', (int(price), now(), cid))
        if contract_id:
            c.execute('UPDATE contracts SET number=?, price=?, data=?, updated=?, quote_id=? WHERE id=?',
                      (number, int(price or 0), js, now(), qid, contract_id))
            event(c, cid, user_id, 'note', f'Договор № {number} изменён · {rub(price)}')
            return contract_id
        new_id = c.execute('INSERT INTO contracts(client_id,quote_id,number,price,data,user_id,created,updated) VALUES(?,?,?,?,?,?,?,?)',
                           (cid, qid, number, int(price or 0), js, user_id, now(), now())).lastrowid
        event(c, cid, user_id, 'note', f'Договор № {number} сформирован · {rub(price)}')
        return new_id


def contract_row(ctid):
    with conn() as c:
        return c.execute('SELECT ct.*, cl.name AS client_name, u.name AS user_name FROM contracts ct '
                         'LEFT JOIN clients cl ON cl.id=ct.client_id LEFT JOIN users u ON u.id=ct.user_id WHERE ct.id=?',
                         (ctid,)).fetchone()


def client_contracts(cid):
    with conn() as c:
        return c.execute('SELECT * FROM contracts WHERE client_id=? ORDER BY created DESC', (cid,)).fetchall()


def contract_paid(ctid, key, label, amount, on, user_id):
    """Отметка оплаты по договору (аванс / остаток / сборка / кровля) — в data['paid'] и в историю клиента."""
    import json
    from datetime import datetime
    with conn() as c:
        row = c.execute('SELECT * FROM contracts WHERE id=?', (ctid,)).fetchone()
        if not row:
            return False
        data = json.loads(row['data'])
        paid = data.get('paid') or {}
        if on:
            paid[key] = datetime.now().strftime('%d.%m.%Y')
        else:
            paid.pop(key, None)
        data['paid'] = paid
        c.execute('UPDATE contracts SET data=? WHERE id=?', (json.dumps(data, ensure_ascii=False), ctid))
        event(c, row['client_id'], user_id, 'note',
              f'Договор № {row["number"]}: {label.lower()} {rub(amount)} — ' + ('оплачено' if on else 'отметка об оплате снята'))
        return True
