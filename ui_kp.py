"""Страницы «КП»: калькулятор для сотрудников и готовое КП."""
import json
from html import escape as e

import db
from kp.delivery import CITIES
from ui import max_button, page

DEFAULTS = {'project_type': 'баня', 'floors': '1', 'length': '6', 'width': '4', 'height': '2.5', 'height2': '2.2', 'ridge': '2',
            'diameter': '20-25', 'cut_style': 'чаша', 'partitions': 'no', 'partition_length': '', 'partitions2': 'same',
            'extension_mode': 'none', 'extension_side': 'short', 'veranda_length': '', 'veranda_width': '', 'overhang_length': '', 'flat_crown': '',
            'delivery_mode': 'pickup', 'city': '', 'distance': '',
            'door': 'short', 'door_w': '', 'door_h': '', 'win_n': '1', 'win1': 'lf', 'win2': 'lb', 'win3': 'sf', 'win4': 'sb', 'win_w': '', 'win_h': '',
            'roof_type': 'gable', 'roof_ver': '1', 'ver_floor': ''}
WIN_OPTS = (('lf', 'Длинная стена, лицевая'), ('lb', 'Длинная стена, задняя'), ('sf', 'Короткая стена, лицевая'), ('sb', 'Короткая стена, задняя'))


def _radio(name, value, options, cls='seg'):
    return f'<div class="{cls}">' + ''.join(
        f'<label><input type="radio" name="{name}" value="{v}"{" checked" if str(value) == v else ""}><span>{e(t)}</span></label>'
        for v, t in options) + '</div>'


def _num(name, value, label, step='0.1', ph=''):
    return (f'<label>{e(label)}<input name="{name}" value="{e(str(value or ""))}" inputmode="decimal" '
            f'placeholder="{e(ph)}" autocomplete="off"></label>')


