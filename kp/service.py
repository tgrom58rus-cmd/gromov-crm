"""КП из CRM: те же формулы и тот же фирменный PDF, что у калькулятора на сайте (копия из проекта bana-1).

Сотрудник задаёт параметры → получает позиции → может поправить суммы, убрать позиции, добавить свои строки
(скидка, кровля, доп. работы) и комментарий → PDF для клиента.
"""
from datetime import datetime, timedelta

from .calculator import (CUT_STYLES, DIAMETER_LABELS, calc_banya, cost_items, parse_number,
                         partition_length_for)
from .delivery import CITIES
from . import pdf_quote

VALID_DAYS = 3


LABELS = {'length': 'Длина', 'width': 'Ширина', 'height': 'Высота 1 этажа', 'height2': 'Высота 2 этажа', 'ridge': 'Фронтоны',
          'partition_length': 'Длина перегородок', 'veranda_length': 'Длина веранды', 'veranda_width': 'Ширина веранды',
          'overhang_length': 'Длина выносов', 'distance': 'Расстояние'}


def _f(params, key, default=0.0, field=None):
    v = params.get(key, default)
    if v in (None, ''):
        if default is None:
            raise ValueError(f'{LABELS.get(key, key)}: укажите значение')
        return default
    if key == 'ridge' and str(v).strip() in ('0', '0,0', '0.0'):
        return 0.0
    try:
        return parse_number(v, field or key)
    except ValueError as exc:
        raise ValueError(f'{LABELS.get(key, key)}: {exc}') from None


def calculate(p):
    """p — значения формы (строки). Возвращает результат calc_banya + служебные поля для PDF."""
    kind = p.get('project_type') if p.get('project_type') in ('баня', 'дом') else 'баня'
    floors = 2 if str(p.get('floors')) == '2' else 1
    L, W = _f(p, 'length', None, 'length'), _f(p, 'width', None, 'width')
    H = _f(p, 'height', 2.5, 'height')
    H2 = _f(p, 'height2', H, 'height2') if floors == 2 else None
    ridge = _f(p, 'ridge', 0, 'ridge')
    D = p.get('diameter') if p.get('diameter') in DIAMETER_LABELS else '20-25'
    part = p.get('partitions', 'no')
    pc, plen = None, 0.0
    if part in ('1', '2'):
        pc = int(part); plen = partition_length_for(pc, L, W)
    elif part == 'custom':
        plen = _f(p, 'partition_length', None, 'partition_length')
    partitions = plen > 0
    ext = p.get('extension_mode') if p.get('extension_mode') in ('veranda', 'overhang') else 'none'
    vl = _f(p, 'veranda_length', None, 'veranda_length') if ext == 'veranda' else 0
    vw = _f(p, 'veranda_width', None, 'veranda_width') if ext == 'veranda' else 0
    ol = _f(p, 'overhang_length', None, 'overhang_length') if ext == 'overhang' else 0
    mode = p.get('delivery_mode') if p.get('delivery_mode') in ('pickup', 'city', 'manual') else 'pickup'
    city = p.get('city') if mode == 'city' and p.get('city') in CITIES else None
    if mode == 'city' and not city:
        mode = 'pickup'
    distance = p.get('distance') if mode == 'manual' else None
    r = calc_banya(L, W, H, ridge, D, vl, vw, partitions=partitions, partition_length=plen, extension_mode=ext,
                   overhang_length=ol, flat_crown=p.get('flat_crown') in ('1', 'on', True, 'true'), delivery_mode=mode,
                   city=city, distance=distance, floors=floors, height2=H2,
                   partitions2=(p.get('partitions2', 'same') != 'none') if floors == 2 else True)
    r['project_type'] = kind
    if pc:
        r['partition_count'] = pc
    if p.get('cut_style') in CUT_STYLES:
        r['cut_style'] = p['cut_style']
    return r


def items_for(r):
    """Позиции с понятными подписями (как в КП)."""
    return [(pdf_quote._item_label(label, r), int(round(amount))) for label, amount in cost_items(r)]


def summary(r):
    rows = pdf_quote._params(r)
    return '\n'.join(f'{k}: {v}' for k, v in rows)


