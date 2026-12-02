"""3D-картинка сруба (PNG) для КП, ботов и CRM.

Та же геометрия, что у живой модели на сайте (assets/k3d/k3d.js): венцы со сдвигом в полбревна,
остатки в чашу / в лапу / дикий стиль (остатки разной длины в шахматном порядке), фронтоны со слегами,
перегородки, веранда, выносы. Брёвна не идеальные — как при ручной рубке: диаметр каждого бревна
случайный в выбранном диапазоне (20–25 или 25–32 см), сбег от комля к вершине, лёгкая кривизна.
Рендер — свой z-буфер на numpy (без браузера и видеокарты), сглаживание за счёт 2× суперсэмплинга.
"""
import io
import math
import random
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT = ROOT / 'assets' / 'fonts' / 'DejaVuSans.ttf'
FONT_B = ROOT / 'assets' / 'fonts' / 'DejaVuSans-Bold.ttf'

DEF = dict(type='баня', L=6.0, W=4.0, floors=1, H1=2.5, H2=2.5, R=0.0, d='20-25', cut='чаша', flat=False,
           part='none', part2='same', ext='none', vl=2.0, vw=4.0, ol=2.0, side='short')
CUT_CODE = {'чаша': 'ch', 'дикий': 'dk', 'лапа': 'lp'}
CODE_CUT = {v: k for k, v in CUT_CODE.items()}


def _f(v, default, lo, hi):
    try:
        x = float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    return round(min(hi, max(lo, x)), 2)


def from_query(q):
    """Короткие параметры ссылки на модель → параметры сруба (с ограничениями)."""
    g = q.get
    S = dict(DEF)
    S['type'] = 'дом' if g('t') in ('d', 'дом') else 'баня'
    S['L'] = _f(g('L'), 6, 2, 16); S['W'] = _f(g('W'), 4, 2, 16)
    S['floors'] = 2 if str(g('f')) == '2' else 1
    S['H1'] = _f(g('h'), 2.5, 1.5, 4); S['H2'] = _f(g('h2'), 2.5, .8, 4)
    S['R'] = _f(g('r'), 0, 0, 5)
    S['d'] = '25-32' if g('d') == '25-32' else '20-25'
    S['cut'] = CODE_CUT.get(g('c'), g('c') if g('c') in CUT_CODE else 'чаша')
    S['flat'] = str(g('fc')) == '1'
    S['fin'] = 'p' if g('fn') == 'p' else 'b'          # обработка бревна: с лубом (по умолчанию) / под рубанок
    S['part'] = g('p') if g('p') in ('1', '2') else 'none'
    S['part2'] = 'none' if g('p2') == 'n' else 'same'
    S['ext'] = {'v': 'veranda', 'o': 'overhang'}.get(g('e'), 'none')
    S['vl'] = _f(g('vl'), 2, .5, 6); S['vw'] = _f(g('vw'), 4, .5, 16); S['ol'] = _f(g('ol'), 2, .5, 12)
    S['side'] = 'long' if g('vs') == 'l' else 'short'     # веранда / выносы: по короткой (торец) или по длинной стене
    S['vwarm'] = str(g('vt')) == '1' and S['ext'] == 'veranda'   # веранда под тёплую: 4 венца снизу (только CRM)
    if str(g('sx')) == '1':      # картинка «для нас» (только CRM): крыша, пол, потолок, проёмы
        S['staff'] = True
        S['sp'] = ''.join(c for c in 'rfc' if c in str(g('sp') or ''))
        S['rh'] = _f(g('rh'), S['R'] or 1.5, .3, 5); S['ro'] = _f(g('ro'), .5, 0, 1.5)
        S['door'] = g('dr') if g('dr') in ('l', 's') else ''
        S['dw'] = _f(g('dw'), .8, .5, 1.6); S['dh'] = _f(g('dh'), 1.8, 1.2, 2.2)
        wins = [w for w in str(g('w') or '').split(',') if w in WIN_CODES][:4]
        S['wins'] = wins[:int(_f(g('wn'), len(wins), 0, 4))]
        S['ww'] = _f(g('ww'), .5, .3, 1.5); S['wh'] = _f(g('wh'), .4, .2, 1.2)
        S['rc'] = {k: str(g(k))[:12] for k in RC_OWN if g(k) not in (None, '')}
        S['own'] = own_parse(g)                             # свои значения из 3D-конструктора: только модель и количество
        S['rt'] = 's' if g('rt') == 's' else 'g'            # крыша: двускатная / односкатная
        S['rv'] = str(g('rv')) == '1' and S['ext'] == 'veranda'   # крыша и над верандой — одна общая
        S['vf'] = str(g('vf')) == '1' and S['ext'] == 'veranda'   # пол на веранде
    return S


# свои значения 3D-конструктора (только CRM, на суммы КП не влияют): шаг (м), количество (шт), сечение (мм), толщина (мм)
OWN_KEYS = ('rs', 'rn', 'rsec', 'bs', 'bn', 'bsec', 'js', 'jn', 'jsec', 'ft', 'ct', 'ps', 'psec', 'tsec', 'dsec')
OWN_DEF = {'rs': .6, 'rsec': (50, 150), 'bs': .35, 'bsec': (25, 100), 'js': .6, 'jsec': (100, 150), 'ft': 40, 'ct': 25,
           'ps': 1.0, 'psec': (100, 150), 'tsec': (150, 150), 'dsec': (50, 150)}
OWN_LIM = {'ps': (.3, 3), 'rs': (.2, 1.5), 'bs': (.05, 1), 'js': (.2, 1.5), 'rn': (2, 80), 'bn': (2, 120), 'jn': (2, 80), 'ft': (15, 80), 'ct': (10, 60)}


def _sec(v):
    import re
    m = re.fullmatch(r'\s*(\d{2,3})\s*[xх×*]\s*(\d{2,3})\s*', str(v or '').lower())
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    return (a, b) if 10 <= a <= 400 and 10 <= b <= 400 else None


def own_parse(g):
    o = {}
    for k in OWN_KEYS:
        v = g(k)
        if v in (None, ''):
            continue
        if k.endswith('sec'):
            sv = _sec(v)
            if sv:
                o[k] = sv
            continue
        try:
            x = float(str(v).replace(',', '.'))
        except ValueError:
            continue
        lo, hi = OWN_LIM[k]
        if math.isfinite(x) and lo <= x <= hi:
            o[k] = int(round(x)) if k in ('rn', 'bn', 'jn', 'ft', 'ct') else round(x, 2)
    return o


def own_query(o):
    """Свои значения → хвост ссылки в постоянном порядке (такой же собирает 3D-страница)."""
    out = []
    for k in OWN_KEYS:
        if k in (o or {}):
            v = o[k]
            out.append((k, f'{v[0]}x{v[1]}' if k.endswith('sec') else ('%g' % v)))
    return out


def own(S, k):
    return (S.get('own') or {}).get(k, OWN_DEF.get(k))


def shed_frame(S):
    """Односкатная (только CRM): крыша лежит на обвязке — на сколько поднять стропила (высота бруса обвязки), м."""
    return own(S, 'tsec')[1] / 1000 if S.get('staff') and S.get('rt') == 's' and 'r' in S.get('sp', '') else 0


def from_result(r):
    """Результат калькулятора (calc_banya / result_from_data или CRM) → параметры модели."""
    g = r.get
    pc = g('partition_count')
    part = str(pc) if pc in (1, 2) else ('1' if g('partitions') else 'none')
    ext = g('extension_mode') or ('veranda' if g('veranda_length') and g('veranda_width') else 'none')
    return dict(DEF, type=g('project_type') or 'баня', L=float(g('L', g('length', 6))), W=float(g('W', g('width', 4))),
                floors=int(g('floors') or 1), H1=float(g('H', g('height', 2.5))), H2=float(g('H2') or g('height2') or g('H', 2.5)),
                R=float(g('ridge') or 0), d=g('D') or g('diameter') or '20-25', cut=g('cut_style') if g('cut_style') in CUT_CODE else 'чаша',
                flat=bool(g('flat_crown')), part=part, part2='same' if g('partitions2', True) else 'none', ext=ext,
                vl=float(g('veranda_length') or 2), vw=float(g('veranda_width') or 4), ol=float(g('overhang_length') or 2),
                side='long' if g('extension_side') == 'long' else 'short', vwarm=bool(g('veranda_warm')),
                fin='p' if g('finish') == 'plane' else 'b')


def to_query(S):
    m = lambda x: ('%g' % round(float(x), 2))
    q = dict(t='d' if S['type'] == 'дом' else 'b', L=m(S['L']), W=m(S['W']), f=int(S['floors']), h=m(S['H1']))
    if int(S['floors']) == 2:
        q['h2'] = m(S['H2'])
    q['r'] = m(S['R']); q['d'] = S['d']; q['c'] = CUT_CODE.get(S['cut'], 'ch')
    if S['flat']:
        q['fc'] = 1
    if S.get('fin') == 'p':
        q['fn'] = 'p'
    if S['part'] in ('1', '2'):
        q['p'] = S['part']
        if int(S['floors']) == 2 and S['part2'] == 'none':
            q['p2'] = 'n'
    if S['ext'] == 'veranda':
        q.update(e='v', vl=m(S['vl']))   # ширина веранды = длина выбранной стены
        if S.get('vwarm'):
            q['vt'] = 1
    elif S['ext'] == 'overhang':
        q.update(e='o', ol=m(S['ol']))
    if S['ext'] in ('veranda', 'overhang') and S.get('side') == 'long':
        q['vs'] = 'l'
    return urlencode(q)