def kp_page(p, me, csrf, client=None, items=None, note='', recent=(), **kw):
    p = {**DEFAULTS, **{k: v for k, v in (p or {}).items() if v not in (None,)}}
    cities = ''.join(f'<option value="{e(c)}"{" selected" if c == p.get("city") else ""}>{e(c)} · {km} км</option>'
                     for c, km in sorted(CITIES.items(), key=lambda x: x[1]))
    if client:
        who = (f'<input type="hidden" name="client_mode" value="existing"><input type="hidden" name="client_id" value="{client["id"]}">'
               f'<div class="client-pick"><b>{e(client["name"])}</b> <span class="muted">{e(client["phone"] or "")}</span>'
               f' · <a href="/kp">другой клиент</a></div>'
               '<label class="check-row"><input type="checkbox" name="to_quote_stage" checked> Перевести клиента в этап «КП отправлено»</label>')
        name_val = client['name']
    else:
        who = ('<div class="seg" id="client-mode"><label><input type="radio" name="client_mode" value="new" checked><span>Новый клиент в CRM</span></label>'
               '<label><input type="radio" name="client_mode" value="none"><span>Только КП, без карточки</span></label></div>'
               '<div class="fields" id="new-client"><label>Телефон<input name="client_phone" inputmode="tel" maxlength="30" placeholder="+7…"></label>'
               '<label>Источник<select name="source">' + ''.join(f'<option value="{k}">{e(v)}</option>' for k, v in db.SOURCES.items() if k not in ('site', 'telegram', 'max'))
               + '</select></label></div>')
        name_val = ''
    init = json.dumps({'items': items or []}, ensure_ascii=False).replace('</', '<\\/')
    rec = ''.join(f'<li><a href="/kp/{q["id"]}">№ GL-{e(q["number"])}</a> · {db.rub(q["total"])} · {e(q["client_name"] or "без карточки")}'
                  f' <span class="muted">{e(db.fmt_dt(q["created"]))}</span></li>' for q in recent)
    body = f'''<div class="toolbar"><h1>КП для клиента</h1></div>
<p class="hint">Те же цены и формулы, что в калькуляторе на сайте. После расчёта суммы можно поправить, убрать позиции, добавить свои строки или скидку.</p>
<form method="post" action="/kp/make" id="kp-form" class="kp"><input type="hidden" name="csrf" value="{csrf}">
<div class="grid2">
<div>
<section class="panel"><header class="ph"><h2>Клиент</h2></header><div class="pb">{who}
<div class="fields"><label class="full">Имя в КП (обращение)<input name="client_name" value="{e(name_val)}" maxlength="60" placeholder="Например, Иван"></label></div></div></section>

<section class="panel"><header class="ph"><h2>Сруб</h2></header><div class="pb">
{_radio('project_type', p['project_type'], [('баня', 'Баня'), ('дом', 'Дом')])}
{_radio('floors', p['floors'], [('1', '1 этаж'), ('2', '2 этажа')])}
<div class="fields">{_num('length', p['length'], 'Длина, м')}{_num('width', p['width'], 'Ширина, м')}
{_num('height', p['height'], 'Высота стен 1 этажа, м')}<div class="if-2fl">{_num('height2', p['height2'], 'Высота стен 2 этажа, м')}</div>
{_num('ridge', p['ridge'], 'Рубленые фронтоны, м (0 — без)')}
<label>Бревно<select name="diameter"><option value="20-25"{" selected" if p["diameter"] == "20-25" else ""}>20–25 см</option><option value="25-32"{" selected" if p["diameter"] == "25-32" else ""}>25–32 см</option></select></label>
<label>Рубка<select name="cut_style">{''.join(f'<option value="{v}"{" selected" if p["cut_style"] == v else ""}>{t}</option>' for v, t in (("чаша", "В чашу"), ("дикий", "Дикий стиль"), ("лапа", "В лапу")))}</select></label>
<label class="check-row"><input type="checkbox" name="flat_crown" value="1"{" checked" if p["flat_crown"] else ""}> Первый венец в плоскость</label></div></div></section>

<section class="panel"><header class="ph"><h2>Перегородки и веранда</h2></header><div class="pb">
{_radio('partitions', p['partitions'], [('no', 'Без перегородок'), ('1', '1 перегородка'), ('2', '2 перегородки'), ('custom', 'Своя длина')])}
<div class="fields"><div class="if-pcustom">{_num('partition_length', p['partition_length'], 'Общая длина перегородок, м')}</div>
<div class="if-p2 full">{_radio('partitions2', p['partitions2'], [('same', '2 этаж: такие же'), ('none', '2 этаж: без перегородок')])}</div></div>
{_radio('extension_mode', p['extension_mode'], [('none', 'Без веранды'), ('veranda', 'Веранда'), ('overhang', 'Только выносы')])}
<div class="if-side full">{_radio('extension_side', p.get('extension_side') or 'short', [('short', 'Во всю короткую стену'), ('long', 'Во всю длинную стену')])}</div>
<div class="fields"><div class="if-ver">{_num('veranda_length', p['veranda_length'], 'Длина веранды, м')}</div>
<div class="if-ovh">{_num('overhang_length', p['overhang_length'], 'Длина выносов (каждого бревна), м')}</div></div></div></section>

<section class="panel"><header class="ph"><h2>Доставка</h2></header><div class="pb">
{_radio('delivery_mode', p['delivery_mode'], [('pickup', 'Самовывоз'), ('city', 'Город из списка'), ('manual', 'Указать км')])}
<div class="fields"><div class="if-city full"><label>Город<select name="city"><option value="">— выберите —</option>{cities}</select></label></div>
<div class="if-km">{_num('distance', p['distance'], 'Расстояние от Никольска, км', '1')}</div></div></div></section>
</div>

<div class="sticky-col">
<section class="panel kp-3d"><header class="ph"><h2>3D-модель</h2><a class="muted small" id="kp-open" href="#" target="_blank" rel="noopener">открыть ↗</a></header><div class="pb">
<div class="kp-3d-img"><img id="kp-model" alt="3D-модель сруба" hidden><span id="kp-model-wait" class="muted">Модель появится после расчёта…</span></div>
<label class="note-l">Ссылка на модель — клиент увидит только свой сруб, без цен
<div class="kp-link"><input id="kp-link" readonly value="" onclick="this.select()"><button type="button" class="btn" id="kp-copy" data-copy="">Копировать</button></div></label>
</div></section>
{staff_3d_html(p)}
<section class="panel"><header class="ph"><h2>Позиции КП</h2></header><div class="pb">
<div id="kp-error" class="err" hidden></div>
<table class="items" id="items"><tbody></tbody></table>
<div class="row"><button type="button" class="chip" id="add-row">+ Своя строка</button><button type="button" class="chip" id="add-discount">− Скидка</button>
<button type="button" class="chip" id="recalc" title="Вернуть суммы по формулам">↺ Пересчитать по формулам</button></div>
<div class="kp-total"><span>Итого в КП</span><b id="total">—</b></div>
<label class="note-l">Комментарий в КП (увидит клиент)<textarea name="note" rows="3" maxlength="600" placeholder="Например: цена с учётом скидки при предоплате до 15 декабря">{e(note)}</textarea></label>
<button class="btn primary wide" id="make">Сформировать КП (PDF)</button>
<p class="muted small">КП сохранится{" в карточке клиента" if client else ""} — его можно скачать снова или сделать копию с правками.</p></div></section>
<section class="panel kp-roof"><header class="ph"><h2>Крыша и пиломатериалы</h2><span class="muted small">расчёт для нас — клиент его не видит</span></header><div class="pb">
<div class="rb"><div class="rb-h"><b>Кровельные работы · <span id="roof-tname">{'односкатная' if p.get('roof_type') == 'shed' else 'двускатная'}</span> крыша</b><b class="num" id="roof-sum">—</b></div>
{_radio('roof_type', p.get('roof_type') or 'gable', [('gable', 'Двускатная'), ('shed', 'Односкатная')])}
<div class="if-ver">{_radio('roof_ver', p.get('roof_ver') or '1', [('1', 'Крыша с верандой — одна общая'), ('0', 'Только на срубе')])}</div>
<div class="fields">{_num('roof_ridge', p.get('roof_ridge', ''), 'Высота конька над стенами (односкатная — подъём), м', '0.1', 'как фронтоны или 1,5')}</div>
<div id="roof-r" class="rb-calc muted small">Появится после расчёта…</div>
<div id="own-roof" class="fields own"{'' if any(p.get(k) for k in ('roof_over', 'roof_rate', 'roof_area', 'roof_sum')) else ' hidden'}>
{_num('roof_over', p.get('roof_over', ''), 'Свес крыши, м', '0.1', '0,5')}{_num('roof_rate', p.get('roof_rate', ''), 'Цена работ, ₽/м²', '50', '1800')}
{_num('roof_area', p.get('roof_area', ''), 'Своя площадь крыши, м²', '0.1', 'по расчёту')}{_num('roof_sum', p.get('roof_sum', ''), 'Своя сумма, ₽', '100', 'по расчёту')}</div>
<div class="row"><button type="button" class="chip" data-toggle="own-roof">✎ Свои значения</button><button type="button" class="chip" id="add-roof">+ Кровельные работы в КП</button></div></div>
<div class="rb"><div class="rb-h"><b>Пиломатериалы · крыша, пол, потолок</b><b class="num" id="lumber-sum">—</b></div>
{lumber_parts_html(p.get('lumber_parts', ''))}
<div class="if-ver"><label class="check-row"><input type="checkbox" name="ver_floor" value="1"{' checked' if p.get('ver_floor') else ''}> Пол на веранде (балки и доска 40 мм)</label></div>
<div id="roof-l" class="rb-calc muted small">Появится после расчёта…</div>
<div id="own-lumber" class="fields own"{'' if any(p.get(k) for k in ('lumber_m3', 'lumber_price', 'lumber_sum', 'lumber_m3_roof', 'lumber_m3_floor', 'lumber_m3_ceiling')) else ' hidden'}>
{_num('lumber_m3_roof', p.get('lumber_m3_roof', ''), 'Крыша, м³', '0.01', 'по таблице')}{_num('lumber_m3_floor', p.get('lumber_m3_floor', ''), 'Пол, м³', '0.01', 'по таблице')}
{_num('lumber_m3_ceiling', p.get('lumber_m3_ceiling', ''), 'Потолок, м³', '0.01', 'по таблице')}{_num('lumber_m3', p.get('lumber_m3', ''), 'Свой общий объём, м³', '0.01', 'сумма частей')}
{_num('lumber_price', p.get('lumber_price', ''), 'Цена, ₽/м³', '500', '17500')}{_num('lumber_sum', p.get('lumber_sum', ''), 'Своя сумма, ₽', '100', 'по расчёту')}</div>
<div class="row"><button type="button" class="chip" data-toggle="own-lumber">✎ Свои значения</button><button type="button" class="chip" id="add-lumber">+ Пиломатериалы в КП</button></div></div>
<p class="muted small">«В КП» добавляет строку в позиции (клиент увидит только название и сумму); при изменении размеров или своих значений сумма обновится. Пустое поле — по расчёту. Веранда входит в крышу, если выбрано «Крыша с верандой» (тот же тип и уклон, одна общая крыша); выносы в крышу не входят.</p>
</div></section>
{f'<section class="panel"><header class="ph"><h2>Последние КП</h2></header><div class="pb"><ul class="plain">{rec}</ul></div></section>' if rec else ''}
</div></div></form>
<script id="kp-init" type="application/json">{init}</script>'''
    return page('КП', body, active='kp', csrf=csrf, user=me, **kw)


