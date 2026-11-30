"""Разбор скопированной переписки с Авито: имя, телефон, объявление, размеры, город, ссылки.

Мессенджер Авито на бесплатном тарифе не отдаёт данные по API, поэтому сотрудник просто копирует
чат и вставляет его в CRM. Разбор эвристический — все поля потом можно поправить руками.
"""
import re

from kp.delivery import CITIES

OUR_PHONES = {'9998841936', '9150394755'}
EXTRA_CITIES = ['Никольск', 'Пензенская область', 'Самарская область', 'Саратовская область', 'Московская область',
                'Подмосковье', 'Кузнецк', 'Сурск', 'Городище', 'Лунино', 'Шемышейка', 'Мокшан', 'Бессоновка', 'Спасск',
                'Белинский', 'Колышлей', 'Ртищево', 'Петровск', 'Вольск', 'Энгельс', 'Новокуйбышевск', 'Чапаевск',
                'Рузаевка', 'Ковылкино', 'Инза', 'Димитровград']
STOP_WORDS = {
    'сегодня', 'вчера', 'вы', 'я', 'авито', 'avito', 'онлайн', 'online', 'был', 'была', 'были', 'отправить', 'сообщение',
    'сообщения', 'здравствуйте', 'добрый', 'доброе', 'привет', 'спасибо', 'да', 'нет', 'хорошо', 'ок', 'ok', 'сруб', 'срубы',
    'баня', 'бани', 'дом', 'дома', 'объявление', 'прочитано', 'доставлено', 'написать', 'позвонить', 'показать', 'телефон',
    'частное', 'лицо', 'компания', 'продавец', 'покупатель', 'отзывы', 'отзыв', 'ответить', 'чат', 'чаты', 'все', 'новые',
    'непрочитанные', 'избранное', 'архив', 'профиль', 'на', 'сайте', 'с', 'в', 'добрый день', 'день', 'вечер', 'утро',
    'января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
    'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье', 'актуально', 'интересует', 'цена',
    'можно', 'подскажите', 'скажите', 'сколько', 'стоит', 'размер', 'добавить', 'фото', 'видео', 'файл', 'изображение',
    'громов', 'лес', 'громов лес', 'реклама', 'продвижение', 'безопасная', 'сделка', 'доставка'}
MONTHS = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')

PHONE_RE = re.compile(r'(?<!\d)(?:\+?7|8)?[\s\-\(\.]*9\d{2}[\s\-\)\.]*\d{3}[\s\-\.]*\d{2}[\s\-\.]*\d{2}(?!\d)')
LINK_RE = re.compile(r'https?://(?:www\.|m\.)?avito\.ru/[^\s<>"\'«»]+', re.I)
SIZE_RE = re.compile(r'(?<![\d.,])(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:[xхXХ×*]|на)\s*(\d{1,2}(?:[.,]\d{1,2})?)(?!\d|[.,]\d)')
PRICE_RE = re.compile(r'\d[\d\s\u00a0]{2,}\s?(?:₽|руб)', re.I)
TIME_RE = re.compile(r'^\d{1,2}[:.]\d{2}$')
NAME_INTRO = re.compile(r'(?i:меня зовут|с вами|на связи|это)\s+([А-ЯЁ][а-яё]{1,20}(?:\s+[А-ЯЁ][а-яё]{1,20})?)')


def _city_patterns():
    names = sorted(set(list(CITIES) + EXTRA_CITIES), key=len, reverse=True)
    out = []
    for n in names:
        if ' ' in n or '-' in n:
            pat = re.escape(n)
        else:
            stem = n[:-1] if len(n) > 4 and n[-1] in 'аяоеьйы' else n
            pat = re.escape(stem) + r'[а-яё]{0,3}'
        out.append((n, re.compile(r'(?<![а-яёА-ЯЁ])' + pat + r'(?![а-яёА-ЯЁ])', re.I)))
    return out


CITY_PATTERNS = _city_patterns()


def _num(s):
    s = s.replace(',', '.')
    return s[:-2] if s.endswith('.0') else s