# ------------------------------------------------------------------ геометрия
def build_logs(S):
    """Список брёвен: (длина, масштаб радиуса, ось, центр, вид, seed). Длинная сторона — по X."""
    A, B = max(S['L'], S['W']), min(S['L'], S['W'])
    dmin, dmax = (.25, .32) if S['d'] == '25-32' else (.20, .25)
    dm = (dmin + dmax) / 2; r = dm / 2; p = dm * .8
    wild = S['cut'] == 'дикий'
    e = r * .85 if S['cut'] == 'лапа' else .32

    def end_len(i, side, cross):
        if not wild:
            return e
        j = random.Random(i * 31 + side * 7 + cross * 3).random()
        return (.62 if (i + side + cross) % 2 else .26) + (j - .5) * .08

    two = int(S['floors']) == 2
    Ht = S['H1'] + (S['H2'] if two else 0)
    n = max(4, round(Ht / p)); n1 = max(2, round(S['H1'] / p))
    yL = lambda i: r + i * p
    yS = lambda i: r + i * p + p / 2
    top = yS(n - 1) + r
    ver, oh = S['ext'] == 'veranda', S['ext'] == 'overhang'
    lng = (ver or oh) and S.get('side') == 'long'          # веранда / выносы вдоль длинной стены (сторона +Z)
    wall = A if lng else B                                 # стена, к которой примыкает веранда
    vl = S['vl'] if ver else 0; vw = wall if ver else 0     # веранда во всю длину стены
    full = ver and vw > wall - .3
    ol = S['ol'] if oh else 0                              # вынос: на столько каждое бревно-выпуск выходит от стены
    ext = vl + .1 if ver else ol
    extX, extZ = (0, ext) if lng else (ext, 0)
    flat = bool(S['flat']); emax = .66 if wild else e
    rel = emax + .3     # выпуск верхнего венца коротких стен под стропила
    vrows = (0, 1, 2, 3, n - 1) if ver and S.get('vwarm') else (0, n - 1)   # венцы веранды: низ (+3 под тёплую) и верх
    out = []

    def add(length, rs, axis, x, y, z, kind='wall', course=0):
        if length > .05:
            out.append((length, rs, axis, (x, y, z), kind, course))

    for z in (-B / 2, B / 2):
        for i in range(n):
            x0, x1 = -A / 2 - end_len(i, 0, 0), A / 2 + end_len(i, 1, 0)
            if oh and not lng and i == n - 1:
                x1 = A / 2 + max(e, ol)
            if full and not lng and i in vrows:
                x1 = A / 2 + vl + (rel if i == n - 1 else e)
            if flat and i == 0:
                add(x1 - x0, 1.06, 'x', (x0 + x1) / 2, r * .8, z, 'crown', i)
            else:
                add(x1 - x0, 1, 'x', (x0 + x1) / 2, yL(i), z, 'wall', i)
    for x in (-A / 2, A / 2):
        for i in range(n):
            z0, z1 = -B / 2 - end_len(i, 0, 1), B / 2 + end_len(i, 1, 1)
            if i == n - 1:      # верхнее бревно коротких стен — выпуск под стропила
                z0, z1 = -B / 2 - rel, B / 2 + rel
            if oh and lng and i == n - 1:
                z1 = B / 2 + max(rel, ol)
            if full and lng and i in vrows:
                z1 = B / 2 + vl + (rel if i == n - 1 else e)
            if flat and i == 0:
                add(z1 - z0, 1.3, 'z', x, r * 1.05, (z0 + z1) / 2, 'crown', i)
            else:
                add(z1 - z0, 1, 'z', x, yS(i), (z0 + z1) / 2, 'wall', i)
    npart = n1 if two and S['part2'] == 'none' else n
    if S['part'] in ('1', '2'):
        for i in range(npart):
            z0, z1 = -B / 2 - end_len(i + 1, 0, 1), B / 2 + end_len(i + 1, 1, 1)
            if i == n - 1:      # верхнее бревно поперечной стенки — тоже выпуск под стропила
                z0, z1 = -B / 2 - rel, B / 2 + rel
            add(z1 - z0, .96, 'z', 0, r * 1.05 if flat and i == 0 else yS(i), (z0 + z1) / 2, 'part', i)
    if S['part'] == '2':
        zp = B * .12
        for i in range(npart):
            x1 = A / 2 + end_len(i + 1, 1, 0)
            add(x1, .96, 'x', x1 / 2, yL(i), zp, 'part', i)
    if S['R'] > 0 and not (S.get('staff') and S.get('rt') == 's'):   # односкатная: вместо рубленых фронтонов — каркас (в 3D)
        m = max(1, round(S['R'] / p))
        for x in (-A / 2, A / 2):
            for k in range(1, m + 1):
                hw = B / 2 * (1 - (k - .5) * p / S['R'])
                if hw < .2:
                    break
                zc = -B / 2 + hw if S.get('staff') and S.get('rt') == 's' else 0
                add(2 * hw + .15, 1, 'z', x, yS(n - 1 + k), zc, 'gable', n + k)
        if oh and not lng:   # конёк — одно бревно сверху фронтонов, только вместе с выносами по торцу
            x0 = -A / 2 - emax - .3; x1 = A / 2 + max(e, ol) + .1
            add(x1 - x0, .95, 'x', (x0 + x1) / 2, yS(n - 1) + S['R'] + r * .1, 0, 'gable', 99)
    if ver and lng:      # веранда у длинной стены: боковые брёвна — продолжение торцевых стен, лицевое — вдоль X
        zf = B / 2 + vl
        if not full:
            for x in (-vw / 2, vw / 2):
                for i in vrows:
                    o = rel if i == n - 1 else e
                    add(vl + o + r, 1, 'z', x, yS(i), B / 2 - r + (vl + o + r) / 2, 'ver', i)
        for i in vrows:
            add(vw + 2 * (rel if i == n - 1 else e), 1, 'x', 0, yL(i), zf, 'ver', i)
        for x in (-vw / 2, vw / 2):
            add(yL(n - 1), .9, 'y', x, yL(n - 1) / 2, zf, 'ver', 0)
    elif ver:
        xf = A / 2 + vl
        if not full:
            for z in (-vw / 2, vw / 2):
                for i in vrows:   # верхние брёвна веранды — тоже выпуск под стропила
                    o = rel if i == n - 1 else e
                    add(vl + o + r, 1, 'x', A / 2 - r + (vl + o + r) / 2, yL(i), z, 'ver', i)
        for i in vrows:
            add(vw + 2 * (rel if i == n - 1 else e), 1, 'z', xf, yS(i), 0, 'ver', i)
        for z in (-vw / 2, vw / 2):
            add(yS(n - 1), .9, 'y', xf, yS(n - 1) / 2, z, 'ver', 0)
    # ленточный фундамент (только для вида): периметр, перегородки, веранда
    strips = [(-A / 2, -B / 2, A / 2, -B / 2), (-A / 2, B / 2, A / 2, B / 2), (-A / 2, -B / 2, -A / 2, B / 2), (A / 2, -B / 2, A / 2, B / 2)]
    if S['part'] in ('1', '2'):
        strips.append((0, -B / 2, 0, B / 2))
    if S['part'] == '2':
        strips.append((0, B * .12, A / 2, B * .12))
    if ver and lng:
        zf = B / 2 + vl
        strips += [(-vw / 2, B / 2, -vw / 2, zf), (vw / 2, B / 2, vw / 2, zf), (-vw / 2, zf, vw / 2, zf)]
    elif ver:
        xf = A / 2 + vl
        strips += [(A / 2, -vw / 2, xf, -vw / 2), (A / 2, vw / 2, xf, vw / 2), (xf, -vw / 2, xf, vw / 2)]
    info = dict(A=A, B=B, top=top, emax=emax, extX=extX, extZ=extZ, r=r, dmin=dmin, dmax=dmax, rmin=p * .58, strips=strips,
                p=p, n=n, n1=n1, two=two)
    if S.get('staff'):
        info['ops'] = ops = _openings(S, A, B, r, p)
        out = _cut(out, ops, A, B)
    return out, info


# ------------------------------------------------------------------ только CRM «для нас»: проёмы, крыша, пол, потолок
BOARD_KINDS = ('board', 'beam', 'rafter', 'batten', 'plate', 'post', 'brace')
FRAME_KINDS = ('plate', 'post', 'brace')   # каркас высокой стороны односкатной крыши
RC_OWN = ('roof_rate', 'roof_area', 'roof_sum', 'lumber_m3_roof', 'lumber_m3_floor', 'lumber_m3_ceiling', 'lumber_m3',
          'lumber_price', 'lumber_sum')
WIN_CODES = ('lf', 'lb', 'sf', 'sb')       # окно: длинная/короткая стена, лицевая (видна на картинке) / задняя
WIN_FACE = {'lf': 'z+', 'lb': 'z-', 'sf': 'x+', 'sb': 'x-'}


def _slots(Lf, blocked, w, k, margin=.35):
    """Центры k проёмов шириной w на стене длиной Lf: мимо углов и примыканий перегородок, равномерно."""
    free = [(-Lf / 2 + margin, Lf / 2 - margin)]
    for b0, b1 in sorted(blocked):
        nxt = []
        for a0, a1 in free:
            if b1 <= a0 or b0 >= a1:
                nxt.append((a0, a1))
                continue
            if b0 > a0:
                nxt.append((a0, b0))
            if b1 < a1:
                nxt.append((b1, a1))
        free = nxt
    cnt = [0] * len(free)
    for _ in range(k):
        best, bi = None, -1
        for i, (a0, a1) in enumerate(free):
            seg = (a1 - a0) / (cnt[i] + 1)
            if seg >= w + .15 and (best is None or (seg, (a0 + a1)) > best):
                best, bi = (seg, a0 + a1), i
        if bi < 0:
            break
        cnt[bi] += 1
    out = []
    for (a0, a1), m in zip(free, cnt):
        out += [a0 + (j + 1) * (a1 - a0) / (m + 1) for j in range(m)]
    return out


def _openings(S, A, B, r, p):
    """Проёмы: (стена, центр вдоль стены, ширина, низ, верх) — без самих дверей и окон, только отверстия.
    Дверь — по центру выбранной стены (лицевой: там же веранда), окна — равномерно, мимо двери и перегородок."""
    H1 = S['H1']
    flen = {'z+': A, 'z-': A, 'x+': B, 'x-': B}
    gap = r + .12
    blocked = {k: [] for k in flen}
    if S['part'] in ('1', '2'):
        blocked['z+'].append((-gap, gap)); blocked['z-'].append((-gap, gap))
    if S['part'] == '2':
        blocked['x+'].append((B * .12 - gap, B * .12 + gap))
    ops = []
    y0 = r + p * 1.5                                   # порог чуть выше пола
    dtop = min(y0 + S['dh'], H1 - p)
    if S.get('door') in ('l', 's'):
        f = 'z+' if S['door'] == 'l' else 'x+'
        c = _slots(flen[f], blocked[f], S['dw'], 1)
        if c:
            ops.append((f, c[0], S['dw'], y0, dtop, 'door'))
            blocked[f].append((c[0] - S['dw'] / 2 - .25, c[0] + S['dw'] / 2 + .25))
    wy0 = y0 + 1.05                                    # низ окна ~1,05 м от пола
    wtop = min(wy0 + S['wh'], H1 - p * 1.5)
    wy0 = max(min(wy0, wtop - S['wh']), .6)
    by_face = {}
    for w in S.get('wins') or ():
        by_face[WIN_FACE[w]] = by_face.get(WIN_FACE[w], 0) + 1
    for f, k in by_face.items():
        for c in _slots(flen[f], blocked[f], S['ww'], k):
            ops.append((f, c, S['ww'], wy0, wtop, 'win'))
    return ops


