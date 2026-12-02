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
- пиломатериалы = м³ × 17 500 ₽/м³; м³ — ПО ТАБЛИЦЕ ВЛАДЕЛЬЦА (LUMBER_TABLE, крыша + полы + потолки),
  нет размера в таблице — по площади между строками; 2 этажа — объём × 2; можно указать м³ вручную.
- объём по таблице делится на части «крыша / пол / потолок» пропорционально поштучной раскладке
  (крыша — стропила и обрешётка; пол — балки пола (и перекрытия) и доска пола; потолок — балки и доска потолка).
  Любую часть можно выключить или задать ей свой объём; все части включены — итог равен таблице.

Тип крыши и веранда (02.12, только CRM):
- крыша двускатная или односкатная — одна на всю постройку; односкатная: один скат через всю ширину,
  подъём = высота конька, скат = √(W² + h²) × (W + 2 свеса) / W; стропила по одному, обрешётка на один скат;
- «крыша с верандой» — над верандой та же крыша, что над срубом, одна общая: тот же уклон, считаем по общему
  прямоугольнику (веранда у короткой стены — длиннее конёк, у длинной — шире пролёт, конёк выше в той же пропорции);
- пиломатериалы крыши — объём по таблице × (стропила и обрешётка этой крыши / стропила и обрешётка обычной
  двускатной над срубом), то есть по тем же формулам; пол на веранде (по желанию) — балки и доска 40 мм так же, как в срубе.
