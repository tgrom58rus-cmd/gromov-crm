"""Уведомления с Авито через почту: сообщения покупателей, модерация и окончание объявлений, отзывы, кошелёк.

Авито на бесплатном тарифе не отдаёт чаты по API, но присылает на e-mail письмо «Вам пришло новое сообщение».
CRM раз в минуту заглядывает в отдельный почтовый ящик (IMAP), находит такие письма и отправляет сотрудникам
в Telegram. Письма только читаются (BODY.PEEK) — в ящике они остаются непрочитанными, ничего не удаляется.

Секреты Amvera:
  AVITO_MAIL           — адрес ящика, куда Авито шлёт уведомления (например, gromovles.avito@yandex.ru)
  AVITO_MAIL_PASSWORD  — пароль ПРИЛОЖЕНИЯ для этого ящика (не обычный пароль от почты)
  AVITO_IMAP_HOST      — необязательно; по умолчанию определяется по адресу (Яндекс, Mail.ru, Gmail, Rambler)
"""
import email
import html
import imaplib
import logging
import os
import re
from email.header import decode_header, make_header
from email.utils import parseaddr

log = logging.getLogger('crm.avito_mail')

HOSTS = {
    'yandex.ru': 'imap.yandex.ru', 'ya.ru': 'imap.yandex.ru', 'yandex.com': 'imap.yandex.ru', 'narod.ru': 'imap.yandex.ru',
    'mail.ru': 'imap.mail.ru', 'bk.ru': 'imap.mail.ru', 'list.ru': 'imap.mail.ru', 'inbox.ru': 'imap.mail.ru',
    'internet.ru': 'imap.mail.ru', 'gmail.com': 'imap.gmail.com', 'rambler.ru': 'imap.rambler.ru',
}
INBOX_URL = 'https://www.avito.ru/profile/messenger'
MAX_PER_TICK = 20
# служебные строки письма, которые не надо показывать как «текст сообщения»
JUNK = re.compile(r'(?i)(отписат|настройк|уведомлен|не отвечайте|автоматическ|служба поддержки|©|avito\.ru|авито\s*—|'
                  r'политик|конфиденциальн|приложени[ея] авито|скачайте|app store|google play|ответить|перейти в чат|'
                  r'открыть чат|посмотреть сообщени|прочитать|вам пришло|новое сообщение|новых сообщени|^\s*здравствуйте,?\s*[\wё]*\s*!?\s*$|'
                  r'^\s*[-_=*]{3,}\s*$|^\s*$)')


def config():
    user = os.getenv('AVITO_MAIL', '').strip()
    pw = os.getenv('AVITO_MAIL_PASSWORD', '').strip().replace(' ', '')
    host = os.getenv('AVITO_IMAP_HOST', '').strip() or HOSTS.get(user.rsplit('@', 1)[-1].lower(), '')
    return (user, pw, host) if user and pw and host else None


# ---------------------------------------------------------------- разбор письма
def _hdr(v):
    try:
        return str(make_header(decode_header(v or ''))).strip()
    except Exception:
        return (v or '').strip()


def _from_avito(addr):
    dom = addr.rsplit('@', 1)[-1].lower()
    return dom == 'avito.ru' or dom.endswith('.avito.ru')


def _html_to_text(s):
    s = re.sub(r'(?is)<(script|style|head)[^>]*>.*?</\1>', ' ', s)
    s = re.sub(r'(?is)<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', r' \2 [[\1]] ', s)
    s = re.sub(r'(?i)<br\s*/?>|</(p|div|tr|td|h\d|li|table)>', '\n', s)
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    return re.sub(r'[ \t\u00a0\u200b\u200c\u200d\ufeff]+', ' ', s)


def _bodies(msg):
    plain, rich = '', ''
    for part in msg.walk():
        if part.get_content_maintype() != 'text' or part.get_filename():
            continue
        try:
            raw = part.get_payload(decode=True) or b''
            text = raw.decode(part.get_content_charset() or 'utf-8', 'replace')
        except Exception:
            continue
        if part.get_content_subtype() == 'html':
            rich = rich or text
        else:
            plain = plain or text
    return plain, rich


def _links(raw_html, text):
    found = re.findall(r'href=["\'](https?://[^"\']+)["\']', raw_html or '', re.I) + re.findall(r'https?://[^\s<>"\'\]\[)]+', text or '')
    out = []
    for u in found:
        u = html.unescape(u).rstrip('.,;')
        if u not in out:
            out.append(u)
    return out


def _chat_link(links):
    """Ссылка «перейти в чат»: прямая на мессенджер, иначе редирект Авито с упоминанием messenger/channel."""
    safe = [u for u in links if re.match(r'https://([a-z0-9-]+\.)*avito\.ru/', u, re.I)]
    for u in safe:
        if re.search(r'/profile/messenger/channel/|/messenger/channel/', u):
            return u.split('?')[0]
    for u in safe:
        if re.search(r'(?i)messenger|channel|chat', u) and not re.search(r'(?i)unsubscribe|settings|notification', u):
            return u
    return INBOX_URL