def object_line(r):
    typ = (r.get('project_type') or 'баня').capitalize()
    s = f"{typ} {pdf_quote._m(r['L'])}×{pdf_quote._m(r['W'])}"
    if int(r.get('floors', 1)) == 2:
        s += ', 2 этажа'
    s += ', d ' + DIAMETER_LABELS.get(r['D'], r['D'])
    if r.get('veranda_length'):
        s += f", веранда {pdf_quote._m(r['veranda_length'])}×{pdf_quote._m(r['veranda_width'])}"
    return s


def build_pdf(params, items, number='', client_name='', note='', valid_until=''):
    """items — [(подпись, сумма)] после правок сотрудника. Итог = сумма позиций."""
    r = calculate(params)
    r['items'] = [(str(l)[:90], int(a)) for l, a in items]
    r['total'] = sum(a for _, a in r['items'])
    r['number'] = number
    r['contacts'] = {'name': client_name}
    r['note'] = note
    r['valid_until'] = valid_until or (datetime.now() + timedelta(days=VALID_DAYS)).strftime('%d.%m.%Y')
    return pdf_quote.build(r), r['total']


# ---------------------------------------------------------------- короткий продающий текст КП для мессенджера
def _mm(x):
    return pdf_quote._m(x)


def client_text(r, items, client_name='', valid_until='', model_url='', note=''):
    """Компактный текст КП для MAX / WhatsApp / Telegram. Без формул и расчётов — только итог и выгоды."""
    typ = (r.get('project_type') or 'баня').capitalize()
    two = int(r.get('floors', 1)) == 2
    hi = f"стены {_mm(r['H'])} / {_mm(r.get('H2') or r['H'])} м" if two else f"стены {_mm(r['H'])} м"
    head = f"🏠 {typ} {_mm(r['L'])}×{_mm(r['W'])} м" + (' · 2 этажа' if two else '') + f' · {hi}'
    wood = '🪵 бревно ' + DIAMETER_LABELS.get(r['D'], r['D'])
    if r.get('cut_style') in CUT_STYLES:
        wood += ' · рубка ' + CUT_STYLES[r['cut_style']]
    extra = []
    if r.get('ridge'):
        extra.append('рубленые фронтоны')
    if r.get('partitions'):
        n = r.get('partition_count')
        extra.append(f'{n} перегородк' + ('а' if n == 1 else 'и') if n else 'перегородки')
    if r.get('veranda_length'):
        extra.append(f"веранда {_mm(r['veranda_length'])}×{_mm(r['veranda_width'])} м")
    elif r.get('overhang_length'):
        extra.append('выносы')
    if r.get('flat_crown'):
        extra.append('первый венец в плоскость')

    def amt(a):
        return ('−' if a < 0 else '') + f'{abs(int(a)):,}'.replace(',', ' ') + ' ₽'
    def lab(l):
        l = str(l).strip()
        return l.replace(' — ', ' (', 1) + ')' if ' — ' in l else l
    rows = [(lab(l), int(a)) for l, a, *_ in items if int(a)]
    total = sum(a for _, a in rows)
    labels = ' '.join(l.lower() for l, _ in rows)
    lines = [f"{client_name.strip()}, здравствуйте! Это Громов Лес 🌲" if client_name.strip() else 'Здравствуйте! Это Громов Лес 🌲',
             'Посчитали ваш сруб ручной рубки:', '', head, wood]
    if extra:
        lines.append('➕ ' + ' · '.join(extra))
    lines += ['', '💰 Стоимость:'] + [f'• {l} — {amt(a)}' for l, a in rows] + [f'Итого: {amt(total)}']
    if note.strip():
        lines += ['', '📝 ' + note.strip()]
    why = ['рубим сами, вручную, больше 20 лет', 'цену фиксируем в договоре',
           'аванс всего 30 %, остаток — при получении сруба' + (', ' + ' и '.join(w for w, k in (('сборка', 'сборк'), ('крыша', 'кровел')) if k in labels) +
            ' — после выполнения' if ('сборк' in labels or 'кровел' in labels) else ''),
           'до отправки покажем ваш сруб на фото и видео']
    lines += ['', '✅ Почему с нами спокойно:'] + [f'• {w}' for w in why]
    lines.append('')
    if model_url:
        lines.append(f'👀 Ваш сруб в 3D: {model_url}')
    if valid_until:
        lines.append(f'⏳ Цена действует до {valid_until}')
    lines += ['Ответьте «Да» — забронируем срок изготовления и ответим на все вопросы.',
              f'📞 {pdf_quote.PHONE}', f'Наши срубы: {pdf_quote.CHANNEL_URL}']
    return '\n'.join(lines)
