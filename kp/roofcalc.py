"""Расчёт кровельных работ и пиломатериалов — ТОЛЬКО для сотрудников CRM (клиенту формулы не показываем).

Методика владельца (из первой версии калькулятора, 23.11):
- крыша двускатная, конёк вдоль длинной стороны; свес 0,5 м по горизонтали со всех сторон;
- скат = √((W/2)² + h²) × (W/2 + свес) / (W/2); длина крыши = L + 2 × свес; площадь = 2 скатa × длина;
- кровельные работы = площадь × 1 800 ₽/м²;
- стропила 50×150: пар = ⌈L / 0,6⌉ + 1, в паре 2 стропила длиной ската;
- обрешётка 25×100: рядов на скат = ⌈скат / 0,35⌉ + 1, длина ряда = длина крыши, 2 ската;
- балки 100×150: штук на уровень = ⌈L / 0,6⌉ + 1, длина = W; уровни: пол и потолок
  (2 этажа — пол, перекрытие и потолок: 3 уровня);
- доска пола 40 мм и потолка 25 мм: L × W на каждый этаж;
- пиломатериалы = сумма м³ × 17 500 ₽/м³. Без запаса на раскрой. Веранда и выносы не входят.
"""
import math

ROOF_RATE = 1800          # ₽ за м² кровельных работ
LUMBER_M3 = 17500         # ₽ за м³ пиломатериалов
OVERHANG = 0.5            # свес, м
DEFAULT_RIDGE = 1.5       # высота конька над стенами, если рубленых фронтонов нет, м
PARTS = (('rafters', 'Стропила 50×150'), ('battens', 'Обрешётка 25×100'), ('beams', 'Балки 100×150'),
         ('floor', 'Доска пола 40 мм'), ('ceiling', 'Доска потолка 25 мм'))


def _ceil(x):
    return math.ceil(x - 1e-10)


def _f(v, d):
    try:
        x = float(str(v).replace(',', '.').strip())
        return x if math.isfinite(x) and x >= 0 else d
    except (TypeError, ValueError):
        return d


def calc(L, W, floors=1, ridge=0.0, p=None):
    """L, W — размеры сруба; ridge — рубленые фронтоны (м). p — настройки из формы (строки)."""
    p = p or {}
    L, W = max(float(L), float(W)), min(float(L), float(W))   # конёк вдоль длинной стороны
    h = _f(p.get('roof_ridge'), 0) or (float(ridge) if ridge else DEFAULT_RIDGE)
    over = _f(p.get('roof_over'), OVERHANG)
    rate = _f(p.get('roof_rate'), ROOF_RATE) or ROOF_RATE
    m3p = _f(p.get('lumber_price'), LUMBER_M3) or LUMBER_M3
    off = set(str(p.get('lumber_off') or '').split(','))
    floors = 2 if int(floors or 1) == 2 else 1

    half = W / 2
    slope = math.hypot(half, h) * ((half + over) / half)
    length = L + 2 * over
    area = 2 * slope * length
    pairs = _ceil(L / .6) + 1
    rows = _ceil(slope / .35) + 1
    beams = _ceil(L / .6) + 1
    levels = floors + 1
    vol = {
        'rafters': .05 * .15 * slope * pairs * 2,
        'battens': .025 * .1 * length * rows * 2,
        'beams': .1 * .15 * W * beams * levels,
        'floor': .04 * L * W * floors,
        'ceiling': .025 * L * W * floors,
    }
    def c(x, fmt='g'):
        return format(x, fmt).replace('.', ',')
    how = {
        'rafters': f"{pairs} пар × 2 шт. × {c(slope, '.2f')} м",
        'battens': f"{rows} рядов × 2 ската × {c(length, '.2f')} м",
        'beams': f'{beams} шт. × {levels} ур. × {c(W)} м',
        'floor': f'{c(L)} × {c(W)} м' + (' × 2 этажа' if floors == 2 else ''),
        'ceiling': f'{c(L)} × {c(W)} м' + (' × 2 этажа' if floors == 2 else ''),
    }
    parts = [{'key': k, 'name': n, 'm3': round(vol[k], 3), 'how': how[k], 'on': k not in off} for k, n in PARTS]
    m3 = sum(vol[x['key']] for x in parts if x['on'])
    return {
        'ridge': round(h, 2), 'over': over, 'rate': int(rate), 'lumber_price': int(m3p),
        'slope': round(slope, 2), 'length': round(length, 2), 'area': round(area, 2),
        'roof_cost': int(round(area * rate)),
        'parts': parts, 'm3': round(m3, 2), 'lumber_cost': int(round(m3 * m3p)),
        'lumber_desc': ', '.join(x['name'][0].lower() + x['name'][1:] for x in parts if x['on']) +
                       (' — ' + f'{m3:.2f}'.replace('.', ',') + ' м³'),
    }


def from_params(params):
    """Расчёт по сохранённым параметрам КП (для договора). None — если размеров нет."""
    try:
        L, W = _f(params.get('length'), 0), _f(params.get('width'), 0)
        if not (L and W):
            return None
        return calc(L, W, 2 if str(params.get('floors')) == '2' else 1, _f(params.get('ridge'), 0), params)
    except Exception:
        return None


ROOF_LABEL, LUMBER_LABEL = 'Кровельные работы', 'Пиломатериалы'


def split_items(items):
    """Позиции КП → (позиции сруба/доставки/сборки, сумма кровельных работ, сумма пиломатериалов)."""
    rest, roof, lumber = [], 0, 0
    for l, a in items or []:
        s = str(l).strip().lower()
        if s.startswith(('кровельные работы', 'крыша', 'кровля')):
            roof += int(a)
        elif s.startswith('пиломатериал'):
            lumber += int(a)
        else:
            rest.append((l, a))
    return rest, roof, lumber