def _cut(out, ops, A, B):
    """Разрезать брёвна стен там, где проёмы (центр бревна по высоте — внутри проёма)."""
    res = []
    for lg in out:
        length, rs, axis, (x, y, z), kind, course = lg
        if kind != 'wall' or axis not in ('x', 'z'):
            res.append(lg)
            continue
        mid = x if axis == 'x' else z
        segs = [(mid - length / 2, mid + length / 2)]
        for f, c, w, y0, y1, _ in ops:
            if not (y0 <= y <= y1):
                continue
            if axis == 'x' and not (f[0] == 'z' and abs(z - (B / 2 if f[1] == '+' else -B / 2)) < 1e-6):
                continue
            if axis == 'z' and not (f[0] == 'x' and abs(x - (A / 2 if f[1] == '+' else -A / 2)) < 1e-6):
                continue
            nxt = []
            for a0, a1 in segs:
                if c + w / 2 <= a0 or c - w / 2 >= a1:
                    nxt.append((a0, a1)); continue
                if c - w / 2 > a0:
                    nxt.append((a0, c - w / 2))
                if c + w / 2 < a1:
                    nxt.append((c + w / 2, a1))
            segs = nxt
        if len(segs) == 1 and abs(segs[0][1] - segs[0][0] - length) < 1e-9:
            res.append(lg)
            continue
        for a0, a1 in segs:
            if a1 - a0 > .05:
                cc = (a0 + a1) / 2
                res.append((a1 - a0, rs, axis, (cc, y, z) if axis == 'x' else (x, y, cc), kind, course))
    return res


def _obox(c, u, v, w, hu, hv, hw, kind, tint):
    """Брус/доска: центр c, оси u, v, w (единичные), полуразмеры — в формате сетки бревна."""
    c = np.array(c, float); ax = [np.array(a, float) for a in (u, v, w)]; hs = (hu, hv, hw)
    P, N, tris = [], [], []
    for i in range(3):
        a, b, d = ax[i], ax[(i + 1) % 3], ax[(i + 2) % 3]
        ha, hb, hd = hs[i], hs[(i + 1) % 3], hs[(i + 2) % 3]
        for sgn in (1, -1):
            fc = c + a * ha * sgn
            o = len(P)
            P += [fc + b * hb + d * hd, fc - b * hb + d * hd, fc - b * hb - d * hd, fc + b * hb - d * hd]
            N += [a * sgn] * 4
            tris += [(o, o + 1, o + 2), (o, o + 2, o + 3)]
    P = np.array(P, float); N = np.array(N, float)
    return P, N, np.zeros(len(P)), np.zeros(len(P)), np.array(tris), tint, 0.0, kind


def _boards(S, info, view):
    """Наши работы из дерева: крыша (стропила 50×150, обрешётка 25×100), пол и потолок (балки 100×150, доски).
    Без кровли, металла и утепления. view='top' — без крыши, потолок наполовину, чтобы был виден пол."""
    A, B, top, r, p, n, n1 = (info[k] for k in ('A', 'B', 'top', 'r', 'p', 'n', 'n1'))
    lift = info.get('lift', 0)
    parts = S.get('sp', 'rfc')
    rnd = random.Random(11)
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    M = []

    G = info.setdefault('bgroups', [])
    grp = ['floor']

    def box(c, u, v, w, hu, hv, hw, kind):
        M.append(_obox((c[0], c[1] + lift, c[2]), u, v, w, hu, hv, hw, kind, .92 + rnd.random() * .14))
        G.append('roof' if kind in ('rafter', 'batten') + FRAME_KINDS else grp[0])
        info.setdefault('blens', []).append(2 * hu)
        info.setdefault('bvols', []).append(8 * hu * hv * hw)

    yL = lambda i: r + i * p
    inA, inB = A - .12, B - .12                       # внутри стен (концы прячутся в брёвнах)
    js, (jw, jh) = own(S, 'js'), [x / 1000 for x in own(S, 'jsec')]
    ft, ct = own(S, 'ft') / 1000, own(S, 'ct') / 1000
    nb = own(S, 'jn') or math.ceil(A / js - 1e-9) + 1
    bx = [-A / 2 + .2 + i * (A - .4) / max(1, nb - 1) for i in range(nb)]

    def beams(yc):
        for x in bx:
            box((x, yc, 0), Z, Y, X, inB / 2, jh / 2, jw / 2, 'beam')

    def deck(ytop, th, x0, x1):
        k = max(1, int(inB / .156))
        wd = inB / k
        for j in range(k):
            zc = -inB / 2 + (j + .5) * wd
            box(((x0 + x1) / 2, ytop - th / 2, zc), X, Y, Z, (x1 - x0) / 2, th / 2, wd / 2 - .003, 'board')

    yf = yL(1)                                         # верх пола — на уровне второго венца
    grp[0] = 'floor'
    if 'f' in parts:
        beams(yf - ft - jh / 2)
        deck(yf, ft, -inA / 2, inA / 2)
    yc_top = yL(n - 1) + r                             # потолок — на верхнем венце длинных стен
    half = view == 'top'
    grp[0] = 'ceiling'
    if 'c' in parts:
        beams(yc_top - jh / 2)
        deck(yc_top + ct, ct, -inA / 2, 0 if half else inA / 2)
    if info.get('two'):                                # перекрытие между этажами: пол 2 этажа сверху, потолок 1 этажа снизу
        y2 = yL(n1) + r * .2
        grp[0] = 'floor'
        if 'f' in parts or 'c' in parts:
            beams(y2 - ft - jh / 2)
        if 'f' in parts:
            deck(y2, ft, -inA / 2, inA / 2)
        grp[0] = 'ceiling'
        if 'c' in parts:
            deck(y2 - ft - jh, ct, -inA / 2, inA / 2)
    if S.get('vf') and 'f' in parts:                    # пол веранды: балки поперёк, доска 40 мм вдоль стены
        vl = S['vl']; ytop = yL(0) + r * .6
        lng = S.get('side') == 'long'
        if lng:
            xa, xb, za, zb = -A / 2 + r, A / 2 - r, B / 2 + r, B / 2 + vl - r
        else:
            xa, xb, za, zb = A / 2 + r, A / 2 + vl - r, -B / 2 + r, B / 2 - r
        run = (xb - xa) if lng else (zb - za)            # вдоль стены
        dep = (zb - za) if lng else (xb - xa)            # глубина веранды
        U, V = (X, Z) if lng else (Z, X)
        nvb = math.ceil(run / js - 1e-9) + 1
        grp[0] = 'floor'
        for i in range(nvb):
            t = -run / 2 + .1 + i * (run - .2) / max(1, nvb - 1)
            c = ((xa + xb) / 2 + (t if lng else 0), ytop - ft - jh / 2, (za + zb) / 2 + (0 if lng else t))
            box(c, V, Y, U, dep / 2, jh / 2, jw / 2, 'beam')
            info.setdefault('bver', {})[len(M) - 1] = 1
        k = max(1, int(dep / .156)); wd = dep / k
        for j in range(k):
            t = -dep / 2 + (j + .5) * wd
            c = ((xa + xb) / 2 + (0 if lng else t), ytop - ft / 2, (za + zb) / 2 + (t if lng else 0))
            box(c, U, Y, V, run / 2, ft / 2, wd / 2 - .003, 'board')
            info['bver'][len(M) - 1] = 1
    if 'r' in parts and view != 'top':
        over = S.get('ro', .5)
        x0, x1, z0, z1, hr = roof_box(S, A, B)
        Lr, Wr, xc, zc = x1 - x0, z1 - z0, (x0 + x1) / 2, (z0 + z1) / 2
        rs, (rw, rh_) = own(S, 'rs'), [x / 1000 for x in own(S, 'rsec')]
        bs, (bt, bw) = own(S, 'bs'), [x / 1000 for x in own(S, 'bsec')]
        npairs = own(S, 'rn') or math.ceil(Lr / rs - 1e-9) + 1
        if S.get('rt') == 's':                           # односкатная: высокая сторона сзади (−Z), вниз к лицу и веранде
            k = hr / Wr
            dn = _normalize(np.array([0, -hr, Wr])); nr = _normalize(np.array([0, Wr, hr]))
            Ltot = (Wr + 2 * over) * math.hypot(1, k)
            th = shed_frame(S)                           # стропила лежат на обвязке
            start = np.array([0, top + th + hr + over * k, z0 - over])
            slopes = [(start, dn, nr)]
            # каркас высокой стороны (как делаем): обвязка на обеих стенах, стойки с раскосами, верхний брус под стропилами
            tw = own(S, 'tsec')[0] / 1000
            pa, pb = [v / 1000 for v in own(S, 'psec')]
            dt, dw_ = [v / 1000 for v in own(S, 'dsec')]
            span = Lr + .2
            for zz in (z0, z1):
                box((xc, top + th / 2, zz), X, Y, Z, span / 2, th / 2, tw / 2, 'plate')
            base, hp = top + th, hr - th                 # стойки — от нижней обвязки до верхней
            if hr > th * 1.2:
                box((xc, top + th + hr - th / 2, z0), X, Y, Z, span / 2, th / 2, tw / 2, 'plate')
            if hp > .12:
                npo = math.ceil(Lr / own(S, 'ps') - 1e-9) + 1
                xs = [x0 + i * Lr / (npo - 1) for i in range(npo)]
                for x in xs:
                    box((x, base + hp / 2, z0), Y, X, Z, hp / 2, pa / 2, pb / 2, 'post')
                for i in range(npo - 1):                  # раскосы ёлочкой, в каждом пролёте
                    xa_, xb_ = xs[i] + pa / 2, xs[i + 1] - pa / 2
                    if xb_ - xa_ < .2:
                        continue
                    ya_, yb_ = (base, base + hp) if i % 2 == 0 else (base + hp, base)
                    u = _normalize(np.array([xb_ - xa_, yb_ - ya_, 0])); v = np.array([-u[1], u[0], 0])
                    ln = math.hypot(xb_ - xa_, hp)
                    box(((xa_ + xb_) / 2, base + hp / 2, z0), u, v, Z, ln / 2 - dw_ * .3, dw_ / 2, dt / 2, 'brace')
        else:
            hs = Wr / 2
            Ltot = math.hypot(hs + over, (hs + over) * hr / hs)
            ridge = np.array([0, top + hr, zc])
            slopes = [(ridge, _normalize(np.array([0, -hr, sg * hs])), _normalize(np.array([0, hs, sg * hr]))) for sg in (1, -1)]
        for st, dn, nr in slopes:
            for i in range(npairs):
                x = x0 + i * Lr / max(1, npairs - 1)
                c = st + dn * Ltot / 2 + nr * rh_ / 2 + np.array([x, 0, 0])
                box(c, dn, nr, X, Ltot / 2, rh_ / 2, rw / 2, 'rafter')
            rows = own(S, 'bn') or math.ceil(Ltot / bs - 1e-9) + 1
            for j in range(rows):
                t = .06 + j * (Ltot - .12) / max(1, rows - 1)
                c = st + dn * t + nr * (rh_ + bt / 2) + np.array([xc, 0, 0])
                box(c, X, nr, dn, Lr / 2 + over, bt / 2, bw / 2, 'batten')
        info['roof_top'] = top + hr + (over * hr / Wr + shed_frame(S) if S.get('rt') == 's' else 0) + .2
    return M


