"""Фирменное PDF-КП «Громов Лес» (2 страницы, A4).

Только оформление: все суммы и позиции берутся из calculator.calc_banya / cost_items —
здесь ничего не пересчитывается.
"""
import io
import re
from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from .calculator import CUT_STYLES, partition_label

ROOT = Path(__file__).parent
FONTS = ROOT / 'assets' / 'fonts'
PHOTOS = ROOT / 'assets' / 'web' / 'tg'

MAX_URL = 'https://max.ru/u/f9LHodD0cOIKZV58g4vahvlwTiIs7SGXuQ6i-KXjoA5_3qKUJ3rQpBH8seo'
CHANNEL_URL = 'https://t.me/gromovles'
PHONE = '+7 999 884-19-36'
PHONE_URL = 'tel:+79998841936'

# Палитра сайта
INK = HexColor('#24382b')
DARK = HexColor('#1a2a20')
PAPER = HexColor('#f3ecdf')
SOFT = HexColor('#f8f2e7')
LINE = HexColor('#e2d7c3')
TEXT = HexColor('#2c2821')
MUTED = HexColor('#7a6e5d')
BRONZE = HexColor('#b07a3c')
PALE = HexColor('#eadbb7')
CREAM = HexColor('#f5ecd9')
MOSS = HexColor('#5f7a52')

W, H = A4
M = 40  # поля

_fonts_ready = False


def _fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    for name, file in (('Serif', 'CormorantGaramond-Medium.ttf'), ('SerifBold', 'CormorantGaramond-SemiBold.ttf'),
                       ('SerifItalic', 'CormorantGaramond-Italic.ttf'), ('Sans', 'DejaVuSans.ttf'),
                       ('SansBold', 'DejaVuSans-Bold.ttf')):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
    _fonts_ready = True


def _m(x):
    """Число метров с запятой: 2.5 -> «2,5»."""
    return f'{float(x):g}'.replace('.', ',')


def _rub(n):
    return f'{int(round(n)):,}'.replace(',', ' ') + ' ₽'


