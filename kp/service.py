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
          'overhang_length': 'Длина выносов (каждого бревна)', 'distance': 'Расстояние'}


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
    vw = 0                                  # ширина веранды = длина выбранной стены (считает калькулятор)
    ol = _f(p, 'overhang_length', None, 'overhang_length') if ext == 'overhang' else 0
    mode = p.get('delivery_mode') if p.get('delivery_mode') in ('pickup', 'city', 'manual') else 'pickup'
    city = p.get('city') if mode == 'city' and p.get('city') in CITIES else None
    if mode == 'city' and not city:
        mode = 'pickup'
    distance = p.get('distance') if mode == 'manual' else None
    r = calc_banya(L, W, H, ridge, D, vl, vw, partitions=partitions, partition_length=plen, extension_mode=ext,
                   overhang_length=ol, flat_crown=p.get('flat_crown') in ('1', 'on', True, 'true'), delivery_mode=mode,
                   city=city, distance=distance, floors=floors, height2=H2,
                   partitions2=(p.get('partitions2', 'same') != 'none') if floors == 2 else True,
                   extension_side='long' if (ext != 'none' and p.get('extension_side') == 'long') else 'short',
                   tariff_add=PLANE_ADD if p.get('finish') == 'plane' else 0)
    r['project_type'] = kind
    r['finish'] = 'plane' if p.get('finish') == 'plane' else 'bast'
    if ext == 'veranda' and str(p.get('ver_warm') or '') in ('1', 'on', 'true'):
        warm(r)
    if pc:
        r['partition_count'] = pc
    if p.get('cut_style') in CUT_STYLES:
        r['cut_style'] = p['cut_style']
    return r


PLANE_ADD = 500   # бревно под рубанок: + к тарифам за метр (решение владельца 02.12)
FINISH_NAME = {'bast': 'с лубом', 'plane': 'под рубанок'}
WARM_ROWS = 4    # веранда «под тёплую»: 4 венца снизу по открытым сторонам


def warm(r):
    """Веранда под тёплую (только CRM): + 4 венца × (2 боковые стороны + лицевая) × цена метра бревна веранды.
    Сумма входит в строку «Веранда» (решение владельца 02.12); сборка 30 % и итог пересчитываются."""
    from .calculator import ASSEMBLY_PERCENT, rub
    per_m = r['log_meter_price']    # уже с +500, если под рубанок
    metres = WARM_ROWS * (2 * r['veranda_length'] + r['veranda_width'])
    add = rub(metres * per_m)
    r['veranda_warm'], r['veranda_warm_m'], r['veranda_warm_cost'] = True, metres, add
    r['veranda_cost'] += add
    r['assembly_base'] += add
    r['assembly_cost'] = rub(r['assembly_base'] * ASSEMBLY_PERCENT)
    r['total'] = r['assembly_base'] + r['assembly_cost'] + r['delivery']['cost']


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
    s += ', d ' + DIAMETER_LABELS.get(r['D'], r['D']) + (', под рубанок' if r.get('finish') == 'plane' else '')
    if r.get('veranda_length'):
        s += f", веранда {pdf_quote._m(r['veranda_length'])}×{pdf_quote._m(r['veranda_width'])}" + (' под тёплую' if r.get('veranda_warm') else '')
    elif r.get('overhang_length'):
        s += f", выносы {pdf_quote._m(r['overhang_length'])} м"
    if r.get('extension_side') == 'long' and (r.get('veranda_length') or r.get('overhang_length')):
        s += ' по длинной стене'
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
    """Короткий продающий текст КП для MAX / WhatsApp / Telegram. Без формул — только итог и выгоды."""
    typ = (r.get('project_type') or 'баня').lower()
    two = int(r.get('floors', 1)) == 2
    spec = [f"{typ} {_mm(r['L'])}×{_mm(r['W'])} м" + (', 2 этажа' if two else ''),
            'бревно ' + DIAMETER_LABELS.get(r['D'], r['D']) + (', под рубанок' if r.get('finish') == 'plane' else ', с лубом')]
    if r.get('cut_style') in CUT_STYLES:
        spec.append('рубка ' + CUT_STYLES[r['cut_style']])
    if r.get('ridge'):
        spec.append('рубленые фронтоны')
    if r.get('veranda_length'):
        spec.append(f"веранда {_mm(r['veranda_length'])}×{_mm(r['veranda_width'])} м" + (' у длинной стены' if r.get('extension_side') == 'long' else '')
                    + (', под тёплую — 4 венца снизу' if r.get('veranda_warm') else ''))
    elif r.get('overhang_length'):
        spec.append(f"выносы {_mm(r['overhang_length'])} м" + (' у длинной стены' if r.get('extension_side') == 'long' else ''))

    def amt(a):
        return ('−' if a < 0 else '') + f'{abs(int(a)):,}'.replace(',', ' ') + ' ₽'
    groups = [('Сборка', 'Сборка', 0), ('Доставка', 'Доставка', 0), ('Кровельные работы', 'Кровельные работы', 0),
              ('Пиломатериалы', 'Пиломатериалы', 0)]
    sums, srub, other = {g[1]: 0 for g in groups}, 0, []
    for l, a, *_ in items:
        l, a = str(l).strip(), int(a)
        if not a:
            continue
        key = next((name for pre, name, _ in groups if l.lower().startswith(pre.lower())), None)
        if key:
            sums[key] += a
        elif l.lower().startswith(('скидка', 'дополнительно')) or a < 0:
            other.append((l, a))
        else:
            srub += a
    rows = [('Сруб', srub)] + [(n, sums[n]) for _, n, _ in groups if sums[n]] + other
    total = sum(a for _, a in rows)
    hello = f"{client_name.strip()}, здравствуйте!" if client_name.strip() else 'Здравствуйте!'
    lines = [f'{hello} Это Громов Лес 🌲', 'Ваш расчёт: ' + ', '.join(spec) + '.', '']
    lines += [f'• {l} — {amt(a)}' for l, a in rows if a] + [f'Итого: {amt(total)}', '']
    if note.strip():
        lines += ['📝 ' + note.strip(), '']
    later = ' и '.join(w for w, k in (('сборка', 'Сборка'), ('крыша', 'Кровельные работы')) if sums[k])
    lines.append('✅ Рубим вручную 20+ лет. Цена фиксируется в договоре. Аванс 30 %, остаток — при получении сруба'
                 + (f', {later} — после выполнения.' if later else '.'))
    if model_url:
        from kp.render3d import pretty_url
        lines.append(f'👀 Ваш сруб в 3D: {pretty_url(model_url)}')
    lines.append((f'⏳ Цена до {valid_until}. ' if valid_until else '') + 'Ответьте «Да» — забронируем срок.')
    lines.append(f'📞 {pdf_quote.PHONE} · {pdf_quote.CHANNEL_URL}')
    return '\n'.join(lines)