def roof_box(S, A, B):
    """Прямоугольник под крышей (по осям стен) и подъём: веранда под общей крышей — тот же уклон."""
    vl = S['vl'] if S.get('rv') else 0
    lng = S.get('side') == 'long'
    x0, x1, z0, z1 = -A / 2, A / 2 + (0 if lng else vl), -B / 2, B / 2 + (vl if lng else 0)
    return x0, x1, z0, z1, S.get('rh', 1.5) * (z1 - z0) / B


# ------------------------------------------------------------------ сетка бревна
RS = 16  # граней по окружности
# Ленточный фундамент на картинке: в CRM — да, на сайте картинки без него (живая 3D на сайте — с лентой).
FOUNDATION = True
LIFT, STRIP = .45, .42


def _box_mesh(x0, z0, x1, z1, h=LIFT, w=STRIP):
    """Бетонная лента от (x0,z0) до (x1,z1) — в формате сетки бревна, kind='found'."""
    xa, xb = min(x0, x1) - w / 2, max(x0, x1) + w / 2
    za, zb = min(z0, z1) - w / 2, max(z0, z1) + w / 2
    faces = [((0, 1, 0), [(xa, h, za), (xa, h, zb), (xb, h, zb), (xb, h, za)]),
             ((1, 0, 0), [(xb, 0, za), (xb, h, za), (xb, h, zb), (xb, 0, zb)]),
             ((-1, 0, 0), [(xa, 0, zb), (xa, h, zb), (xa, h, za), (xa, 0, za)]),
             ((0, 0, 1), [(xb, 0, zb), (xb, h, zb), (xa, h, zb), (xa, 0, zb)]),
             ((0, 0, -1), [(xa, 0, za), (xa, h, za), (xb, h, za), (xb, 0, za)])]
    P, N, tris = [], [], []
    for nrm, quad in faces:
        o = len(P); P += quad; N += [nrm] * 4
        tris += [(o, o + 1, o + 2), (o, o + 2, o + 3)]
    P = np.array(P, float); N = np.array(N, float)
    return P, N, np.zeros(len(P)), np.zeros(len(P)), np.array(tris), 1.0, 0.0, 'found'


def _log_mesh(length, rs, axis, c, kind, course, dmin, dmax):
    """Вершины, нормали, атрибуты и треугольники одного бревна (неидеального, как при ручной рубке)."""
    x, y, z = c
    rnd = random.Random(hash((round(x * 37), round(y * 41), round(z * 43), axis)) & 0xffffffff)
    rad = (dmin + rnd.random() * (dmax - dmin)) / 2 * rs
    taper = .86 + rnd.random() * .06                      # сбег: вершина тоньше комля
    butt = (course + (1 if axis == 'z' else 0)) % 2 == 0   # комли чередуем по венцам
    wild = kind != 'crown' and _CTX.get('wild')
    # изгиб только вбок (по горизонтали) — венцы ложатся плотно, без щелей
    bow = (.012 + rnd.random() * .02) * (1.8 if wild else 1) * min(1, length / 4) * (1 if rnd.random() < .5 else -1)
    rmin = 0 if axis == 'y' else _CTX.get('rmin', 0) * rs
    s1, s2 = rnd.random() * 10, rnd.random() * 10
    hs = max(4, int(length * 3))
    ang = np.linspace(0, math.tau, RS + 1)[:-1]
    t = np.linspace(0, 1, hs + 1)
    T_, A_ = np.meshgrid(t, ang, indexing='ij')
    ly = -length / 2 + T_ * length
    rr = rad * (np.where(butt, 1 - (1 - taper) * T_, taper + (1 - taper) * T_))
    if wild:
        k = 1 + .11 * np.sin(ly * 1.5 + s1) + .07 * np.sin(A_ * 3 + ly * 1.1 + s2) + .045 * np.sin(ly * 4.1 + s2)
    else:   # ручная рубка: лёгкие неровности, без «трубы»
        k = 1 + .035 * np.sin(ly * 1.3 + s1) + .025 * np.sin(A_ * 2 + ly * .9 + s2) + .015 * np.sin(ly * 3.7 + s2)
    rr = np.maximum(rr * k, rmin)                         # плотная укладка: не тоньше шага венцов
    bend = np.sin(np.pi * T_) * bow
    lx = np.cos(A_) * rr + (bend if axis == 'z' else 0)  # ось X: вбок — локальная z; ось Z: вбок — локальная x
    lz = np.sin(A_) * rr + (bend if axis == 'x' else 0)
    nx, nz = np.cos(A_), np.sin(A_)
    V = np.stack([lx, ly, lz], -1).reshape(-1, 3)
    N = np.stack([nx, np.zeros_like(nx), nz], -1).reshape(-1, 3)
    U = (A_ / math.tau).reshape(-1)
    CAP = -(1 + T_ * length).reshape(-1)     # боковая поверхность: −(1 + метры вдоль бревна); торцы — > 0
    idx = lambda i, j: i * RS + (j % RS)
    tris = []
    for i in range(hs):
        for j in range(RS):
            a, b, c2, d = idx(i, j), idx(i, j + 1), idx(i + 1, j), idx(i + 1, j + 1)
            tris += [(a, c2, b), (b, c2, d)]
    # торцы: центр + кольцо, нормаль вдоль оси, координата «радиус» для годовых колец
    base = len(V)
    capV, capN, capU, capC = [], [], [], []
    for end, sgn in ((0, -1), (hs, 1)):
        ring = V[end * RS:(end + 1) * RS]
        cen = ring.mean(0)
        capV += [cen] + list(ring); capN += [(0, sgn, 0)] * (RS + 1); capU += [0] * (RS + 1); capC += [0] + [1] * RS
        o = base + (0 if sgn < 0 else RS + 1)
        for j in range(RS):
            tris.append((o, o + 1 + j, o + 1 + (j + 1) % RS))
    V = np.vstack([V, np.array(capV)]); N = np.vstack([N, np.array(capN, float)])
    U = np.concatenate([U, capU]); CAP = np.concatenate([CAP, np.array(capC, float) + .0001])
    # локальные оси → мировые
    if axis == 'x':
        P = np.stack([V[:, 1], V[:, 0], V[:, 2]], -1); NN = np.stack([N[:, 1], N[:, 0], N[:, 2]], -1)
    elif axis == 'z':
        P = np.stack([V[:, 0], V[:, 2], V[:, 1]], -1); NN = np.stack([N[:, 0], N[:, 2], N[:, 1]], -1)
    else:
        P, NN = V.copy(), N.copy()
    P = P + np.array([x, y, z])
    tint = .9 + rnd.random() * .14
    seed = rnd.random() * 100
    return P, NN, U, CAP, np.array(tris), tint, seed, kind



# Обработка бревна: «b» — с лубом (кору сняли, луб оставили: светлая древесина с полосами и пятнами луба вдоль бревна),
# «p» — под рубанок (ровная светлая древесина). u — доля окружности, v — метры вдоль бревна.
FIN_NAME = {'b': 'с лубом', 'p': 'под рубанок'}


def _wood(u, v, seed, tint, fin='b', fine=True):
    t = math.tau
    if fin == 'p':
        g = 1 + .02 * np.sin(v * .9 + u * t * 2 + seed)
        if fine:
            g = g + .035 * np.sin(u * t * 23 + seed) + .025 * np.sin(u * t * 51 + seed * 1.7)
        return np.array([242, 192, 118], np.float32)[None] * (g * tint)[:, None]
    a = np.sin(u * t * 3 + 1.6 * np.sin(v * .55 + seed) + seed * .7)
    b = np.sin(u * t * 5 - v * .35 + seed * 1.9)
    c = np.sin(v * 1.7 + u * t + seed * 2.3)
    m = np.clip((.55 * a + .3 * b + .25 * c - .12) / .3, 0, .92)[:, None]          # где остался луб
    col = np.array([242, 194, 116], np.float32)[None] * (1 - m) + np.array([152, 96, 44], np.float32)[None] * m
    f = 1 + (.05 * np.sin(u * t * 41 + seed) + .03 * np.sin(u * t * 17 + v * .4 + seed) if fine else .03 * np.sin(u * t * 7 + v * .6 + seed))
    return col * (f * tint)[:, None]


_CTX = {}


# ------------------------------------------------------------------ рендер
def _normalize(v):
    return v / np.linalg.norm(v)