def staff_3d_html(p):
    """3D «для нас»: крыша, пол, потолок (по галочкам пиломатериалов) и проёмы. Клиенту не уходит — ни в PDF, ни в договор."""
    def sel(i):
        cur = p.get(f'win{i}') or DEFAULTS[f'win{i}']
        opts = ''.join(f'<option value="{v}"{" selected" if v == cur else ""}>{t}</option>' for v, t in WIN_OPTS)
        return f'<div class="if-w{i}"><label>Окно {i}<select name="win{i}">{opts}</select></label></div>'
    return f'''<section class="panel kp-staff3d"><header class="ph"><h2>3D для нас</h2><a class="btn sm" id="kp-st-open" href="#" target="_blank" rel="noopener" hidden>⤢ На весь экран</a></header><div class="pb">
<p class="muted small" style="margin-top:0">Клиент не видит. Крутите мышью или пальцем, наведите на деталь — её размер; «Расчёт» — стропила, обрешётка, доски, м³ и суммы.</p>
<div class="kp-3d-frame"><iframe id="kp-st-frame" title="3D для нас" loading="lazy"></iframe><span id="kp-st-wait" class="muted">Появится после расчёта…</span></div>
<p class="muted small">Крыша — стропила и обрешётка, пол и потолок — балки и доски: показываем то, что отмечено в «Пиломатериалах» ниже. Без кровли, металла и утепления. Дверь и окна — только проёмы.</p>
<b class="small">Дверной проём</b>
{_radio('door', p.get('door', 'short'), [('', 'Без проёма'), ('short', 'На короткой стене'), ('long', 'На длинной стене')])}
<div class="fields if-door">{_num('door_w', p.get('door_w', ''), 'Ширина проёма, м', '0.05', '0,8')}{_num('door_h', p.get('door_h', ''), 'Высота проёма, м', '0.05', '1,8')}</div>
<b class="small">Окна</b>
{_radio('win_n', str(p.get('win_n', '1')), [('0', 'Без окон'), ('1', '1'), ('2', '2'), ('3', '3'), ('4', '4')])}
<div class="fields">{''.join(sel(i) for i in range(1, 5))}
<div class="if-w1">{_num('win_w', p.get('win_w', ''), 'Ширина окна, м', '0.05', '0,5')}</div><div class="if-w1">{_num('win_h', p.get('win_h', ''), 'Высота окна, м', '0.05', '0,4')}</div></div>
<p class="muted small">Дверь — по центру стены (если на стене примыкание перегородки — посередине ближайшей комнаты); лицевая стена — та, что видна на картинке, там же веранда. Окна — равномерно, мимо двери и перегородок.</p>
</div></section>'''