"""
import math

ROOF_RATE = 1800          # ₽ за м² кровельных работ
LUMBER_M3 = 17500         # ₽ за м³ пиломатериалов
OVERHANG = 0.5            # свес, м
DEFAULT_RIDGE = 1.5       # высота конька над стенами, если рубленых фронтонов нет, м
# Пиломатериалы на сруб полностью (крыша, полы, потолки), м³ — таблица владельца (30.11).
# Размеры, которых нет в таблице, — по площади между соседними строками.
LUMBER_TABLE = {(4, 4): 4.05, (5, 3): 3.86, (6, 4): 6.2, (6, 6): 7.6, (6, 7): 8.5, (7, 7): 9.8, (8, 8): 12.5,
                (9, 9): 15.6, (9, 10): 17.1, (10, 10): 19.55, (9, 11): 19.1, (10, 11): 20.6, (11, 12): 24.2,
                (12, 12): 25.1}


def lumber_m3(L, W):
    """(м³, откуда) по таблице владельца."""
    a, b = sorted((round(L, 2), round(W, 2)))
    for (x, y), v in LUMBER_TABLE.items():
        if (min(x, y), max(x, y)) == (a, b):
            return v, f'по таблице {_m(x)}×{_m(y)}'
    pts = sorted({}.fromkeys(sorted((x * y, v) for (x, y), v in LUMBER_TABLE.items())))
    S = a * b
    lo = max((q for q in pts if q[0] <= S), default=pts[0])
    hi = min((q for q in pts if q[0] >= S), default=pts[-1])
    if lo[0] == hi[0]:   # за краем таблицы — по наклону крайних строк
        (s1, v1), (s2, v2) = (pts[0], pts[1]) if S < pts[0][0] else (pts[-2], pts[-1])
        v = v1 + (v2 - v1) * (S - s1) / (s2 - s1)
    else:
        v = lo[1] + (hi[1] - lo[1]) * (S - lo[0]) / (hi[0] - lo[0])
    return round(max(v, 0.5), 2), 'по площади между строками таблицы'


def _m(x):
    return format(x, 'g').replace('.', ',')


GROUPS = (('roof', 'крыша'), ('floor', 'пол'), ('ceiling', 'потолок'))


def _parts(v):
    """Какие части пиломатериалов считаем; пусто/нет параметра — все (старые КП)."""
    if v is None or str(v).strip() in ('', 'all'):
        return {k for k, _ in GROUPS}
    if str(v).strip() == 'none':
        return set()
    return {x for x in str(v).split(',') if x in {k for k, _ in GROUPS}}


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

    vr = veranda(p)
    vl, vlong = vr['vl'], vr['long']
    shed = str(p.get('roof_type') or '') == 'shed'
    rv = bool(vl) and vr['roof']
    vfl = bool(vl) and vr['floor']
    Lr = L + (vl if rv and not vlong else 0)          # общий прямоугольник под крышей
    Wr = W + (vl if rv and vlong else 0)
    hr = h * Wr / W                                    # тот же уклон, что над срубом

    def roof_geo(Lx, Wx, hx, one):
        if one:
            sl = math.hypot(Wx, hx) * ((Wx + 2 * over) / Wx)
        else:
            hx2 = Wx / 2
            sl = math.hypot(hx2, hx) * ((hx2 + over) / hx2)
        n_sl = 1 if one else 2
        ln = Lx + 2 * over
        pr = _ceil(Lx / .6) + 1
        rw = _ceil(sl / .35) + 1
        return sl, ln, n_sl, pr, rw, .05 * .15 * sl * pr * n_sl, .025 * .1 * ln * rw * n_sl

    slope, length, nsl, pairs, rows, v_raf, v_bat = roof_geo(Lr, Wr, hr, shed)
    area = round(nsl * slope * length, 2)   # площадь до сотых — сумма = «площадь × ставка» ровно как в тексте
    base_roof = sum(roof_geo(L, W, h, False)[5:])     # обычная двускатная только над срубом — основа таблицы
    beams = _ceil(L / .6) + 1
    levels = floors + 1
    vwall = (L if vlong else W) if vfl else 0          # пол веранды: во всю стену, глубина = длина веранды
    vbeams = _ceil(vwall / .6) + 1 if vfl else 0
    vol = {
        'rafters': v_raf,
        'battens': v_bat,
        'beams': .1 * .15 * W * beams * levels + .1 * .15 * vl * vbeams,
        'floor': .04 * L * W * floors + .04 * vl * vwall,
        'ceiling': .025 * L * W * floors,
    }
    def c(x, fmt='g'):
        return format(x, fmt).replace('.', ',')
    how = {
        'rafters': (f"{pairs} шт. × {c(slope, '.2f')} м" if shed else f"{pairs} пар × 2 шт. × {c(slope, '.2f')} м"),
        'battens': f"{rows} рядов × {'1 скат' if shed else '2 ската'} × {c(length, '.2f')} м",
        'beams': f'{beams} шт. × {levels} ур. × {c(W)} м' + (f' + веранда {vbeams} шт. × {c(vl)} м' if vfl else ''),
        'floor': f'{c(L)} × {c(W)} м' + (' × 2 этажа' if floors == 2 else '') + (f' + веранда {c(vl)} × {c(vwall)} м' if vfl else ''),
        'ceiling': f'{c(L)} × {c(W)} м' + (' × 2 этажа' if floors == 2 else ''),
    }
    parts = [{'key': k, 'name': n, 'm3': round(vol[k], 3), 'how': how[k], 'on': k not in off} for k, n in PARTS]
    own_area, own_roof, own_lumber = _f(p.get('roof_area'), 0), _f(p.get('roof_sum'), 0), _f(p.get('lumber_sum'), 0)
    total, src = lumber_m3(L, W)
    if floors == 2:   # второй этаж считаем как первый (решение владельца 30.11)
        total, src = round(total * 2, 2), src + ' × 2 этажа'
    # части: крыша / пол / потолок — доли по поштучной раскладке
    # доли таблицы — по обычной двускатной над срубом; крыша и пол веранды — в той же пропорции к поштучной раскладке
    bl = .1 * .15 * W * beams
    vfloor = .1 * .15 * vl * vbeams + .04 * vl * vwall
    piece = {'roof': base_roof, 'floor': bl * floors + .04 * L * W * floors, 'ceiling': bl + vol['ceiling']}
    ps = sum(piece.values()) or 1
    scale = {'roof': (v_raf + v_bat) / base_roof, 'floor': (piece['floor'] + vfloor) / piece['floor'], 'ceiling': 1}
    if abs(scale['roof'] - 1) > 1e-9 or vfl:
        total = round(sum(total * piece[k] / ps * scale[k] for k in piece), 2)
        src += ', ' + ', '.join(x for x in (('односкатная' if shed else '') ,
                                            ('крыша над верандой' if rv else ''), ('пол веранды' if vfl else '')) if x)
    on_set = _parts(p.get('lumber_parts'))
    groups = []
    for k, n in GROUPS:
        own = _f(p.get('lumber_m3_' + k), 0)
        groups.append({'key': k, 'name': n, 'on': k in on_set, 'own': bool(own),
                       'm3': round(own or total and (total * piece[k] / sum(piece[j] * scale[j] for j in piece)) * scale[k], 2)})
    m3 = round(sum(g['m3'] for g in groups if g['on']), 2)
    if all(g['on'] and not g['own'] for g in groups):
        m3 = total
    elif any(g['own'] for g in groups if g['on']):
        src = 'по частям, есть свои значения'
    else:
        src = 'по частям из таблицы'
    manual = _f(p.get('lumber_m3'), 0)
    if manual:
        m3, src = manual, 'указано вручную'
    names = [g['name'] for g in groups if g['on']]
    return {
        'ridge': round(h, 2), 'rise': round(hr, 2), 'over': over, 'shed': shed, 'slopes': nsl,
        'type_name': 'односкатная' if shed else 'двускатная', 'ver_roof': rv, 'ver_floor': vfl, 'vl': vl, 'ver_long': vlong,
        'cover': ('сруб и веранда — одна крыша' if rv else 'только над срубом') if vl else '',
        'roof_L': round(Lr, 2), 'roof_W': round(Wr, 2), 'pieces': pairs * nsl, 'rows': rows, 'rate': int(rate), 'lumber_price': int(m3p),
        'slope': round(slope, 2), 'length': round(length, 2), 'calc_area': round(area, 2),
        'area': round(own_area or area, 2), 'area_own': bool(own_area),
        'roof_cost': int(own_roof or round((own_area or area) * rate)), 'roof_own': bool(own_roof),
        'parts': parts, 'groups': groups, 'm3_total': total, 'm3': round(m3, 2), 'm3_src': src,
        'lumber_cost': int(own_lumber or round(m3 * m3p)) if (names or manual or own_lumber) else 0,
        'lumber_own': bool(own_lumber),
        'lumber_desc': lumber_desc(names, m3),
    }


def veranda(p):
    """Веранда из параметров КП: глубина, у длинной ли стены, крыша над ней (по умолчанию нет — старые КП), пол."""
    vl = _f(p.get('veranda_length'), 0) if str(p.get('extension_mode') or '') == 'veranda' else 0
    return {'vl': vl, 'long': str(p.get('extension_side') or '') == 'long',
            'roof': str(p.get('roof_ver') or '') == '1', 'floor': str(p.get('ver_floor') or '') == '1'}


def lumber_desc(names, m3):
    """«для крыши, пола и потолка — 6,2 м³» (строка для договора)."""
    gen = {'крыша': 'крыши', 'пол': 'пола', 'потолок': 'потолка'}
    w = [gen.get(n, n) for n in names]
    who = (', '.join(w[:-1]) + ' и ' + w[-1]) if len(w) > 1 else (w[0] if w else '')
    return ('для ' + who + ' — ' if who else '') + _m(round(m3, 2)) + ' м³'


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