def _raster(TQ, W_, H_):
    """Z-буфер пачками: для каждого пикселя — ближайший треугольник и барицентрические веса.
    Треугольники группируются по размеру рамки, каждая пачка считается векторно (numpy)."""
    zbuf = np.full(W_ * H_, np.inf, np.float32)
    tbuf = np.zeros(W_ * H_, np.int32); abuf = np.zeros(W_ * H_, np.float32); bbuf = np.zeros(W_ * H_, np.float32)
    a, b, c = TQ[:, 0], TQ[:, 1], TQ[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    X0 = np.maximum(0, np.floor(TQ[:, :, 0].min(1))).astype(np.int32); X1 = np.minimum(W_ - 1, np.ceil(TQ[:, :, 0].max(1))).astype(np.int32)
    Y0 = np.maximum(0, np.floor(TQ[:, :, 1].min(1))).astype(np.int32); Y1 = np.minimum(H_ - 1, np.ceil(TQ[:, :, 1].max(1))).astype(np.int32)
    ok = (np.abs(area) > 1e-6) & (X1 >= X0) & (Y1 >= Y0) & (TQ[:, :, 2].min(1) > 0)
    ia = np.where(ok, 1 / np.where(ok, area, 1), 0).astype(np.float32)
    # класс рамки по ширине и высоте отдельно (степени двойки) — меньше пустых пикселей
    def cls(n):   # ступени по 4 пикселя до 32, дальше по 16, по 64 и степени двойки
        return np.where(n <= 32, -(-n // 4) * 4, np.where(n <= 128, -(-n // 16) * 16, np.where(n <= 512, -(-n // 64) * 64, 2 ** np.ceil(np.log2(np.maximum(n, 1))).astype(np.int64))))
    cw = cls((X1 - X0 + 1).astype(np.int64)); ch = cls((Y1 - Y0 + 1).astype(np.int64))
    key = np.where(ok, cw * 100000 + ch, -1)
    for kk in np.unique(key[key >= 0]):
        sel = np.nonzero(key == kk)[0]
        Sw, Sh = int(kk // 100000), int(kk % 100000)
        oy, ox = np.divmod(np.arange(Sw * Sh, dtype=np.int32), Sw)
        step = max(1, 400_000 // (Sw * Sh))
        for i in range(0, len(sel), step):
            k = sel[i:i + step]
            px = X0[k, None] + ox[None]; py = Y0[k, None] + oy[None]
            valid = (px <= X1[k, None]) & (py <= Y1[k, None])
            fx = px + np.float32(.5); fy = py + np.float32(.5)
            ax, ay, az = a[k, 0, None], a[k, 1, None], a[k, 2, None]
            bx, by, bz = b[k, 0, None], b[k, 1, None], b[k, 2, None]
            cx, cy, cz = c[k, 0, None], c[k, 1, None], c[k, 2, None]
            inv = ia[k, None]
            w0 = ((bx - fx) * (cy - fy) - (by - fy) * (cx - fx)) * inv
            w1 = ((cx - fx) * (ay - fy) - (cy - fy) * (ax - fx)) * inv
            m = valid & (w0 >= -1e-4) & (w1 >= -1e-4) & (w0 + w1 <= 1 + 1e-4)
            if not m.any():
                continue
            w0m, w1m = w0[m], w1[m]
            z = (w0 * az + w1 * bz + (1 - w0 - w1) * cz)[m]
            pix = (py * W_ + px)[m]
            tri = np.broadcast_to(k[:, None], m.shape)[m]
            closer = z < zbuf[pix]
            if not closer.any():
                continue
            f = np.nonzero(closer)[0]
            f = f[np.argsort(-z[f], kind='stable')]         # от дальних к ближним: ближний пишется последним
            ps = pix[f]
            zbuf[ps] = z[f]; tbuf[ps] = tri[f]; abuf[ps] = w0m[f]; bbuf[ps] = w1m[f]
    return zbuf.reshape(H_, W_), tbuf.reshape(H_, W_), abuf.reshape(H_, W_), bbuf.reshape(H_, W_)


_RLOCK = __import__('threading').Lock()    # картинки рисуем по одной: пик памяти ~0,5 ГБ на картинку


def render(S, width=1200, height=800, labels=True, title=True, view='out'):
    with _RLOCK:
        return _render(S, width, height, labels, title, view)


def _render(S, width=1200, height=800, labels=True, title=True, view='out'):
    logs, info = build_logs(S)
    _CTX['wild'] = S['cut'] == 'дикий'; _CTX['rmin'] = info['rmin']
    lift = LIFT if S.get('found', FOUNDATION) else 0
    meshes = [_log_mesh(ln, rs, ax, (c[0], c[1] + lift, c[2]), kd, co, info['dmin'], info['dmax']) for ln, rs, ax, c, kd, co in logs]
    if lift:
        meshes += [_box_mesh(*st) for st in info['strips']]
        info = dict(info, top=info['top'] + lift, lift=lift)
    if S.get('staff'):
        meshes += _boards(S, dict(info, top=info['top'] - lift, lift=lift), view)
    ss = 1.6   # суперсэмплинг: сглаживание краёв
    W_, H_ = int(width * ss), int(height * ss)
    # камера: тот же ракурс, что у живой модели
    center = np.array([info['extX'] / 2, info['top'] * .42, info['extZ'] / 2])
    vdir = _normalize(np.array([.42, 2.1, .78]) if view == 'top' else np.array([1, .62, 1.25]))
    dist = max(info['A'] + info['extX'], info['B'] + info['extZ'], info['top']) * 3.2
    eye = center + vdir * dist
    fwd = _normalize(center - eye); right = _normalize(np.cross(fwd, [0, 1, 0])); up = np.cross(right, fwd)
    fov = math.radians(30); f = 1 / math.tan(fov / 2)

    def project(P):
        d = P - eye
        xc, yc, zc = d @ right, d @ up, d @ fwd
        return np.stack([xc / zc * f, yc / zc * f, zc], -1)

    allP = np.vstack([m[0] for m in meshes] + [np.array([[-info['A'] / 2 - 1, 0, info['B'] / 2 + info['extZ'] + 1], [info['A'] / 2 + info['extX'] + 1, 0, -info['B'] / 2 - 1]])])
    pr = project(allP)
    mn, mx = pr[:, :2].min(0), pr[:, :2].max(0)
    top_pad = (.24 if S.get('staff') else .16) if title else .07
    sc = min(W_ * .86 / (mx[0] - mn[0]), H_ * (1 - top_pad - .1) / (mx[1] - mn[1]))
    ox = W_ / 2 - (mn[0] + mx[0]) / 2 * sc
    oy = H_ * (top_pad + (1 - top_pad - .06)) / 2 + (mn[1] + mx[1]) / 2 * sc
    to_screen = lambda q: np.stack([ox + q[..., 0] * sc, oy - q[..., 1] * sc, q[..., 2]], -1)

    sun = _normalize(np.array([9, 16, 7.]))
    fill = _normalize(np.array([-10, 6, -8.]))
    # все видимые треугольники сцены — одним массивом
    TQ, TN, TU, TC, TM = [], [], [], [], []
    honest = bool(S.get('staff'))
    tints, seeds = [], []
    for mi, (P, N, U, CAP, tris, tint, seed, kind) in enumerate(meshes):
        tints.append(tint); seeds.append(seed)
        Q = to_screen(project(P))
        fac = (N @ vdir) if (kind in BOARD_KINDS or honest) else (N @ (-vdir))   # картинка «для нас»: отсекаем по-честному
        T = tris[(fac > -.02)[tris].any(1)]       # отсечь задние грани
        TQ.append(Q[T]); TN.append(N[T]); TU.append(U[T]); TC.append(CAP[T]); TM.append(np.full(len(T), mi, np.int32))
    TQ = np.concatenate(TQ).astype(np.float32); TN = np.concatenate(TN).astype(np.float32)
    TU = np.concatenate(TU).astype(np.float32); TC = np.concatenate(TC).astype(np.float32); TM = np.concatenate(TM)
    zbuf = _raster(TQ, W_, H_)
    tri_id, wa, wb = zbuf[1], zbuf[2], zbuf[3]; zbuf = zbuf[0]

    # фон и мягкая тень на земле
    yy = np.linspace(0, 1, H_, dtype=np.float32)[:, None]
    col_bg = (np.array([244, 237, 224], np.float32) * (1 - yy[..., None]) + np.array([226, 214, 190], np.float32) * yy[..., None])  # H×1×3
    shadow = Image.new('L', (W_, H_), 0); sd = ImageDraw.Draw(shadow)
    A, B, top = info['A'], info['B'], info['top']
    shift = np.array([-sun[0], 0, -sun[2]]) / sun[1] * top * .55
    eZ = info['extZ']
    foot = np.array([[-A / 2 - .3, 0, -B / 2 - .3], [A / 2 + .3 + info['extX'], 0, -B / 2 - .3], [A / 2 + .3 + info['extX'], 0, B / 2 + .3 + eZ], [-A / 2 - .3, 0, B / 2 + .3 + eZ]])
    pts = np.vstack([foot, foot + shift])
    sp = to_screen(project(pts))[:, :2]
    from math import atan2
    cxy = sp.mean(0); hull = sorted(sp.tolist(), key=lambda q: atan2(q[1] - cxy[1], q[0] - cxy[0]))
    sd.polygon([tuple(q) for q in hull], fill=95)
    core = np.array([[-A / 2, 0, -B / 2], [A / 2, 0, -B / 2], [A / 2, 0, B / 2], [-A / 2, 0, B / 2]])
    sd.polygon([tuple(q) for q in to_screen(project(core))[:, :2].tolist()], fill=140)
    shadow = np.asarray(shadow.filter(ImageFilter.GaussianBlur(18 * ss)), np.float32)[..., None] / 255
    img = (col_bg * (1 - shadow * .42)).astype(np.uint8); del shadow

    hit = np.isfinite(zbuf)
    HY, HX = np.nonzero(hit)
    tints_a = np.array(tints, np.float32); seeds_a = np.array(seeds, np.float32)
    KCOL = {'found': (200, 193, 179), 'board': (232, 203, 156), 'beam': (214, 176, 122), 'rafter': (222, 186, 134), 'batten': (236, 210, 166),
            'plate': (205, 165, 112), 'post': (214, 176, 122), 'brace': (226, 192, 140)}
    found_a = np.array([m[7] in KCOL for m in meshes])
    mcol = np.array([KCOL.get(m[7], (0, 0, 0)) for m in meshes], np.float32)
    for c0 in range(0, len(HY), 300_000):          # освещение кусками — меньше памяти
        yy_, xx_ = HY[c0:c0 + 300_000], HX[c0:c0 + 300_000]
        ti = tri_id[yy_, xx_]; w0 = wa[yy_, xx_][:, None]; w1 = wb[yy_, xx_][:, None]; w2 = 1 - w0 - w1
        n = w0 * TN[ti, 0] + w1 * TN[ti, 1] + w2 * TN[ti, 2]
        u = (w0 * TU[ti, 0:1] + w1 * TU[ti, 1:2] + w2 * TU[ti, 2:3])[:, 0]
        cr = (w0 * TC[ti, 0:1] + w1 * TC[ti, 1:2] + w2 * TC[ti, 2:3])[:, 0]
        mid = TM[ti]
        tint = tints_a[mid]; seed = seeds_a[mid]
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)
        light = .74 + .08 * n[:, 1] + .46 * np.clip(n @ sun, 0, 1) + .1 * np.clip(n @ fill, 0, 1)
        if honest:   # честные грани освещены солнцем сильнее — приглушаем до тона обычной картинки
            light = .6 + .07 * n[:, 1] + .3 * np.clip(n @ sun, 0, 1) + .06 * np.clip(n @ fill, 0, 1)
        col = _wood(u, np.maximum(-cr - 1, 0), seed, tint, S.get('fin', 'b'))
        rad = np.clip(cr - .0001, 0, 1)
        rings = 1 - .11 * (np.sin(rad * 48 + seed) > .55) - .05 * np.sin(rad * 17 + seed)
        capcol = np.where((rad > .9)[:, None], np.array([150, 102, 56], np.float32)[None], np.array([238, 205, 148], np.float32)[None] * rings[:, None])
        col = np.where((cr > 0)[:, None], capcol, col) * light[:, None]
        gray = col.mean(1, keepdims=True); col = gray + (col - gray) * 1.12   # тёплая сосна, как на фото
        col = np.where(found_a[mid][:, None], mcol[mid] * (tint * light)[:, None], col)   # лента и доски — плоский цвет
        img[yy_, xx_] = np.clip(col, 0, 255).astype(np.uint8)
    del tri_id, wa, wb, HY, HX
    # тонкий контур по перепадам глубины — брёвна читаются чётче
    zf = np.where(hit, zbuf, zbuf[hit].max() * 1.5 if hit.any() else 0).astype(np.float32); del zbuf
    edge = np.zeros(zf.shape, bool)
    edge[:, 1:] |= np.abs(np.diff(zf, axis=1)) > .06
    edge[1:, :] |= np.abs(np.diff(zf, axis=0)) > .06
    del zf
    em = edge & hit
    img[em] = (img[em] * .8).astype(np.uint8)
    im = Image.fromarray(img).resize((width, height), Image.LANCZOS)

    d = ImageDraw.Draw(im)
    if labels:
        font = ImageFont.truetype(str(FONT_B), max(13, width // 70))
        m_ = lambda v: ('%g' % round(v, 1)).replace('.', ',')
        e = info['emax']

        def pt(p):
            q = to_screen(project(np.array([p])))[0]
            return q[0] / ss, q[1] / ss

        def pill(text, xy):
            w = d.textlength(text, font=font); h = font.size
            x, y = xy
            d.rounded_rectangle((x - w / 2 - 9, y - h / 2 - 5, x + w / 2 + 9, y + h / 2 + 5), radius=h, fill=(255, 253, 248), outline=(214, 196, 160))
            d.text((x - w / 2, y - h / 2 - 1), text, font=font, fill=(36, 56, 43))

        zf_ = B / 2 + e + .45 + info['extZ']; xr = A / 2 + e + .45 + info['extX']
        for p1, p2 in (((-A / 2, 0, zf_), (A / 2, 0, zf_)), ((xr, 0, -B / 2), (xr, 0, B / 2))):
            d.line([pt(p1), pt(p2)], fill=(138, 90, 43), width=2)
        pill(m_(A) + ' м', pt((0, 0, zf_)))
        pill(m_(B) + ' м', pt((xr, 0, 0)))
        xh = -A / 2 - e - .35
        lf = info.get('lift', 0)
        d.line([pt((xh, lf, zf_)), pt((xh, top, zf_))], fill=(138, 90, 43), width=2)
        two = int(S['floors']) == 2
        pill((m_(S['H1']) + ' + ' + m_(S['H2']) if two else m_(S['H1'])) + ' м', pt((xh, (top + lf) / 2, zf_)))
        if S.get('staff') and view == 'top':
            sp = S.get('sp', ''); lf_ = info.get('lift', 0); r_, p_, n_ = info['r'], info['p'], info['n']
            if 'c' in sp:
                pill('потолок', pt((-A / 4, r_ + (n_ - 1) * p_ + r_ + lf_ + .05, 0)))
            if 'f' in sp:
                pill('пол', pt((A / 4, (r_ + p_ if not info.get('two') else r_ + info['n1'] * p_) + lf_, 0)))
        elif S['R'] > 0 and not (S.get('staff') and S.get('rt') == 's'):
            pill('фронтон ' + m_(S['R']) + ' м', pt((-A / 2 - e - .2, top + S['R'] * .45, 0)))
        lng = S.get('side') == 'long'
        for f_, c_, w_, y0_, y1_, k_ in (info.get('ops') or ()):
            if k_ == 'door' and view != 'top':
                lf_ = info.get('lift', 0)
                ym_ = (y0_ + y1_) / 2 + lf_
                q_ = (c_, ym_, B / 2 + .3) if f_ == 'z+' else (A / 2 + .3, ym_, c_)
                pill('дверь ' + m_(w_) + ' × ' + m_(S['dh']) + ' м', pt(q_))
        if S['ext'] == 'veranda':
            vw_ = A if lng else B
            pill('веранда ' + m_(S['vl']) + ' × ' + m_(vw_) + ' м',
                 pt((0, top + .35, B / 2 + S['vl'] + .2) if lng else (A / 2 + S['vl'] + .2, top + .35, 0)))
        elif S['ext'] == 'overhang':
            pill('выносы ' + m_(S['ol']) + ' м', pt((0, top + .3, B / 2 + S['ol'] * .6) if lng else (A / 2 + S['ol'] * .6, top + .3, 0)))
    if title:
        tf = ImageFont.truetype(str(FONT_B), max(16, width // 44)); sf = ImageFont.truetype(str(FONT), max(12, width // 80))
        m_ = lambda v: ('%g' % round(v, 1)).replace('.', ',')
        kind = 'Дом' if S['type'] == 'дом' else 'Баня'
        d.text((width * .035, height * .035), f"{kind} {m_(S['L'])} × {m_(S['W'])} м", font=tf, fill=(36, 56, 43))
        sub = f"{'2 этажа' if int(S['floors']) == 2 else '1 этаж'} · бревно {S['d'].replace('-', '–')} см · " + {'чаша': 'рубка в чашу', 'дикий': 'дикий стиль', 'лапа': 'рубка в лапу'}[S['cut']]
        d.text((width * .035, height * .035 + tf.size * 1.35), sub, font=sf, fill=(122, 110, 93))
        if S.get('staff'):
            sp = S.get('sp', '')
            if view == 'top':
                what = [x for c, x in (('f', 'пол'), ('c', 'потолок (наполовину, чтобы был виден пол)')) if c in sp]
                line = 'Вид сверху без крыши: ' + (', '.join(what) if what else 'пол и потолок не считаем')
            else:
                rn = ('односкатная' if S.get('rt') == 's' else 'двускатная') + (' над срубом и верандой' if S.get('rv') else '')
                what = [x for c, x in (('r', f'крыша {rn} — стропила и обрешётка'), ('f', 'пол' + (' и пол веранды' if S.get('vf') else '')), ('c', 'потолок')) if c in sp]
                line = 'Наши работы: ' + (', '.join(what) if what else 'только сруб') + ' · без кровли и утепления'
            d.text((width * .035, height * .035 + tf.size * 1.35 + sf.size * 1.5), line, font=sf, fill=(95, 122, 82))
        brand = 'ГРОМОВ ЛЕС · для сотрудников' if S.get('staff') else 'ГРОМОВ ЛЕС · 3D-модель сруба'
        d.text((width - width * .035 - d.textlength(brand, font=sf), height - height * .035 - sf.size), brand, font=sf, fill=(176, 122, 60))
    out = io.BytesIO(); im.save(out, 'PNG', compress_level=6)
    return out.getvalue()


@lru_cache(maxsize=24)
def _cached(query, width, height, labels, title):
    from urllib.parse import parse_qsl
    return render(from_query(dict(parse_qsl(query))), width, height, labels, title)


def _disk():
    """Папка кэша картинок на диске (переживает перезапуск): DATA_DIR/cache3d."""
    import os
    base = os.getenv('DATA_DIR', '/data' if Path('/data').exists() else str(ROOT.parent / 'data'))
    d = Path(base) / 'cache3d'
    try:
        d.mkdir(parents=True, exist_ok=True)
        return d
    except OSError:
        return None


_VER = None


def _ver():
    global _VER
    if _VER is None:
        import hashlib
        _VER = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:10]
    return _VER


def png(S, width=1200, height=800, labels=True, title=True):
    """PNG по параметрам: кэш в памяти + на диске (КП, PDF и договор с тем же срубом — без повторной отрисовки)."""
    import hashlib
    query = to_query(S)
    key = hashlib.sha1(f'{_ver()}|{query}|{int(width)}|{int(height)}|{bool(labels)}|{bool(title)}'.encode()).hexdigest()
    d = _disk()
    f = d / (key + '.png') if d else None
    if f is not None and f.is_file():
        try:
            return f.read_bytes()
        except OSError:
            pass
    data = _cached(query, int(width), int(height), bool(labels), bool(title))
    if f is not None:
        try:
            tmp = f.with_suffix('.tmp'); tmp.write_bytes(data); tmp.replace(f)
            files = sorted(d.glob('*.png'), key=lambda x: x.stat().st_mtime)
            for old in files[:-250]:     # не больше 250 картинок (~100 МБ)
                old.unlink(missing_ok=True)
        except OSError:
            pass
    return data


DEFAULT_SITE = 'https://xn--b1abhxdlbnp.xn--p1ai'     # громовлес.рф (старый адрес bana-1-timmm.mia0.amvera.tech тоже работает)


def site_url():
    import os
    return (os.getenv('SITE_URL', '').strip().rstrip('/') or DEFAULT_SITE)


def model_url(r):
    """Ссылка «посмотреть свой сруб в 3D» по результату расчёта."""
    return site_url() + '/model?' + to_query(from_result(r))


def pretty_url(url):
    """Ссылка для чтения человеком: громовлес.рф кириллицей вместо xn--… (для текста КП и договора)."""
    try:
        from urllib.parse import urlsplit, urlunsplit
        p = urlsplit(url)
        host = '.'.join(x.encode('ascii').decode('idna') if x.startswith('xn--') else x for x in p.hostname.split('.'))
        return urlunsplit((p.scheme, host + (f':{p.port}' if p.port else ''), p.path, p.query, p.fragment))
    except Exception:
        return url


def staff_from(r, p):
    """Параметры картинки «для нас»: результат расчёта + поля формы КП (части пиломатериалов, крыша, проёмы)."""
    from . import roofcalc
    S = from_result(r)
    g = lambda k: str(p.get(k) or '').strip()
    lp = g('lumber_parts')
    on = {'roof', 'floor', 'ceiling'} if lp in ('', 'all') else set(lp.split(','))
    q = dict(sx='1', sp=''.join(c for c, k in (('r', 'roof'), ('f', 'floor'), ('c', 'ceiling')) if k in on))
    q['rh'] = roofcalc._f(g('roof_ridge'), 0) or S['R'] or roofcalc.DEFAULT_RIDGE
    ro = g('roof_over'); q['ro'] = roofcalc._f(ro, roofcalc.OVERHANG) if ro else roofcalc.OVERHANG
    q['dr'] = {'long': 'l', 'short': 's'}.get(g('door'), '')
    q['rt'] = 's' if g('roof_type') == 'shed' else ''
    q['rv'] = '1' if g('roof_ver') == '1' else ''
    q['vf'] = '1' if g('ver_floor') == '1' else ''
    for k, kk in (('door_w', 'dw'), ('door_h', 'dh'), ('win_w', 'ww'), ('win_h', 'wh')):
        if g(k):
            q[kk] = roofcalc._f(g(k), 0) or ''
    wn = int(roofcalc._f(g('win_n'), 0)) if g('win_n') else 0
    q['w'] = ','.join(g(f'win{i}') if g(f'win{i}') in WIN_CODES else 'lf' for i in range(1, min(wn, 4) + 1))
    q['wn'] = min(wn, 4)
    for k in RC_OWN:
        if g(k):
            q[k] = g(k)
    from urllib.parse import parse_qsl
    for k, v in parse_qsl(g('st_own')):          # свои значения 3D-конструктора (скрытое поле формы КП)
        if k in OWN_KEYS:
            q[k] = v
    full = dict(parse_qsl(to_query(S)))
    full.update({k: ('%g' % v if isinstance(v, float) else v) for k, v in q.items() if v != ''})
    return from_query(full)


def staff_query(S):
    m = lambda x: ('%g' % round(float(x), 2))
    q = dict(sx=1, sp=S.get('sp', ''), rh=m(S['rh']), ro=m(S['ro']), dr=S.get('door', ''), dw=m(S['dw']), dh=m(S['dh']),
             wn=len(S.get('wins') or ()), w=','.join(S.get('wins') or ()), ww=m(S['ww']), wh=m(S['wh']), **(S.get('rc') or {}))
    for k, v in (('rt', 's' if S.get('rt') == 's' else ''), ('rv', '1' if S.get('rv') else ''), ('vf', '1' if S.get('vf') else '')):
        if v:
            q[k] = v
    return to_query(S) + '&' + urlencode(list(q.items()) + own_query(S.get('own')))


@lru_cache(maxsize=16)
def _staff_cached(query, view, width, height):
    from urllib.parse import parse_qsl
    return render(from_query(dict(parse_qsl(query))), width, height, True, True, view)


def staff_png(S, view='out', width=1200, height=800):
    """Картинка «для нас» (только CRM): снаружи с крышей или сверху без крыши."""
    return _staff_cached(staff_query(S), 'top' if view == 'top' else 'out', int(width), int(height))


MESH_GROUPS = ('srub', 'found', 'roof', 'ceiling', 'floor')


def staff_bits(S):
    """Короткая подпись модели «для нас»: размер, этажи, крыша, веранда, дверь, окна."""
    m = lambda v: ('%g' % round(float(v), 2)).replace('.', ',')
    bits = [f"{'Дом' if S['type'] == 'дом' else 'Баня'} {m(max(S['L'], S['W']))} × {m(min(S['L'], S['W']))} м",
            '2 этажа' if int(S['floors']) == 2 else '1 этаж', FIN_NAME.get(S.get('fin', 'b'), 'с лубом')]
    if 'r' in S.get('sp', ''):
        bits.append(('односкатная' if S.get('rt') == 's' else 'двускатная') + (' с верандой' if S.get('rv') else ''))
    if S['ext'] == 'veranda':
        bits.append(f"веранда {m(S['vl'])} м" + (' под тёплую' if S.get('vwarm') else '') + (' с полом' if S.get('vf') else ''))
    if S.get('own'):
        bits.append('свои значения')
    if S.get('door'):
        bits.append(f"дверь {m(S['dw'])} × {m(S['dh'])} м · {'длинная' if S['door'] == 'l' else 'короткая'} стена")
    else:
        bits.append('без двери')
    n = len(S.get('wins') or ())
    bits.append(f"окна {n} шт · {m(S['ww'])} × {m(S['wh'])} м" if n else 'без окон')
    return bits


def staff_mesh(S):
    """Геометрия модели «для нас» для вращаемой 3D в CRM (three.js): те же брёвна, проёмы и доски, что на картинке.
    Двоичный формат: [uint32 длина заголовка][JSON][выравнивание], дальше по группам: позиции int16 (мм),
    нормали int8, цвета uint8 (sRGB), индексы uint32."""
    import json
    import struct
    logs, info = build_logs(S)
    _CTX['wild'] = S['cut'] == 'дикий'; _CTX['rmin'] = info['rmin']
    lift = LIFT if S.get('found', FOUNDATION) else 0
    meshes = [_log_mesh(ln, rs, ax, (c[0], c[1] + lift, c[2]), kd, co, info['dmin'], info['dmax']) for ln, rs, ax, c, kd, co in logs]
    groups = ['srub'] * len(meshes)
    if lift:
        st = [_box_mesh(*x) for x in info['strips']]
        meshes += st; groups += ['found'] * len(st)
    binfo = dict(info, lift=lift)
    bm = _boards(S, binfo, '3d')
    meshes += bm; groups += binfo.get('bgroups', [])
    lens = [ln for ln, *_ in logs] + [0] * (len(meshes) - len(logs) - len(bm)) + binfo.get('blens', [])
    b0 = len(meshes) - len(bm)
    vset = {b0 + j for j in binfo.get('bver', {})}
    vols = [0.0] * b0 + binfo.get('bvols', [])
    sec = lambda k: '×'.join(str(x) for x in own(S, k))
    m_ = lambda v, d=2: (('%.' + str(d) + 'f') % v).rstrip('0').rstrip('.').replace('.', ',')
    LOGN = {'wall': 'Бревно стены', 'crown': 'Первый венец в плоскость', 'gable': 'Бревно фронтона', 'part': 'Бревно перегородки', 'ver': 'Бревно веранды'}
    tags, labels, tag_i, lab_i = [], [], {}, {}

    def idx(store, d, v):
        if v not in d:
            d[v] = len(store); store.append(v)
        return d[v]

    def describe(i, kind, g, P):
        L_ = lens[i]
        if kind == 'found':
            return 'found', 'Ленточный фундамент — только для вида'
        if kind in BOARD_KINDS:
            where = {'floor': 'пола', 'ceiling': 'потолка'}.get(g, '')
            if i in vset:
                g, where = 'vfloor', 'пола веранды'
            if kind == 'rafter':
                return 'rafter', f"Стропило {sec('rsec')} · {m_(L_)} м"
            if kind == 'batten':
                return 'batten', f"Обрешётка {sec('bsec')} · {m_(L_)} м"
            if kind == 'plate':
                return 'plate', f"Обвязка (брус) {sec('tsec')} · {m_(L_)} м"
            if kind == 'post':
                return 'post', f"Стойка каркаса {sec('psec')} · {m_(L_)} м"
            if kind == 'brace':
                return 'brace', f"Раскос {sec('dsec')} · {m_(L_)} м"
            if kind == 'beam':
                return 'beam-' + g, f"Балка {where} {sec('jsec')} · {m_(L_)} м"
            return 'board-' + g, f"Доска {where} {own(S, 'ct') if g == 'ceiling' else own(S, 'ft')} мм · {m_(L_)} м"
        if kind == 'ver' and np.ptp(P[:, 1]) > 1:
            return 'ver', f'Столб веранды · {m_(L_)} м'
        return kind, f'{LOGN.get(kind, "Бревно")} · {m_(L_)} м'

    KCOL = {'found': (200, 193, 179), 'board': (232, 203, 156), 'beam': (214, 176, 122), 'rafter': (222, 186, 134), 'batten': (236, 210, 166),
            'plate': (205, 165, 112), 'post': (214, 176, 122), 'brace': (226, 192, 140)}
    acc = {g: ([], [], [], [], 0) for g in MESH_GROUPS}
    elems, stats = {}, {}
    for mi, ((P, N, U, CAP, tris, tint, seed, kind), g) in enumerate(zip(meshes, groups)):
        if kind in KCOL:
            col = np.tile(np.array(KCOL[kind], float) * (tint if kind != 'found' else 1), (len(P), 1))
        else:
            col = _wood(U, np.maximum(-CAP - 1, 0), seed, tint, S.get('fin', 'b'), fine=False).astype(float)
            col = np.where((CAP > 0)[:, None], np.where((CAP > .9)[:, None], np.array([196, 150, 98.]), np.array([238, 205, 148.])), col)
        # треугольники — против часовой стрелки снаружи (как ждёт three.js)
        t = np.asarray(tris)
        a, b, c = P[t[:, 0]], P[t[:, 1]], P[t[:, 2]]
        gn = np.cross(b - a, c - a); vn = N[t[:, 0]] + N[t[:, 1]] + N[t[:, 2]]
        flip = (gn * vn).sum(1) < 0
        t = t.copy(); t[flip] = t[flip][:, [0, 2, 1]]
        Ps, Ns, Cs, Ts, off = acc[g]
        tg, lb = describe(mi, kind, g, P)
        el = (sum(len(x) for x in Ts), off, idx(tags, tag_i, tg), idx(labels, lab_i, lb))
        elems.setdefault(g, []).append(el)
        stat = stats.setdefault(tg, [0, 0.0, set(), 0.0]); stat[0] += 1; stat[1] += lens[mi]; stat[2].add(round(lens[mi], 2))
        stat[3] += vols[mi] if mi < len(vols) else 0
        Ps.append(P); Ns.append(N); Cs.append(col); Ts.append(t + off)
        acc[g] = (Ps, Ns, Cs, Ts, off + len(P))
    head = {'groups': [], 'A': info['A'], 'B': info['B'], 'top': info['top'] + lift, 'lift': lift,
            'extX': info['extX'], 'extZ': info['extZ'], 'roof_top': binfo.get('roof_top', info['top']) + lift,
            'tags': tags, 'labels': labels, 'dims': _dims(S, info, lift), 'spec': _spec(S, info, stats),
            'bits': ' · '.join(staff_bits(S))}
    bufs = []
    for g in MESH_GROUPS:
        Ps, Ns, Cs, Ts, off = acc[g]
        if not off:
            continue
        P = np.round(np.vstack(Ps) * 1000).astype('<i2'); N = np.round(np.clip(np.vstack(Ns), -1, 1) * 127).astype('i1')
        C = np.clip(np.vstack(Cs), 0, 255).astype('u1'); T = np.vstack(Ts).astype('<u4')
        head['groups'].append({'name': g, 'n': int(off), 'm': int(len(T)), 'el': elems.get(g, [])})
        for arr in (P, N, C, T):
            b = arr.tobytes(); bufs.append(b + b'\0' * (-len(b) % 4))
    hj = json.dumps(head).encode(); hj += b' ' * (-len(hj) % 4)
    return struct.pack('<I', len(hj)) + hj + b''.join(bufs)


def _num(v, d=2):
    s_ = (('%.' + str(d) + 'f') % v).rstrip('0').rstrip('.') if isinstance(v, float) else str(v)
    if '.' not in s_ and len(s_) > 4 and s_.lstrip('-').isdigit():
        s_ = f'{int(s_):,}'.replace(',', ' ')
    return s_.replace('.', ',')


def _dims(S, info, lift):
    """Подписи размеров в 3D: точка и текст (группа — чтобы прятать вместе с крышей)."""
    A, B, top = info['A'], info['B'], info['top'] + lift
    eX, eZ = info['extX'], info['extZ']
    two = int(S['floors']) == 2
    d = [{'t': f"{_num(float(A))} м", 'p': [0, .05, B / 2 + eZ + .9]},
         {'t': f"{_num(float(B))} м", 'p': [A / 2 + eX + .9, .05, 0]},
         {'t': (f"{_num(S['H1'])} + {_num(S['H2'])} м" if two else f"{_num(S['H1'])} м"), 'p': [-A / 2 - .7, (lift + top) / 2, B / 2 + .5]}]
    if 'r' in S.get('sp', ''):
        x0, x1, z0, z1, hr = roof_box(S, A, B)
        if S.get('rt') == 's':
            d.append({'t': f"односкатная · подъём {_num(hr)} м · свес {_num(S['ro'])} м", 'p': [-A / 2 - .4, top + hr + shed_frame(S) + .35, z0], 'g': 'roof'})
        else:
            d.append({'t': f"конёк {_num(hr)} м · свес {_num(S['ro'])} м", 'p': [-A / 2 - .4, top + hr + .35, (z0 + z1) / 2], 'g': 'roof'})
    for f, c, w, y0, y1, k in info.get('ops') or ():
        p = [c, (y0 + y1) / 2 + lift, B / 2 + .35] if f == 'z+' else [c, (y0 + y1) / 2 + lift, -B / 2 - .35] if f == 'z-' else \
            [A / 2 + .35, (y0 + y1) / 2 + lift, c] if f == 'x+' else [-A / 2 - .35, (y0 + y1) / 2 + lift, c]
        d.append({'t': (f"дверь {_num(w)} × {_num(S['dh'])}" if k == 'door' else f"окно {_num(w)} × {_num(S['wh'])}"), 'p': p, 'op': 1})
    if S['ext'] == 'veranda':
        lng = S.get('side') == 'long'
        d.append({'t': f"веранда {_num(S['vl'])} × {_num(float(A if lng else B))} м" + (' · под тёплую' if S.get('vwarm') else ''),
                  'p': [0, lift + .1, B / 2 + S['vl'] / 2] if lng else [A / 2 + S['vl'] / 2, lift + .1, 0]})
    elif S['ext'] == 'overhang':
        d.append({'t': f"выносы {_num(S['ol'])} м", 'p': [0, top + .3, B / 2 + S['ol'] / 2] if S.get('side') == 'long' else [A / 2 + S['ol'] / 2, top + .3, 0]})
    return d


def _spec(S, info, stats):
    """Панель «Что считаем»: те же цифры, что в блоке «Крыша и пиломатериалы» КП, плюс счёт деталей по модели."""
    from . import roofcalc
    A, B = info['A'], info['B']
    sp = S.get('sp', '')
    rub = lambda v: _num(int(round(v))) + ' ₽'

    def cnt(tag, unit='шт'):
        st = stats.get(tag)
        if not st:
            return None
        n, tot, ls = st[:3]
        each = (' × ' + _num(next(iter(ls))) + ' м') if len(ls) == 1 else ''
        if unit == 'рядов':
            unit = 'ряд' if n % 10 == 1 and n % 100 != 11 else 'ряда' if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 'рядов'
        return f'{n} {unit}{each} · {_num(tot, 1)} п.м'

    sec = []
    rows = [{'t': 'Размер', 'v': f"{_num(float(A))} × {_num(float(B))} м · {'2 этажа' if int(S['floors']) == 2 else '1 этаж'}"},
            {'t': 'Площадь по осям', 'v': f'{_num(A * B, 1)} м²'},
            {'t': 'Венцов по высоте', 'v': str(info['n'])}]
    logs_n = sum(stats.get(t, [0, 0])[0] for t in ('wall', 'crown', 'gable', 'part', 'ver'))
    logs_m = sum(stats.get(t, [0, 0.0])[1] for t in ('wall', 'crown', 'gable', 'part', 'ver'))
    rows.append({'t': 'Брёвен в модели', 'v': f'{logs_n} шт · {_num(logs_m, 1)} п.м', 'hl': ['wall', 'crown', 'gable', 'part', 'ver']})
    if stats.get('gable'):
        rows.append({'t': 'Фронтоны', 'v': cnt('gable'), 'hl': ['gable']})
    if stats.get('part'):
        rows.append({'t': 'Перегородки', 'v': cnt('part'), 'hl': ['part']})
    if stats.get('ver'):
        rows.append({'t': 'Веранда / выносы', 'v': cnt('ver'), 'hl': ['ver']})
    sec.append({'h': 'Сруб', 'rows': rows})
    ops = info.get('ops') or []
    rows = []
    dr = [o for o in ops if o[5] == 'door']
    if dr:
        rows.append({'t': 'Дверь', 'v': f"{_num(dr[0][2])} × {_num(S['dh'])} м · {'длинная' if S['door'] == 'l' else 'короткая'} стена"})
    wn = [o for o in ops if o[5] == 'win']
    if S.get('wins'):
        v = f"{len(wn)} шт · {_num(S['ww'])} × {_num(S['wh'])} м"
        if len(wn) < len(S['wins']):
            v += f' · не поместилось: {len(S["wins"]) - len(wn)}'
        rows.append({'t': 'Окна', 'v': v})
    if rows:
        sec.append({'h': 'Проёмы (только отверстия)', 'rows': rows})
    p = {'roof_ridge': str(S.get('rh', '')), 'roof_over': str(S.get('ro', '')),
         'lumber_parts': ','.join(k for c, k in (('r', 'roof'), ('f', 'floor'), ('c', 'ceiling')) if c in sp) or 'none'}
    p.update(S.get('rc') or {})
    if S['ext'] == 'veranda':
        p.update(extension_mode='veranda', veranda_length=str(S['vl']), extension_side=S.get('side', 'short'),
                 roof_ver='1' if S.get('rv') else '0', ver_floor='1' if S.get('vf') else '')
    p['roof_type'] = 'shed' if S.get('rt') == 's' else 'gable'
    R = roofcalc.calc(S['L'], S['W'], int(S['floors']), S['R'], p)
    rows = [{'t': 'Площадь', 'v': (f"{_num(R['area'])} м² (своя)" if R['area_own'] else
                                   (f"{_num(R['slope'])} × {_num(R['length'])} = {_num(R['area'])} м²" if R['shed'] else
                                    f"2 × {_num(R['slope'])} × {_num(R['length'])} = {_num(R['area'])} м²"))},
            {'t': 'Подъём / свес' if R['shed'] else 'Конёк / свес', 'v': f"{_num(R['rise'])} м / {_num(R['over'])} м"},
            {'t': 'Кровельные работы', 'v': (rub(R['roof_cost']) + ' (своя сумма)') if R['roof_own'] else f"{_num(R['area'])} м² × {_num(R['rate'])} ₽ = {rub(R['roof_cost'])}", 'b': 1}]
    if 'r' in sp:
        rows += [{'t': 'Стропила ' + '×'.join(map(str, own(S, 'rsec'))), 'v': cnt('rafter'), 'hl': ['rafter']},
                 {'t': 'Обрешётка ' + '×'.join(map(str, own(S, 'bsec'))), 'v': cnt('batten', 'рядов'), 'hl': ['batten']}]
        if stats.get('plate'):
            fs = lambda k: '×'.join(map(str, own(S, k)))
            rows += [x for x in ({'t': 'Каркас: обвязка ' + fs('tsec'), 'v': cnt('plate'), 'hl': ['plate']},
                                 {'t': 'Каркас: стойки ' + fs('psec'), 'v': cnt('post'), 'hl': ['post']},
                                 {'t': 'Каркас: раскосы ' + fs('dsec'), 'v': cnt('brace'), 'hl': ['brace']}) if stats.get(x['hl'][0])]
            if S['R'] > 0:
                rows.append({'t': 'Рубленые фронтоны', 'v': 'в 3D не рисуем — вместо них каркас; в КП по таблице'})
    if R['cover']:
        rows.insert(0, {'t': 'Над чем', 'v': R['cover'] + f" · {_num(R['roof_L'])} × {_num(R['roof_W'])} м"})
    sec.append({'h': 'Крыша · ' + R['type_name'], 'rows': rows, 'g': 'roof'})
    for g, h in (('floor', 'Пол'), ('ceiling', 'Потолок')):
        if (g[0] if g == 'floor' else 'c') not in sp:
            continue
        rows = [{'t': 'Балки ' + '×'.join(map(str, own(S, 'jsec'))), 'v': cnt('beam-' + g), 'hl': ['beam-' + g]},
                {'t': f"Доска {own(S, 'ft') if g == 'floor' else own(S, 'ct')} мм", 'v': cnt('board-' + g), 'hl': ['board-' + g]}]
        if g == 'floor' and stats.get('board-vfloor'):
            rows += [{'t': 'Веранда: балки', 'v': cnt('beam-vfloor'), 'hl': ['beam-vfloor']},
                     {'t': f"Веранда: доска {own(S, 'ft')} мм", 'v': cnt('board-vfloor'), 'hl': ['board-vfloor']}]
        sec.append({'h': h, 'rows': [x for x in rows if x['v']], 'g': g})
    rows = [{'t': {'крыша': 'Крыша', 'пол': 'Пол', 'потолок': 'Потолок'}[x['name']], 'v': f"{_num(x['m3'])} м³" + (' (своё)' if x['own'] else ''),
             'hl': {'roof': ['rafter', 'batten', 'plate', 'post', 'brace'], 'floor': ['beam-floor', 'board-floor', 'beam-vfloor', 'board-vfloor'], 'ceiling': ['beam-ceiling', 'board-ceiling']}[x['key']]}
            for x in R['groups'] if x['on']]
    vol = lambda *tags: sum(stats.get(t, [0, 0, 0, 0.0])[3] for t in tags)
    mv = [(n_, vol(*t_)) for n_, t_ in (('крыша', ('rafter', 'batten', 'plate', 'post', 'brace')), ('пол', ('beam-floor', 'board-floor', 'beam-vfloor', 'board-vfloor')),
                                         ('потолок', ('beam-ceiling', 'board-ceiling'))) if vol(*t_)]
    if mv:
        rows.append({'t': 'По деталям модели', 'v': ' · '.join(f'{n_} {_num(v_)}' for n_, v_ in mv) + f' = {_num(sum(v_ for _, v_ in mv))} м³ (для сверки, в сумму не входит)'})
    rows.append({'t': 'Итого', 'v': f"{_num(R['m3'])} м³ ({R['m3_src']}) × {_num(R['lumber_price'])} ₽ = {rub(R['lumber_cost'])}"
                 + (' · своя сумма' if R['lumber_own'] else ''), 'b': 1})
    sec.append({'h': 'Пиломатериалы', 'rows': rows})
    return {'sections': sec, 'note': 'Те же цифры, что в блоке «Крыша и пиломатериалы» в КП. Нажмите строку — детали подсветятся на модели.'}


@lru_cache(maxsize=8)
def _mesh_cached(query):
    from urllib.parse import parse_qsl
    return staff_mesh(from_query(dict(parse_qsl(query))))


def staff_mesh_bytes(S):
    return _mesh_cached(staff_query(S))


@lru_cache(maxsize=24)
def _mesh_gz(query):
    import gzip
    return gzip.compress(_mesh_cached(query), 6, mtime=0)


def staff_mesh_gz(S):
    """Та же геометрия, сжатая один раз (~0,9 МБ → ~0,2 МБ) — повторные открытия без пересжатия."""
    return _mesh_gz(staff_query(S))


def result_png(r, width=1200, height=800):
    """PNG 3D-модели по результату расчёта (одна и та же картинка для бота, PDF и CRM — из кэша)."""
    return png(from_result(r), width, height)