def _photo(name, w, h):
    """Обрезка под пропорцию и сжатие (PDF остаётся лёгким)."""
    from PIL import Image
    path = (ROOT / 'assets' / 'web' / name) if '/' in name else PHOTOS / name
    with Image.open(path) as im:
        im = im.convert('RGB')
        iw, ih = im.size
        target = w / h
        if iw / ih > target:
            nw = int(ih * target); im = im.crop(((iw - nw) // 2, 0, (iw - nw) // 2 + nw, ih))
        else:
            nh = int(iw / target); im = im.crop((0, (ih - nh) // 2, iw, (ih - nh) // 2 + nh))
        im = im.resize((int(w * 2.5), int(h * 2.5)), Image.LANCZOS)
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=80, optimize=True); buf.seek(0)
    return ImageReader(buf)


def _tracked(c, x, y, text, font, size, color, space=1.6, align='left'):
    c.setFont(font, size); c.setFillColor(color)
    width = pdfmetrics.stringWidth(text, font, size) + space * max(0, len(text) - 1)
    if align == 'right':
        x -= width
    elif align == 'center':
        x -= width / 2
    # q/Q: межбуквенный интервал не должен «протекать» в остальной текст
    c.saveState()
    t = c.beginText(x, y); t.setFont(font, size); t.setCharSpace(space); t.textOut(text); c.drawText(t)
    c.restoreState()
    return width


def _para(c, text, x, y_top, width, size=8.5, color=MUTED, font='Sans', leading=None):
    st = ParagraphStyle('p', fontName=font, fontSize=size, leading=leading or size * 1.45, textColor=color)
    p = Paragraph(text, st)
    _, h = p.wrap(width, 1000)
    p.drawOn(c, x, y_top - h)
    return h


def _rounded_image(c, img, x, y, w, h, r=6):
    c.saveState()
    p = c.beginPath(); p.roundRect(x, y, w, h, r)
    c.clipPath(p, stroke=0, fill=0)
    c.drawImage(img, x, y, w, h)
    c.restoreState()


def _logo(c, x, y, scale=1.0, color=CREAM, align='left'):
    big, small = 21 * scale, 6.6 * scale
    w1 = pdfmetrics.stringWidth('ГРОМОВ ЛЕС', 'Serif', big) + 3.2 * scale * 9
    if align == 'right':
        x -= w1
    _tracked(c, x, y, 'ГРОМОВ ЛЕС', 'Serif', big, color, 3.2 * scale)
    _tracked(c, x + w1 / 2, y - 11 * scale, 'РУБИМ НА ВЕКА', 'Serif', small, color, 2.6 * scale, align='center')


def _footer(c):
    h = 76
    c.setFillColor(DARK); c.rect(0, 0, W, h, stroke=0, fill=1)
    c.setFillColor(BRONZE); c.rect(0, h, W, 1.2, stroke=0, fill=1)
    col = (W - 2 * M) / 3
    # 1 — телефон
    _tracked(c, M, h - 22, 'ПОЗВОНИТЬ', 'Sans', 6.5, PALE, 1.4)
    c.setFont('Serif', 16); c.setFillColor(CREAM); c.drawString(M, h - 43, PHONE)
    c.linkURL(PHONE_URL, (M, h - 48, M + col - 10, h - 14), relative=0)
    # 2 — MAX
    x2 = M + col
    _tracked(c, x2, h - 22, 'СВЯЗАТЬСЯ С НАМИ', 'Sans', 6.5, PALE, 1.4)
    c.setFont('Serif', 16); c.setFillColor(CREAM); c.drawString(x2, h - 43, 'Написать в MAX →')
    c.linkURL(MAX_URL, (x2, h - 48, x2 + col - 10, h - 14), relative=0)
    # 3 — канал
    x3 = M + 2 * col
    _tracked(c, x3, h - 22, 'НАШИ ОБЪЕКТЫ', 'Sans', 6.5, PALE, 1.4)
    c.setFont('Serif', 16); c.setFillColor(CREAM); c.drawString(x3, h - 43, 'Канал @gromovles →')
    c.linkURL(CHANNEL_URL, (x3, h - 48, x3 + col, h - 14), relative=0)
    c.setFont('Sans', 6.5); c.setFillColor(HexColor('#9fae98'))
    c.setStrokeColor(HexColor('#33473a')); c.setLineWidth(.6); c.line(M, 22, W - M, 22)
    c.drawString(M, 10, 'Производство: г. Никольск, Пензенская область · Срубы ручной рубки')
    c.drawRightString(W - M, 10, 'Предварительный расчёт, не является публичной офертой')


def _params(r):
    typ = (r.get('project_type') or 'баня').capitalize()
    floors = int(r.get('floors', 1))
    rows = [('Объект', f"{typ}, {floors} {'этаж' if floors == 1 else 'этажа'}"),
            ('Размер', f"{_m(r['L'])} × {_m(r['W'])} м"),
            *([('Высота 1 этажа', f"{_m(r['H'])} м"), ('Высота 2 этажа', f"{_m(r.get('H2') or r['H'])} м")] if floors == 2
              else [('Высота стен', f"{_m(r['H'])} м")]),
            ('Рубленые фронтоны', f"{_m(r['ridge'])} м" if r['ridge'] else 'без фронтонов'),
            ('Бревно', {'20-25': '20–25 см', '25-32': '25–32 см'}.get(r['D'], r['D'])),
            ('Обработка бревна', 'под рубанок' if r.get('finish') == 'plane' else 'с лубом'),
            *([('Вид рубки', CUT_STYLES[r['cut_style']])] if r.get('cut_style') in CUT_STYLES else []),
            ('Перегородки', (f"{r['partition_count']} шт. · {partition_label(r['partition_count'], r['L'], r['W'])}" if r.get('partition_count') else f"{_m(r['partition_length'])} м") if r.get('partitions') else 'нет')]
    if r.get('veranda_length'):
        rows.append(('Веранда', f"{_m(r['veranda_length'])} × {_m(r['veranda_width'])} м, {'у длинной' if r.get('extension_side') == 'long' else 'у короткой'} стены"
                     + (', под тёплую — 4 венца снизу' if r.get('veranda_warm') else '')))
    elif r.get('overhang_length'):
        rows.append(('Выносы', f"{_m(r['overhang_length'])} м (каждое бревно), {'у длинной' if r.get('extension_side') == 'long' else 'у короткой'} стены"))
    else:
        rows.append(('Веранда', 'нет'))
    rows.append(('Первый венец', 'в плоскость' if r.get('flat_crown') else 'обычный'))
    d = r['delivery']
    rows.append(('Доставка', _where(d) if d.get('cost') else 'самовывоз'))
    return rows


def _where(d):
    km = f"{round(d['distance'])} км"
    city = d.get('city') or ''
    return f'{city}, {km}' if city and city != 'Ваш населённый пункт' else km


def _item_label(label, r):
    if label == 'Доставка':
        d = r['delivery']
        return f"Доставка — {_where(d)}" if d.get('cost') else 'Самовывоз из Никольска'
    return label


# ------------------------------------------------------------------ страница 1
def _page1(c, r, number, today):
    from .calculator import cost_items, EXTRAS_NOTE
    c.setFillColor(PAPER); c.rect(0, 0, W, H, stroke=0, fill=1)

    # шапка
    hh = 104
    c.setFillColor(DARK); c.rect(0, H - hh, W, hh, stroke=0, fill=1)
    c.setFillColor(BRONZE); c.rect(0, H - hh - 1.2, W, 1.2, stroke=0, fill=1)
    _logo(c, M, H - 52)
    _tracked(c, W - M, H - 38, 'КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ', 'Sans', 6.8, PALE, 1.6, align='right')
    c.setFont('Serif', 19); c.setFillColor(CREAM)
    c.drawRightString(W - M, H - 60, f'№ GL-{number}' if number else 'Ваш расчёт')
    c.setFont('Sans', 7.8); c.setFillColor(HexColor('#c9d3c2'))
    c.drawRightString(W - M, H - 76, f"от {today} · действует до {r.get('valid_until', '')}")

    # заголовок
    y = H - hh - 38
    _tracked(c, M, y, 'СРУБ РУЧНОЙ РУБКИ · ПРЕДВАРИТЕЛЬНЫЙ РАСЧЁТ', 'Sans', 6.8, BRONZE, 1.6)
    name = (r.get('contacts') or {}).get('name', '').strip()
    typ = r.get('project_type') or 'баня'
    title = f"{name + ', ' if name else ''}ваш{'а' if typ == 'баня' else ''} {typ} {_m(r['L'])} × {_m(r['W'])} м"
    size = 27
    while pdfmetrics.stringWidth(title, 'Serif', size) > W - 2 * M and size > 18:
        size -= 1
    c.setFont('Serif', size); c.setFillColor(TEXT); c.drawString(M, y - 32, title)
    floors = int(r.get('floors', 1))
    sub = f"{floors} {'этаж' if floors == 1 else 'этажа'} · высота стен {_m(r['H']) if floors == 1 or (r.get('H2') or r['H']) == r['H'] else _m(r['H']) + ' и ' + _m(r['H2'])} м · бревно {'25–32' if r['D'] == '25-32' else '20–25'} см · " + ({'чаша': 'рубка в чашу', 'дикий': 'дикая рубка', 'лапа': 'рубка в лапу'}.get(r.get('cut_style'), 'ручная рубка') + ', сосна')
    c.setFont('Sans', 8.8); c.setFillColor(MUTED); c.drawString(M, y - 50, sub)

    # две колонки
    top = y - 78
    lw, rx = 318, M + 318 + 22
    rw = W - M - rx

    # левая: позиции
    _tracked(c, M, top, 'СТОИМОСТЬ ПО ПОЗИЦИЯМ', 'Sans', 6.8, MUTED, 1.6)
    yy = top - 12
    c.setStrokeColor(LINE); c.setLineWidth(.8)
    custom = r.get('items') is not None   # КП из CRM: позиции и суммы задал сотрудник
    rows = r['items'] if custom else cost_items(r)
    step = 24 if len(rows) <= 8 else max(16, 24 - (len(rows) - 8) * 2)
    for label, amount in rows:
        yy -= step
        lab = label if custom else _item_label(label, r)
        fs = 9.6
        while pdfmetrics.stringWidth(lab, 'Sans', fs) > lw - 90 and fs > 6.5:
            fs -= .2
        c.setFont('Sans', fs); c.setFillColor(TEXT); c.drawString(M, yy + 8, lab)
        c.setFont('SansBold', 9.6); c.drawRightString(M + lw, yy + 8, ('− ' + _rub(-amount)) if amount < 0 else _rub(amount))
        c.line(M, yy, M + lw, yy)
    # итог
    yy -= 14
    bh = 72
    c.setFillColor(INK); c.roundRect(M, yy - bh, lw, bh, 6, stroke=0, fill=1)
    _tracked(c, M + 16, yy - 21, 'ИТОГО, ПРЕДВАРИТЕЛЬНО', 'Sans', 6.8, PALE, 1.6)
    total = _rub(r['total']); ts = 32
    while pdfmetrics.stringWidth(total, 'SerifBold', ts) > lw - 32 - 120 and ts > 22:
        ts -= 1
    c.setFont('SerifBold', ts); c.setFillColor(CREAM); c.drawString(M + 16, yy - 56, total)
    c.setFont('Sans', 7.2); c.setFillColor(HexColor('#c9d3c2'))
    c.drawRightString(M + lw - 16, yy - 44, 'Стоимость подтвердим')
    c.drawRightString(M + lw - 16, yy - 55, 'после уточнения деталей')
    left_bottom = yy - bh

    # правая: фото + параметры (чем больше строк, тем ниже фото — чтобы всё поместилось на странице)
    params = _params(r)
    ph = max(72, 118 - max(0, len(params) - 9) * 18)
    row = 15.5 if len(params) <= 11 else 14.5
    try:
        _rounded_image(c, _photo('48_3.jpg', rw, ph), rx, top - ph + 6, rw, ph)
    except Exception:
        c.setFillColor(SOFT); c.roundRect(rx, top - ph + 6, rw, ph, 6, stroke=0, fill=1)
    c.setFont('SerifItalic', 9); c.setFillColor(MUTED)
    c.drawString(rx, top - ph - 6, 'Наш сруб ручной рубки, Пенза')
    py = top - ph - 30
    _tracked(c, rx, py, 'ПАРАМЕТРЫ', 'Sans', 6.8, MUTED, 1.6)
    py -= 8
    for k, v in params:
        py -= row
        c.setFont('Sans', 8.4); c.setFillColor(MUTED); c.drawString(rx, py + 4, k)
        vs = 8.4
        while pdfmetrics.stringWidth(v, 'SansBold', vs) > rw - pdfmetrics.stringWidth(k, 'Sans', 8.4) - 10 and vs > 6:
            vs -= .2
        c.setFont('SansBold', vs); c.setFillColor(TEXT); c.drawRightString(rx + rw, py + 4, v)
        c.setStrokeColor(LINE); c.setLineWidth(.5); c.line(rx, py, rx + rw, py)
    right_bottom = py

    # карточки условий
    cy = min(left_bottom, right_bottom) - 22
    gap = 10
    cw = (W - 2 * M - 2 * gap) / 3
    ch = 78
    d = r['delivery']
    cards = [('СРОК ИЗГОТОВЛЕНИЯ', '7–10 дней', 'Точный срок согласуем с вами'),
             ('ПРЕДЛОЖЕНИЕ ДЕЙСТВУЕТ', f"до {r.get('valid_until', '')}", 'Цену фиксируем после уточнения деталей'),
             ('ДОСТАВКА', _where(d) if d.get('cost') else 'Самовывоз',
              'Расчёт доставки предварительный' if d.get('cost') else 'г. Никольск, Пензенская область')]
    for i, (t, v, s) in enumerate(cards):
        x = M + i * (cw + gap)
        c.setFillColor(SOFT); c.setStrokeColor(LINE); c.setLineWidth(.8)
        c.roundRect(x, cy - ch, cw, ch, 6, stroke=1, fill=1)
        c.setFillColor(BRONZE); c.rect(x, cy - ch + 10, 2, ch - 20, stroke=0, fill=1)
        _tracked(c, x + 14, cy - 18, t, 'Sans', 6.3, BRONZE, 1.3)
        fs = 17
        while pdfmetrics.stringWidth(v, 'Serif', fs) > cw - 24 and fs > 11:
            fs -= 1
        c.setFont('Serif', fs); c.setFillColor(TEXT); c.drawString(x + 14, cy - 39, v)
        _para(c, s, x + 14, cy - 47, cw - 26, size=7.4)

    # дополнительно
    ey = cy - ch - 14
    c.setStrokeColor(LINE); c.setLineWidth(.8); c.line(M, ey, W - M, ey)
    note = (r.get('note') or '').strip()
    _tracked(c, M, ey - 16, 'КОММЕНТАРИЙ И ДОПОЛНИТЕЛЬНО' if note else 'ДОПОЛНИТЕЛЬНО ПО ЗАПРОСУ', 'Sans', 6.8, MOSS, 1.6)
    from xml.sax.saxutils import escape as _esc
    text = (_esc(note).replace('\n', '<br/>') + '<br/>' if note else '') + EXTRAS_NOTE
    eh = _para(c, text, M, ey - 22, W - 2 * M, size=8.2, color=TEXT)

    # почему мы — только если хватает места над подвалом
    fy = 76 + 22
    if ey - 22 - eh - 16 >= fy + 52:
        _facts(c, fy)

    _footer(c)


def _facts(c, fy):
    c.setStrokeColor(LINE); c.setLineWidth(.8); c.line(M, fy + 52, W - M, fy + 52)
    facts = [('20+ лет', 'опыт мастера, рубим вручную'), ('Свой лес', 'валим и заготавливаем сами'),
             ('7–10 дней', 'изготовление сруба'), ('По России', 'доставим сруб на ваш участок')]
    fw = (W - 2 * M) / 4
    for i, (b, t) in enumerate(facts):
        x = M + i * fw
        c.setFont('Serif', 22); c.setFillColor(INK); c.drawString(x, fy + 20, b)
        c.setFont('Sans', 7.4); c.setFillColor(MUTED); c.drawString(x, fy + 6, t)


# ------------------------------------------------------------------ схема
def _arrow_dim(c, x1, y1, x2, y2, label, side='top'):
    c.setStrokeColor(MUTED); c.setLineWidth(.6)
    c.line(x1, y1, x2, y2)
    t = 3
    if y1 == y2:  # горизонтальная
        c.line(x1, y1 - t, x1, y1 + t); c.line(x2, y2 - t, x2, y2 + t)
        c.setFont('Sans', 8); c.setFillColor(TEXT)
        c.drawCentredString((x1 + x2) / 2, y1 + (5 if side == 'top' else -11), label)
    else:  # вертикальная
        c.line(x1 - t, y1, x1 + t, y1); c.line(x2 - t, y2, x2 + t, y2)
        c.saveState(); c.translate(x1 + (-6 if side == 'left' else 12), (y1 + y2) / 2); c.rotate(90)
        c.setFont('Sans', 8); c.setFillColor(TEXT); c.drawCentredString(0, 0, label); c.restoreState()


def _scheme(c, r, x, y, w, h):
    c.setFillColor(SOFT); c.setStrokeColor(LINE); c.setLineWidth(.8)
    c.roundRect(x, y, w, h, 8, stroke=1, fill=1)
    L, Wd = float(r['L']), float(r['W'])
    A, B = max(L, Wd), min(L, Wd)          # длинная сторона — по горизонтали, как в 3D
    vl, vw = float(r.get('veranda_length') or 0), float(r.get('veranda_width') or 0)
    ol = float(r.get('overhang_length') or 0)
    lng = r.get('extension_side') == 'long'
    ext = vl if (vl and vw) else ol        # на сколько веранда / выносы выходят от стены
    total_w = A + (0 if lng else ext)
    total_h = B + (ext if lng else 0)
    pad_x, pad_y = 70, 44
    s = min((w - 2 * pad_x) / total_w, (h - 2 * pad_y) / total_h)
    bw, bh = A * s, B * s
    ox = x + (w - total_w * s) / 2
    oy = y + (h - total_h * s) / 2 + (ext * s if lng else 0)  # низ основного сруба
    # основной сруб: двойной контур, как стены из бревна
    c.setFillColor(HexColor('#efe4cf')); c.setStrokeColor(INK); c.setLineWidth(5)
    c.rect(ox, oy, bw, bh, stroke=1, fill=1)
    c.setStrokeColor(HexColor('#efe4cf')); c.setLineWidth(1.2); c.rect(ox, oy, bw, bh, stroke=1, fill=0)
    # подписи
    c.setFont('Serif', 15); c.setFillColor(INK)
    c.drawCentredString(ox + bw / 2, oy + bh / 2 + 3, 'Основной сруб')
    floors = int(r.get('floors', 1))
    c.setFont('Sans', 7.8); c.setFillColor(MUTED)
    c.drawCentredString(ox + bw / 2, oy + bh / 2 - 11, f"{_m(L)} × {_m(Wd)} м · {floors} {'этаж' if floors == 1 else 'этажа'}")
    _arrow_dim(c, ox, oy + bh + 14, ox + bw, oy + bh + 14, f'{_m(A)} м')
    _arrow_dim(c, ox - 16, oy, ox - 16, oy + bh, f'{_m(B)} м', side='left')
    if vl and vw:      # веранда: у короткой стены — справа, у длинной — снизу
        vw = min(vw, A if lng else B)
        if lng:
            vww, vhh = vw * s, vl * s; vx, vy = ox + (bw - vww) / 2, oy - vhh
            posts = ((vx, vy), (vx + vww, vy))
        else:
            vww, vhh = vl * s, vw * s; vx, vy = ox + bw, oy + (bh - vhh) / 2
            posts = ((vx + vww, vy), (vx + vww, vy + vhh))
        c.setFillColor(HexColor('#f4ead6')); c.setStrokeColor(MOSS); c.setLineWidth(1.4); c.setDash(4, 3)
        c.rect(vx, vy, vww, vhh, stroke=1, fill=1); c.setDash()
        c.setFillColor(MOSS)
        for px, py in posts:  # столбы
            c.rect(px - 3, py - 3, 6, 6, stroke=0, fill=1)
        c.setFont('Serif', 12.5); c.setFillColor(MOSS)
        c.drawCentredString(vx + vww / 2, vy + vhh / 2 - 4, 'Веранда')
        if lng:
            _arrow_dim(c, vx, vy - 14, vx + vww, vy - 14, f'{_m(vw)} м', side='bottom')
            _arrow_dim(c, ox + bw + 16, vy, ox + bw + 16, oy, f'{_m(vl)} м', side='right')
        else:
            _arrow_dim(c, vx, vy - 14, vx + vww, vy - 14, f'{_m(vl)} м', side='bottom')
            _arrow_dim(c, vx + vww + 16, vy, vx + vww + 16, vy + vhh, f'{_m(vw)} м', side='right')
    elif ol:           # выносы: два бревна-выпуска от стены
        c.setStrokeColor(MOSS); c.setLineWidth(4); c.setLineCap(1)
        if lng:
            for px in (ox, ox + bw):
                c.line(px, oy, px, oy - ol * s)
            c.setLineCap(0)
            _arrow_dim(c, ox + bw + 16, oy - ol * s, ox + bw + 16, oy, f'{_m(ol)} м', side='right')
            c.setFont('Serif', 12.5); c.setFillColor(MOSS); c.drawCentredString(ox + bw / 2, oy - ol * s / 2 - 4, 'Выносы')
        else:
            for py in (oy, oy + bh):
                c.line(ox + bw, py, ox + bw + ol * s, py)
            c.setLineCap(0)
            _arrow_dim(c, ox + bw, oy - 14, ox + bw + ol * s, oy - 14, f'{_m(ol)} м', side='bottom')
            c.setFont('Serif', 12.5); c.setFillColor(MOSS); c.drawCentredString(ox + bw + ol * s / 2, oy + bh / 2 - 4, 'Выносы')


def _page3d(c, r, number):
    """Страница с 3D-моделью сруба: картинка, ссылка и QR-код на живую модель."""
    from . import render3d
    png = render3d.result_png(r)
    url = render3d.model_url(r)
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        buf = io.BytesIO(); im.convert('RGB').save(buf, 'JPEG', quality=88, optimize=True); buf.seek(0)
    c.setFillColor(PAPER); c.rect(0, 0, W, H, stroke=0, fill=1)
    hh = 54
    c.setFillColor(DARK); c.rect(0, H - hh, W, hh, stroke=0, fill=1)
    c.setFillColor(BRONZE); c.rect(0, H - hh - 1.2, W, 1.2, stroke=0, fill=1)
    _logo(c, M, H - 28, scale=.78)
    c.setFont('Sans', 7.8); c.setFillColor(HexColor('#c9d3c2'))
    c.drawRightString(W - M, H - 32, (f'КП № GL-{number} · ' if number else '') + 'страница 2')

    y = H - hh - 34
    _tracked(c, M, y, '3D-МОДЕЛЬ', 'Sans', 6.8, BRONZE, 1.6)
    c.setFont('Serif', 21); c.setFillColor(TEXT); c.drawString(M, y - 26, 'Так будет выглядеть ваш сруб')
    iw = W - 2 * M; ih = iw / 1.5
    iy = y - 40 - ih
    c.setStrokeColor(LINE); c.setLineWidth(.8); c.roundRect(M - .5, iy - .5, iw + 1, ih + 1, 7, stroke=1, fill=0)
    _rounded_image(c, ImageReader(buf), M, iy, iw, ih, r=7)
    c.linkURL(url, (M, iy, M + iw, iy + ih), relative=0)
    _para(c, 'Модель построена по вашим размерам. Брёвна — как при ручной рубке: каждое своего диаметра, со сбегом и живой формой.', M, iy - 12, iw, size=7.8)

    # кнопка и QR-код на живую модель
    by = iy - 46
    bw = 250
    c.setFillColor(SOFT); c.setStrokeColor(LINE); c.roundRect(M, by - 150, W - 2 * M, 150, 8, stroke=1, fill=1)
    by -= 18
    c.setFont('Serif', 16); c.setFillColor(TEXT); c.drawString(M + 18, by - 6, 'Посмотрите свой сруб со всех сторон')
    by -= 22
    c.setFillColor(INK); c.roundRect(M + 18, by - 34, bw, 34, 6, stroke=0, fill=1)
    c.setFont('Sans', 10.5); c.setFillColor(HexColor('#ffffff'))
    c.drawCentredString(M + 18 + bw / 2, by - 21, 'Открыть модель и повращать  →')
    c.linkURL(url, (M + 18, by - 34, M + 18 + bw, by), relative=0)
    _para(c, 'Модель открывается в браузере на телефоне или компьютере: её можно вращать, смотреть фасад, бок и планировку. '
             'Ссылку можно переслать родным — увидят только ваш сруб.', M + 18, by - 44, 300, size=7.6)
    try:
        from reportlab.graphics.barcode import qr
        from reportlab.graphics.shapes import Drawing
        from reportlab.graphics import renderPDF
        qs = 104
        w = qr.QrCodeWidget(url, barLevel='M'); b0 = w.getBounds()
        d = Drawing(qs, qs, transform=[qs / (b0[2] - b0[0]), 0, 0, qs / (b0[3] - b0[1]), 0, 0]); d.add(w)
        qx = W - M - 18 - qs; qy = iy - 46 - 150 + 22
        c.setFillColor(HexColor('#ffffff')); c.roundRect(qx - 5, qy - 5, qs + 10, qs + 10, 6, stroke=0, fill=1)
        renderPDF.draw(d, c, qx, qy)
        c.linkURL(url, (qx, qy, qx + qs, qy + qs), relative=0)
        c.setFont('Sans', 7.2); c.setFillColor(MUTED)
        c.drawCentredString(qx + qs / 2, qy - 15, 'Наведите камеру телефона')
    except Exception:
        pass
    _footer(c)


def _page2(c, r, number, page=2):
    c.setFillColor(PAPER); c.rect(0, 0, W, H, stroke=0, fill=1)
    hh = 54
    c.setFillColor(DARK); c.rect(0, H - hh, W, hh, stroke=0, fill=1)
    c.setFillColor(BRONZE); c.rect(0, H - hh - 1.2, W, 1.2, stroke=0, fill=1)
    _logo(c, M, H - 28, scale=.78)
    c.setFont('Sans', 7.8); c.setFillColor(HexColor('#c9d3c2'))
    c.drawRightString(W - M, H - 32, (f'КП № GL-{number} · ' if number else '') + f'страница {page}')

    # схема
    y = H - hh - 34
    _tracked(c, M, y, 'СХЕМА ГАБАРИТОВ', 'Sans', 6.8, BRONZE, 1.6)
    c.setFont('Serif', 21); c.setFillColor(TEXT); c.drawString(M, y - 26, 'Ваш сруб в плане')
    sh = 236
    _scheme(c, r, M, y - 40 - sh, W - 2 * M, sh)
    notes = []
    if r.get('partitions'):
        notes.append(f"Перегородки из бревна: {_m(r['partition_length'])} м {('на каждом этаже' if r.get('partitions2', True) else 'только на первом этаже') if int(r.get('floors', 1)) == 2 else 'суммарно'} — расположение согласуем.")
    if r.get('overhang_length'):
        notes.append(f"Выносы (брёвна-выпуски под навес): {_m(r['overhang_length'])} м — длина каждого бревна от стены, {'вдоль длинной' if r.get('extension_side') == 'long' else 'вдоль короткой'} стены.")
    if r.get('ridge'):
        notes.append(f"Рубленые фронтоны: высота {_m(r['ridge'])} м.")
    notes.append('Условная схема по вашим размерам, не рабочий чертёж. Планировку помещений согласуем с вами.')
    ny = y - 52 - sh
    for n in notes:
        ny -= _para(c, '— ' + n, M, ny, W - 2 * M, size=7.8) + 2

    # как мы работаем
    py = ny - 22
    c.setStrokeColor(LINE); c.setLineWidth(.8); c.line(M, py + 8, W - M, py + 8)
    _tracked(c, M, py - 8, 'КАК МЫ РАБОТАЕМ', 'Sans', 6.8, BRONZE, 1.6)
    steps = [('Расчёт и КП', 'Вы задаёте размеры в калькуляторе и сразу получаете предложение по позициям.'),
             ('Договор', 'Уточняем с вами детали, стоимость и сроки. Подписываем договор.'),
             ('Изготовление', 'Рубим сруб вручную на производстве в Никольске. Обычно 7–10 дней.'),
             ('Доставка и сборка', 'Привозим и собираем на участке. Собираете сами — пришлём видео-инструкцию.')]
    gap = 16
    sw = (W - 2 * M - 3 * gap) / 4
    for i, (t, d) in enumerate(steps):
        x = M + i * (sw + gap)
        c.setFont('Serif', 24); c.setFillColor(BRONZE); c.drawString(x, py - 38, f'0{i + 1}')
        c.setFont('Serif', 13.5); c.setFillColor(TEXT); c.drawString(x, py - 56, t)
        _para(c, d, x, py - 62, sw, size=7.6)

    # наши объекты
    oy = py - 126
    c.setStrokeColor(LINE); c.line(M, oy + 8, W - M, oy + 8)
    _tracked(c, M, oy - 8, 'НАШИ ОБЪЕКТЫ', 'Sans', 6.8, BRONZE, 1.6)
    photos = [('kp/kp1.jpg', 'Готовая баня', 'Под крышей, с верандой'),
              ('kp/kp2.jpg', 'Наша бригада', 'Сруб дома ручной рубки'),
              ('kp/kp3.jpg', 'Сруб с выпусками', 'Под веранду, на площадке'),
              ('kp/kp4.jpg', 'Сруб с верандой', 'Выносы под веранду')]
    gap = 12
    pw = (W - 2 * M - 3 * gap) / 4
    ph = min(150, oy - 20 - 76 - 62)
    for i, (f, t, s) in enumerate(photos):
        x = M + i * (pw + gap)
        try:
            _rounded_image(c, _photo(f, pw, ph), x, oy - 20 - ph, pw, ph)
        except Exception:
            c.setFillColor(SOFT); c.roundRect(x, oy - 20 - ph, pw, ph, 6, stroke=0, fill=1)
        c.setFont('Serif', 12); c.setFillColor(TEXT); c.drawString(x, oy - 34 - ph, t)
        c.setFont('Sans', 7.2); c.setFillColor(MUTED); c.drawString(x, oy - 45 - ph, s)
    c.linkURL(CHANNEL_URL, (M, oy - 50 - ph, W - M, oy - 20), relative=0)

    _footer(c)


def build(r):
    _fonts()
    number = re.sub(r'[^A-Z0-9]', '', str(r.get('number') or '').upper())[:12]
    today = datetime.now().strftime('%d.%m.%Y')
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    name = (r.get('contacts') or {}).get('name', '')
    c.setTitle(f"Громов Лес — КП{(' № GL-' + number) if number else ''}{(' для ' + name) if name else ''}")
    c.setAuthor('Громов Лес')
    c.setSubject('Коммерческое предложение на сруб ручной рубки')
    _page1(c, r, number, today); c.showPage()
    page = 2
    try:
        _page3d(c, r, number); c.showPage(); page = 3
    except Exception:
        import logging
        logging.getLogger(__name__).exception('3D page skipped')
    _page2(c, r, number, page); c.showPage()
    c.save()
    return buf.getvalue()