def chat_key(link):
    """Ссылка годится для привязки к клиенту, только если это прямая ссылка на конкретный чат."""
    link = (link or '').split('?')[0]
    return link if re.search(r'avito\.ru/(profile/)?messenger/channel/[\w~-]{6,}', link) else ''


def _item(text, subject):
    for pat in (r'(?i)по объявлению\s*[«"„]?([^\n«»"“”]{3,90})', r'(?i)объявлени[ею]\s*[«"„]([^«»"“”\n]{3,90})'):
        m = re.search(pat, subject + '\n' + text)
        if m:
            return m.group(1).strip(' .:—-')
    return ''


def _sender(text, subject, from_name):
    for pat in (r'(?m)^\s*([A-ZА-ЯЁ][а-яёa-z\-]{1,25}(?:\s[A-ZА-ЯЁ][а-яёa-z\-]{1,25})?)\s+(?:по объявлению|пишет|написал)',
                r'(?i)(?:сообщение от|написал[аи]?|пишет)\s*:?\s*([A-ZА-ЯЁ][\w\-ёЁ]{1,25}(?:\s[A-ZА-ЯЁ][\w\-ёЁ]{1,25})?)',
                r'(?m)^\s*([A-ZА-ЯЁ][а-яёa-z\-]{1,25}(?:\s[A-ZА-ЯЁ][а-яёa-z\-]{1,25})?)\s*:\s*\S'):
        m = re.search(pat, subject + '\n' + text)
        if m and m.group(1).lower() not in ('авито', 'avito', 'здравствуйте', 'объявление'):
            return m.group(1).strip()
    if from_name and not re.search(r'(?i)avito|авито', from_name):
        return from_name
    return ''


def _snippet(text, item, sender):
    lines = []
    for ln in text.splitlines():
        ln = re.sub(r'\[\[[^\]]*\]\]', '', ln).strip(' \t>|')
        if not ln or JUNK.search(ln) or re.fullmatch(r'[\d\s:.,]+', ln):
            continue
        if item and (ln.strip(' «»"').startswith(item[:20]) or 'по объявлению' in ln.lower()):
            continue
        if sender:
            if ln.strip().rstrip(':') == sender:
                continue
            ln = re.sub(r'^' + re.escape(sender) + r'\s*:\s*', '', ln)
        lines.append(ln)
        if sum(len(x) for x in lines) > 600:
            break
    return '\n'.join(lines)[:700].strip()


# Служебные письма Авито, о которых стоит знать сразу. Порядок важен: отзыв и кошелёк проверяем раньше «сообщения».
KINDS = (
    ('review', re.compile(r'(?i)отзыв')),
    ('wallet', re.compile(r'(?i)недостаточно (средств|денег)|не хватает (средств|денег)|пополните|пополнить (кошел|баланс)|'
                          r'(заканчива|закончил)\w*\s+(деньги|средства)|низк\w+ баланс|баланс\w*\s+(ниже|скоро|почти)|'
                          r'кошел\w+.{0,40}(пуст|законч|мало)|продвижение (остановлен|приостановлен)')),
    ('moderation', re.compile(r'(?i)отклон[её]н|заблокирован|блокировк|не прош(ло|ли|ла) (модерац|проверк)|нарушени\w+ правил|'
                              r'требу\w+ (исправлен|изменен)|исправьте объявлен|отправлено на доработку')),
    ('expire', re.compile(r'(?i)истека|заканчива\w+ срок|срок (размещения|публикации)|скоро (закончится|снимется|перестанет)|'
                          r'снят\w* с публикации|перестал\w* показываться|перестанет показываться|деактивир|ушл\w+ в архив|'
                          r'перенес\w+ в архив|в архиве|публикация (закончилась|завершена)|размещение (закончилось|завершено)')),
)


def _first_link(links):
    for u in links:
        if re.match(r'https://([a-z0-9-]+\.)*avito\.ru/', u, re.I) and not re.search(r'(?i)unsubscribe|settings|notification|/help|support|\.(png|jpe?g|gif)', u):
            return u
    return 'https://www.avito.ru/profile'


