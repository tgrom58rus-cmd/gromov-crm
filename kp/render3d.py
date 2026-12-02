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
    S['part'] = g('p') if g('p') in ('1', '2') else 'none'
    S['part2'] = 'none' if g('p2') == 'n' else 'same'
    S['ext'] = {'v': 'veranda', 'o': 'overhang'}.get(g('e'), 'none')
    S['vl'] = _f(g('vl'), 2, .5, 6); S['vw'] = _f(g('vw'), 4, .5, 16); S['ol'] = _f(g('ol'), 2, .5, 12)
    S['side'] = 'long' if g('vs') == 'l' else 'short'     # веранда / выносы: по короткой (торец) или по длинной стене
    return S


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
                side='long' if g('extension_side') == 'long' else 'short')


def to_query(S):
    m = lambda x: ('%g' % round(float(x), 2))
    q = dict(t='d' if S['type'] == 'дом' else 'b', L=m(S['L']), W=m(S['W']), f=int(S['floors']), h=m(S['H1']))
    if int(S['floors']) == 2:
        q['h2'] = m(S['H2'])
    q['r'] = m(S['R']); q['d'] = S['d']; q['c'] = CUT_CODE.get(S['cut'], 'ch')
    if S['flat']:
        q['fc'] = 1
    if S['part'] in ('1', '2'):
        q['p'] = S['part']
        if int(S['floors']) == 2 and S['part2'] == 'none':
            q['p2'] = 'n'
    if S['ext'] == 'veranda':
        q.update(e='v', vl=m(S['vl']))   # ширина веранды = длина выбранной стены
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
    out = []

    def add(length, rs, axis, x, y, z, kind='wall', course=0):
        if length > .05:
            out.append((length, rs, axis, (x, y, z), kind, course))

    for z in (-B / 2, B / 2):
        for i in range(n):
            x0, x1 = -A / 2 - end_len(i, 0, 0), A / 2 + end_len(i, 1, 0)
            if oh and not lng and i == n - 1:
                x1 = A / 2 + max(e, ol)
            if full and not lng and i in (0, n - 1):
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
            if full and lng and i in (0, n - 1):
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
    if S['R'] > 0:
        m = max(1, round(S['R'] / p))
        for x in (-A / 2, A / 2):
            for k in range(1, m + 1):
                hw = B / 2 * (1 - (k - .5) * p / S['R'])
                if hw < .2:
                    break
                add(2 * hw + .15, 1, 'z', x, yS(n - 1 + k), 0, 'gable', n + k)
        if oh and not lng:   # конёк — одно бревно сверху фронтонов, только вместе с выносами по торцу
            x0 = -A / 2 - emax - .3; x1 = A / 2 + max(e, ol) + .1
            add(x1 - x0, .95, 'x', (x0 + x1) / 2, yS(n - 1) + S['R'] + r * .1, 0, 'gable', 99)
    if ver and lng:      # веранда у длинной стены: боковые брёвна — продолжение торцевых стен, лицевое — вдоль X
        zf = B / 2 + vl
        if not full:
            for x in (-vw / 2, vw / 2):
                for i in (0, n - 1):
                    o = rel if i == n - 1 else e
                    add(vl + o + r, 1, 'z', x, yS(i), B / 2 - r + (vl + o + r) / 2, 'ver', i)
        for i in (0, n - 1):
            add(vw + 2 * (rel if i == n - 1 else e), 1, 'x', 0, yL(i), zf, 'ver', i)
        for x in (-vw / 2, vw / 2):
            add(yL(n - 1), .9, 'y', x, yL(n - 1) / 2, zf, 'ver', 0)
    elif ver:
        xf = A / 2 + vl
        if not full:
            for z in (-vw / 2, vw / 2):
                for i in (0, n - 1):   # верхние брёвна веранды — тоже выпуск под стропила
                    o = rel if i == n - 1 else e
                    add(vl + o + r, 1, 'x', A / 2 - r + (vl + o + r) / 2, yL(i), z, 'ver', i)
        for i in (0, n - 1):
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
    info = dict(A=A, B=B, top=top, emax=emax, extX=extX, extZ=extZ, r=r, dmin=dmin, dmax=dmax, rmin=p * .58, strips=strips)
    return out, info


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
    CAP = np.zeros(len(V))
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