def staff_3d_page(S, embed=False):
    """Вращаемая 3D «для нас» (three.js): детали по наведению, размеры, расчёт крыши и пиломатериалов с подсветкой.
    embed — встроенная в форму КП (компактно, расчёт по кнопке). Только для сотрудников (за входом в CRM)."""
    m = lambda v: ('%g' % round(float(v), 2)).replace('.', ',')
    kind = 'Дом' if S['type'] == 'дом' else 'Баня'
    bits = [f"{kind} {m(S['L'])} × {m(S['W'])} м", '2 этажа' if int(S['floors']) == 2 else '1 этаж']
    if S.get('door'):
        bits.append(f"дверь {m(S['dw'])} × {m(S['dh'])} м")
    if S.get('wins'):
        bits.append(f"окна {len(S['wins'])} шт")
    chips = ''.join(f'<button type="button" class="c" data-g="{g}" hidden>{t}</button>'
                    for g, t in (('roof', 'Крыша'), ('ceiling', 'Потолок'), ('floor', 'Пол'), ('found', 'Фундамент')))
    views = ''.join(f'<button type="button" class="c v{" on" if k == "out" else ""}" data-view="{k}">{t}</button>'
                    for k, t in (('out', 'Снаружи'), ('top', 'Сверху'), ('front', 'Длинная стена'), ('side', 'Короткая стена'), ('back', 'Сзади')))
    extra = ('<button type="button" class="c t" data-t="see">Стены насквозь</button><button type="button" class="c t on" data-t="dims">Размеры</button>'
             f'<button type="button" class="c t{"" if embed else " on"}" data-t="spec">Расчёт</button>'
             + ('<button type="button" class="c t" data-t="full">⤢ На весь экран</button>' if embed else ''))
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex,nofollow">
<meta name="theme-color" content="#24382b"><title>3D для нас · {e(bits[0])} · Громов Лес CRM</title>
<style>
[hidden]{{display:none!important}}
html,body{{margin:0;height:100%;font:14px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#24382b;background:#f3ecdf}}
body{{display:flex;flex-direction:column;-webkit-user-select:none;user-select:none}}
.bar{{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;padding:9px 14px;background:#24382b;color:#f3ecdf}}
.bar b{{font-size:16px}} .bar span{{opacity:.82;font-size:13px}}
.tools{{display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px;background:#efe6d4;border-bottom:1px solid #dccfb6}}
.c{{font:inherit;font-size:13px;padding:6px 11px;border-radius:999px;border:1px solid #cdbd9c;background:#fffaf0;color:#7a6c57;cursor:pointer;white-space:nowrap}}
.c.on{{background:#5f7a52;border-color:#5f7a52;color:#fff}} .c.v.on{{background:#24382b;border-color:#24382b}} .c.t.on{{background:#b07a3c;border-color:#b07a3c}}
.sep{{width:1px;background:#d6c8ab;margin:0 3px}}
.main{{flex:1;display:flex;min-height:0}}
#v3d{{position:relative;flex:1;min-width:0;background:linear-gradient(#f4ede0,#e2d6be);overflow:hidden}}
#v3d canvas{{display:block;width:100%;height:100%;touch-action:none}}
#v3d-msg{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#7a6c57;pointer-events:none}}
#dims{{position:absolute;inset:0;pointer-events:none;overflow:hidden}}
.dim{{position:absolute;left:0;top:0;padding:2px 8px;border-radius:999px;background:#fffdf8;border:1px solid #d6c4a0;font-size:12px;font-weight:600;white-space:nowrap;color:#24382b}}
.dim.op{{background:#24382b;color:#f3ecdf;border-color:#24382b}}
#tip{{position:absolute;left:0;top:0;padding:5px 10px;border-radius:8px;background:#24382b;color:#fff;font-size:13px;pointer-events:none;white-space:nowrap;box-shadow:0 3px 10px rgba(0,0,0,.18)}}
.hint{{position:absolute;left:10px;bottom:8px;font-size:11.5px;color:#8a7a62;pointer-events:none}}
#spec{{width:340px;flex:none;overflow:auto;background:#fffaf0;border-left:1px solid #dccfb6;display:none}}
body.spec-open #spec{{display:block}}
#spec h2{{margin:0;padding:12px 14px 4px;font-size:15px}}
#spec section{{padding:6px 14px 8px;border-bottom:1px solid #efe4cf}}
#spec h3{{margin:6px 0 4px;font-size:13px;color:#5f7a52;text-transform:uppercase;letter-spacing:.03em}}
.row{{display:flex;justify-content:space-between;gap:10px;padding:5px 6px;margin:0 -6px;border-radius:6px;font-size:13px}}
.row span{{color:#7a6c57}} .row b{{text-align:right;font-weight:600}}
.row.b b{{color:#24382b;font-weight:700}} .row.hl{{cursor:pointer}} .row.hl:hover{{background:#f3ead8}}
.row.hl span::before{{content:'◉ ';color:#d8c39b}} .row.sel{{background:#dcebd3}} .row.sel span::before{{color:#2f8a3a}}
.note{{margin:10px 14px 16px;font-size:12px;color:#8a7a62}}
body.embed .bar{{display:none}} body.embed .tools{{padding:6px 8px;gap:4px}} body.embed .c{{font-size:12px;padding:5px 9px}}
body.embed #spec{{position:absolute;right:0;top:0;bottom:0;width:min(330px,85%);box-shadow:-6px 0 18px rgba(0,0,0,.12);z-index:3}}
body.embed .main{{position:relative}} body.embed .hint{{display:none}}
@media (max-width:760px){{.main{{flex-direction:column}} #spec{{width:auto;max-height:46%;border-left:0;border-top:1px solid #dccfb6}} .hint{{display:none}}}}
</style>
<script type="importmap">{{"imports":{{"three":"/static/three.module.min.js?v=1"}}}}</script></head>
<body class="{"embed" if embed else "spec-open"}">
<div class="bar"><b>3D для нас</b><span>{e(' · '.join(bits))}</span><span>клиент не видит · без кровли, металла и утепления</span></div>
<div class="tools">{chips}<i class="sep"></i>{extra}<i class="sep"></i>{views}</div>
<div class="main"><div id="v3d"><div id="dims"></div><div id="tip" hidden></div><div id="v3d-msg">Загружаем модель…</div>
<div class="hint">Крутить — мышью или пальцем · приблизить — колёсиком или двумя пальцами · сдвинуть — правой кнопкой · наведите на деталь — её размер</div></div>
<aside id="spec"><h2>Что считаем</h2><div id="spec-body"></div></aside></div>
<script type="module" src="/static/staff3d.js?v=5"></script></body></html>'''


def lumber_parts_html(v, name='lumber_parts'):
    """Галочки «что считаем» для пиломатериалов: крыша / пол / потолок (+ скрытое поле lumber_parts)."""
    v = str(v or '').strip()
    on = {'roof', 'floor', 'ceiling'} if v in ('', 'all') else set(v.split(','))
    val = ','.join(k for k in ('roof', 'floor', 'ceiling') if k in on) or 'none'
    boxes = ''.join(f'<label class="check-row"><input type="checkbox" class="lp" value="{k}"{" checked" if k in on else ""}> {t}</label>'
                    for k, t in (('roof', 'Крыша'), ('floor', 'Пол'), ('ceiling', 'Потолок')))
    return f'<div class="lp-row">{boxes}<input type="hidden" name="{name}" value="{val}"></div>'


def _model_block(model_q):
    if not model_q:
        return ''
    from kp import render3d
    url = render3d.site_url() + '/model?' + model_q
    nice = render3d.pretty_url(url)
    return (f'<section class="panel kp-3d"><header class="ph"><h2>3D-модель</h2><a class="muted small" href="{e(url)}" target="_blank" rel="noopener">открыть ↗</a></header><div class="pb">'
            f'<div class="kp-3d-img"><img src="/kp/model.png?{e(model_q)}" alt="3D-модель сруба" loading="lazy"></div>'
            f'<label class="note-l">Ссылка на модель — клиент увидит только свой сруб, без цен<div class="kp-link"><input readonly value="{e(nice)}" onclick="this.select()">'
            f'<button type="button" class="btn" data-copy="{e(nice)}">Копировать</button></div></label></div></section>')


def _text_block(text):
    if not text:
        return ''
    n = text.count('\n') + 2
    return ('<section class="panel kp-text"><header class="ph"><h2>Текст КП для мессенджера</h2>'
            '<span class="muted small">можно поправить перед отправкой</span></header><div class="pb">'
            f'<textarea id="kp-text" rows="{min(n + 4, 34)}" spellcheck="true">{e(text)}</textarea>'
            '<div class="row"><button type="button" class="btn primary" data-copy-from="kp-text" '
            'data-toast="Текст скопирован — вставьте в чат с клиентом">📋 Скопировать текст</button></div>'
            '<p class="muted small">Вставьте в MAX, WhatsApp или Telegram. Можно отправить вместе с PDF.</p></div></section>')


def kp_done_page(q, payload, me, csrf, model_q='', text='', staff_q='', **kw):
    def amt(a):
        return '− ' + db.rub(-a) if a < 0 else db.rub(a)
    items = ''.join(f'<tr><td>{e(l)}</td><td class="num">{amt(a)}</td></tr>' for l, a, *_ in payload.get('items', []))
    body = f'''<a class="back" href="{f"/c/{q['client_id']}" if q["client_id"] else "/kp"}">← {"Карточка клиента" if q["client_id"] else "КП"}</a>
<h1>КП № GL-{e(q["number"])} готово</h1>
<p class="hint">{e(q["client_name"] or payload.get("client_name") or "Без карточки клиента")} · {e(db.fmt_dt(q["created"]))} · составил {e(q["user_name"] or "")}</p>
<div class="grid2"><section class="panel"><header class="ph"><h2>Отправить клиенту</h2></header><div class="pb">
<p>1. Скачайте PDF. &nbsp;2. Отправьте его клиенту в MAX.</p>
<div class="row"><a class="btn primary" href="/kp/{q["id"]}.pdf" target="_blank" download>📄 Скачать PDF</a>{max_button(q["client_phone"] or "", q["client_max"] or "")}
<a class="btn" href="/kp?from={q["id"]}">✎ Копия с правками</a>{f'<a class="btn" href="/kp/3d?{e(staff_q)}" target="_blank" rel="noopener">⟳ 3D для нас</a>' if staff_q else ''}
{f'<a class="btn" href="/contract/new?quote={q["id"]}">📝 Сформировать договор</a><a class="btn" href="/c/{q["client_id"]}">Карточка клиента</a>' if q["client_id"] else ''}</div></div></section>
{_text_block(text)}
{_model_block(model_q)}
<section class="panel"><header class="ph"><h2>Позиции</h2></header><div class="pb"><table class="tbl">{items}<tr><th>Итого</th><th class="num">{db.rub(q["total"])}</th></tr></table>
{f'<p class="muted">Комментарий: {e(payload.get("note"))}</p>' if payload.get("note") else ''}</div></section></div>'''
    return page('КП готово', body, active='kp', csrf=csrf, user=me, **kw)