def _service(kind, subject, text, rich, plain):
    text_clean = re.sub(r'\n\s*\n+', '\n', text)
    item = _item(text_clean, subject)
    rating = ''
    if kind == 'review':
        m = re.search(r'(?i)оценк\w*\s*:?\s*([1-5])|([1-5])\s*(?:из\s*5|★|звезд)', subject + '\n' + text_clean)
        rating = (m.group(1) or m.group(2)) if m else ('' if '★' not in text_clean else str(min(5, text_clean.count('★'))))
    lines = []
    for ln in text_clean.splitlines():
        ln = re.sub(r'\[\[[^\]]*\]\]', '', ln)
        ln = re.sub(r'https?://\S+', '', ln).strip(' \t>|:')             # ссылки — в кнопке, в тексте не нужны
        if not ln or len(ln) < 3 or re.fullmatch(r'[\d\s:.,★☆]+', ln):
            continue
        if re.fullmatch(r'(?i)(ответить|перейти|открыть|посмотреть|продлить|пополнить|исправить|подробнее)\b.{0,30}', ln):
            continue
        if kind == 'review' and re.match(r'(?i)оценк', ln):
            continue
        if re.search(r'(?i)отписат|настройк\w* уведомлен|не отвечайте|автоматическ|©|политик|конфиденциальн|app store|google play|скачайте|^\s*здравствуйте', ln):
            continue
        if ln.strip() == subject.strip():
            continue
        lines.append(ln)
        if sum(len(x) for x in lines) > 450:
            break
    return {'kind': kind, 'subject': subject[:200], 'item': item[:120], 'rating': rating, 'text': '\n'.join(lines)[:500].strip(),
            'link': _first_link(_links(rich, plain))}


def parse(raw):
    """bytes письма → dict с полем kind или None, если письмо не от настоящего Авито.
    kind: message — сообщение покупателя; review, wallet, moderation, expire — служебные; other — прочее (не пересылаем)."""
    msg = email.message_from_bytes(raw)
    from_name, addr = parseaddr(_hdr(msg.get('From')))
    subject = _hdr(msg.get('Subject'))
    if not _from_avito(addr):
        return None
    plain, rich = _bodies(msg)
    text = plain if plain.strip() else _html_to_text(rich)
    msgid = (msg.get('Message-ID') or '').strip()[:200]
    for kind, rx in KINDS:                       # сначала по теме письма — она надёжнее всего
        if rx.search(subject):
            return dict(_service(kind, subject, text, rich, plain), msgid=msgid)
    if not re.search(r'(?i)сообщени|написал|messenger', subject + ' ' + text[:3000]):
        for kind, rx in KINDS:                   # тема не подсказала — смотрим начало текста
            if rx.search(text[:1500]):
                return dict(_service(kind, subject, text, rich, plain), msgid=msgid)
        return {'kind': 'other', 'subject': subject[:200], 'msgid': msgid}
    text_clean = re.sub(r'\n\s*\n+', '\n', text)
    item = _item(text_clean, subject)
    sender = _sender(text_clean, subject, from_name)
    return {'kind': 'message', 'subject': subject[:200], 'sender': sender[:60], 'item': item[:120],
            'text': _snippet(text_clean, item, sender), 'link': _chat_link(_links(rich, plain)),
            'msgid': (msg.get('Message-ID') or '').strip()[:200]}


# ---------------------------------------------------------------- почтовый ящик
def _junk_folders(M):
    out = []
    try:
        typ, data = M.list()
        for row in data or []:
            s = row.decode('utf-8', 'replace') if isinstance(row, bytes) else str(row)
            if re.search(r'\\Junk|\\Spam', s, re.I) or re.search(r'"(Spam|Junk|&BCEEPwQwBDw-)"\s*$', s):
                name = s.rsplit(' "/" ', 1)[-1].rsplit(' "|" ', 1)[-1].rsplit(' "." ', 1)[-1].strip().strip('"')
                if name and name not in out:
                    out.append(name)
    except Exception:
        pass
    return out[:2]


def fetch_new(state):
    """Синхронно (вызывать через asyncio.to_thread). state — dict {папка: [uidvalidity, last_uid]}, обновляется на месте.
    Первый запуск по папке только запоминает текущее место — старые письма не рассылаются."""
    cfg = config()
    if not cfg:
        return []
    user, pw, host = cfg
    found = []
    M = imaplib.IMAP4_SSL(host, 993, timeout=25)
    try:
        M.login(user, pw)
        for folder in ['INBOX'] + _junk_folders(M):
            try:
                typ, _ = M.select(folder if folder == 'INBOX' else '"%s"' % folder, readonly=True)
                if typ != 'OK':
                    continue
                typ, data = M.response('UIDVALIDITY')
                validity = (data[0].decode() if data and data[0] else '0')
                typ, data = M.uid('search', None, 'ALL')
                uids = [int(x) for x in (data[0].split() if data and data[0] else [])]
                top = max(uids) if uids else 0
                prev = state.get(folder)
                if not prev or str(prev[0]) != validity:
                    state[folder] = [validity, top]
                    continue
                new = [u for u in uids if u > int(prev[1])][-MAX_PER_TICK:]
                for uid in new:
                    typ, data = M.uid('fetch', str(uid), '(BODY.PEEK[])')
                    raw = next((p[1] for p in data or [] if isinstance(p, tuple)), None)
                    if raw:
                        try:
                            m = parse(raw)
                        except Exception:
                            log.exception('Avito mail parse failed')
                            m = None
                        if m:
                            m['folder'] = folder
                            found.append(m)
                state[folder] = [validity, max([int(prev[1])] + new)]
            except Exception as e:
                if folder == 'INBOX':
                    raise
                log.warning('IMAP folder %s skipped: %s', folder, e)   # «Спам» не открылся — входящие всё равно проверяем
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return found