def render(S, width=1200, height=800, labels=True, title=True):
    logs, info = build_logs(S)
    _CTX['wild'] = S['cut'] == 'дикий'; _CTX['rmin'] = info['rmin']
    lift = LIFT if S.get('found', FOUNDATION) else 0
    meshes = [_log_mesh(ln, rs, ax, (c[0], c[1] + lift, c[2]), kd, co, info['dmin'], info['dmax']) for ln, rs, ax, c, kd, co in logs]
    if lift:
        meshes += [_box_mesh(*st) for st in info['strips']]
        info = dict(info, top=info['top'] + lift, lift=lift)
    ss = 1.6   # суперсэмплинг: сглаживание краёв
    W_, H_ = int(width * ss), int(height * ss)
    # камера: тот же ракурс, что у живой модели
    center = np.array([info['extX'] / 2, info['top'] * .42, info['extZ'] / 2])
    vdir = _normalize(np.array([1, .62, 1.25]))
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
    top_pad = .16 if title else .07
    sc = min(W_ * .86 / (mx[0] - mn[0]), H_ * (1 - top_pad - .1) / (mx[1] - mn[1]))
    ox = W_ / 2 - (mn[0] + mx[0]) / 2 * sc
    oy = H_ * (top_pad + (1 - top_pad - .06)) / 2 + (mn[1] + mx[1]) / 2 * sc
    to_screen = lambda q: np.stack([ox + q[..., 0] * sc, oy - q[..., 1] * sc, q[..., 2]], -1)

    sun = _normalize(np.array([9, 16, 7.]))
    fill = _normalize(np.array([-10, 6, -8.]))
    # все видимые треугольники сцены — одним массивом
    TQ, TN, TU, TC, TM = [], [], [], [], []
    tints, seeds = [], []
    for mi, (P, N, U, CAP, tris, tint, seed, kind) in enumerate(meshes):
        tints.append(tint); seeds.append(seed)
        Q = to_screen(project(P))
        T = tris[((N @ (-vdir)) > -.02)[tris].any(1)]       # отсечь задние грани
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
    side = np.array([232, 176, 102], np.float32)
    found_a = np.array([m[7] == 'found' for m in meshes])
    concrete = np.array([200, 193, 179], np.float32)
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
        grain = 1 + .055 * np.sin(u * math.tau * 9 + seed) + .035 * np.sin(u * math.tau * 23 + seed * 2.3) + .02 * np.sin(u * math.tau * 51 + seed)
        col = side[None] * (grain * tint)[:, None]
        rad = np.clip(cr - .0001, 0, 1)
        rings = 1 - .11 * (np.sin(rad * 48 + seed) > .55) - .05 * np.sin(rad * 17 + seed)
        capcol = np.where((rad > .9)[:, None], np.array([150, 102, 56], np.float32)[None], np.array([238, 205, 148], np.float32)[None] * rings[:, None])
        col = np.where((cr > 0)[:, None], capcol, col) * light[:, None]
        gray = col.mean(1, keepdims=True); col = gray + (col - gray) * 1.12   # тёплая сосна, как на фото
        col = np.where(found_a[mid][:, None], concrete[None] * light[:, None], col)   # бетонная лента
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
        if S['R'] > 0:
            pill('фронтон ' + m_(S['R']) + ' м', pt((-A / 2 - e - .2, top + S['R'] * .45, 0)))
        lng = S.get('side') == 'long'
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
        brand = 'ГРОМОВ ЛЕС · 3D-модель сруба'
        d.text((width - width * .035 - d.textlength(brand, font=sf), height - height * .035 - sf.size), brand, font=sf, fill=(176, 122, 60))
    out = io.BytesIO(); im.save(out, 'PNG', compress_level=6)
    return out.getvalue()


@lru_cache(maxsize=24)
def _cached(query, width, height, labels, title):
    from urllib.parse import parse_qsl
    return render(from_query(dict(parse_qsl(query))), width, height, labels, title)


def png(S, width=1200, height=800, labels=True, title=True):
    """PNG по параметрам (кэш по ссылке модели)."""
    return _cached(to_query(S), int(width), int(height), bool(labels), bool(title))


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


def result_png(r, width=1200, height=800):
    """PNG 3D-модели по результату расчёта (одна и та же картинка для бота, PDF и CRM — из кэша)."""
    return png(from_result(r), width, height)