def find_phone(text):
    for m in PHONE_RE.finditer(text or ''):
        d = re.sub(r'\D', '', m.group(0))
        d10 = d[-10:]
        if len(d10) == 10 and d10[0] == '9' and d10 not in OUR_PHONES and len(d) in (10, 11):
            return '+7 ' + f'{d10[:3]} {d10[3:6]}-{d10[6:8]}-{d10[8:]}'
    return ''


def find_links(text):
    chat = ad = ''
    for m in LINK_RE.finditer(text or ''):
        url = m.group(0).rstrip('.,;:)!?')
        if 'messenger' in url or '/channel/' in url:
            chat = chat or url
        elif re.search(r'_\d{6,}', url) or re.search(r'/\d{8,}', url):
            ad = ad or url
    return chat, ad


REGION_PATTERNS = [('Пензенская область', r'пензенск\w*\s+обл'), ('Саратовская область', r'саратовск\w*\s+обл'),
                   ('Самарская область', r'самарск\w*\s+обл'), ('Московская область', r'московск\w*\s+обл|подмосков')]
REGIONS = {'Пензенская область', 'Самарская область', 'Саратовская область', 'Московская область', 'Подмосковье'}


def find_city(text, skip=''):
    if skip:
        text = (text or '').replace(skip, ' ')
    best = None
    for name, pat in CITY_PATTERNS:
        if name in REGIONS:
            continue
        m = pat.search(text or '')
        if m and (best is None or m.start() < best[1]):
            best = (name, m.start())
    if best:
        return best[0]
    for name, pat in REGION_PATTERNS:
        if re.search(pat, text or '', re.I):
            return name
    return ''


def find_size(text):
    for m in SIZE_RE.finditer(text or ''):
        a, b = float(m.group(1).replace(',', '.')), float(m.group(2).replace(',', '.'))
        if 2 <= a <= 20 and 2 <= b <= 20:
            return f'{_num(m.group(1))}×{_num(m.group(2))}'.replace('.', ',')
    return ''


def _is_name(line):
    s = line.strip().strip(':,.!')
    if not s or len(s) > 30 or any(ch.isdigit() for ch in s) or TIME_RE.match(s):
        return False
    low = s.lower()
    if low in STOP_WORDS or any(w in low for w in MONTHS):
        return False
    words = s.split()
    if not 1 <= len(words) <= 3:
        return False
    if any(w.lower() in STOP_WORDS for w in words):
        return False
    return all(re.fullmatch(r'[А-ЯЁA-Z][а-яёa-z\-]{1,20}\.?', w) for w in words)


def find_name(text):
    m = NAME_INTRO.search(text or '')
    if m and m.group(1).split()[0].lower() not in STOP_WORDS:
        return m.group(1)
    for line in (text or '').splitlines():
        if _is_name(line):
            return line.strip().strip(':,.!')
    return ''


def find_object(text):
    size = find_size(text)
    title = ''
    for line in (text or '').splitlines():
        s = line.strip()
        low = s.lower()
        if not (4 < len(s) < 90) or '?' in s or PHONE_RE.search(s) or not re.search(r'сруб|бан|дом|барн|беседк|гостев', low):
            continue
        if PRICE_RE.search(s) or (len(s) < 60 and low.startswith(('сруб', 'баня', 'бани', 'дом', 'гостев', 'барнхаус', 'беседк'))):
            title = PRICE_RE.sub('', s).strip(' ·,-—|')
            break
    if title:
        title = title[:1].upper() + title[1:]
        return title[:200]
    low = (text or '').lower()
    kind = 'Дом' if re.search(r'\bдом', low) and 'бан' not in low else 'Баня' if 'бан' in low else 'Сруб' if 'сруб' in low else ''
    return (f'{kind} {size}' if kind and size else kind or (f'Сруб {size}' if size else '')).strip()


def parse(text):
    text = (text or '').replace('\r\n', '\n').replace('\u00a0', ' ')[:20000]
    chat, ad = find_links(text)
    name = find_name(text)
    return {
        'name': name,
        'phone': find_phone(text),
        'object': find_object(text),
        'city': find_city(text, name),
        'chat_link': chat,
        'ad_link': ad,
    }
