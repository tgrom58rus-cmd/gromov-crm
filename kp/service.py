"""КП из CRM: те же формулы и тот же фирменный PDF, что у калькулятора на сайте (копия из проекта bana-1).

Сотрудник задаёт параметры → получает позиции → может поправить суммы, убрать позиции, добавить свои строки
(скидка, кровля, доп. работы) и комментарий → PDF для клиента.
"""
from datetime import datetime, timedelta

from .calculator import (CUT_STYLES, DIAMETER_LABELS, calc_banya, cost_items, parse_number, partition_label,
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
