"""Страницы «Договор»: форма (данные из карточки клиента и КП + недостающие) и готовые документы."""
import json
from html import escape as e

import db
from kp import contract as K
from ui import max_button, page

REQ = {k for k, _, req in K.FIELDS if req}


def _inp(name, label, v, req=None, ph='', cls='', typ='text', extra='', chips=''):
    req = (name in REQ) if req is None else req
    star = ' <i class="req">*</i>' if req else ''
    lab = (f'<label class="{"" if chips else cls}"><span>{e(label)}{star}</span><input type="{typ}" name="{name}" value="{e(str(v or ""))}"'
           f'{" required" if req else ""} placeholder="{e(ph)}"{extra}></label>')
    return f'<div class="fld {cls}">{lab}{chips}</div>' if chips else lab


def _chips(for_id, items, date='', prefix='', cls=''):
    """Быстрые кнопки под полем: (подпись, текст) — подставить; (подпись, {'days': N}) — дата договора + N дней;
    (подпись, {'now': N}) — сегодня + N дней; (подпись, {'copy': id}) — скопировать из другого поля. date — подпись кнопки-календаря."""
    out = ''
    for lab, val in items:
        if isinstance(val, dict):
            k, x = next(iter(val.items()))
            out += f'<button type="button" class="chip" data-{k}="{e(str(x))}">{e(lab)}</button>'
        else:
            out += f'<button type="button" class="chip" data-txt="{e(val)}">{e(lab)}</button>'
    if date:
        out += f'<label class="chip dl-date">📅 {e(date)} <input type="date" tabindex="-1"></label>'
    return f'<div class="chips dl-chips {cls}" data-for="{for_id}" data-prefix="{e(prefix)}">{out}</div>'


PASSPORT_BY = ['УМВД России по Пензенской области', 'ГУ МВД России по Саратовской области', 'УМВД России по Ульяновской области',
               'МВД по Республике Мордовия', 'ГУ МВД России по Самарской области', 'ГУ МВД России по г. Москве',
               'ГУ МВД России по Московской области', 'УМВД России по Тамбовской области', 'ГУ МВД России по Нижегородской области',
               'МВД по Республике Татарстан', 'ГУ МВД России по Волгоградской области', 'УМВД России по Рязанской области']
SHIP_DEFAULT = 'в течение 10 дней после изготовления'
ROOF_DL_DEFAULT = 'в течение 20 рабочих дней после сборки'


def _extra_row(x):
    kind = x.get('kind', 'other')
    ph = K.EXTRA_KINDS.get(kind, K.EXTRA_KINDS['other'])[1] or 'что входит, объём'
    return (f'<div class="ex-row"><input type="hidden" name="extra_kind" value="{e(kind)}">'
            f'<input name="extra_name" value="{e(x.get("name", ""))}" placeholder="Название" maxlength="200" required>'
            f'<input name="extra_desc" value="{e(x.get("desc", ""))}" placeholder="{e(ph)}" maxlength="400">'
            f'<input name="extra_price" value="{e(str(x.get("price") or ""))}" placeholder="₽ (0 — входит в цену)" inputmode="numeric">'
            '<button type="button" class="btn sm ex-del" title="Убрать">✕</button></div>')


def contract_form(cl, q, items, obj_line, v, me, csrf, contract_id=None, **kw):
    """v — значения полей (уже с подстановкой из карточки/прошлого договора)."""
    items = list(items)
    if not any(str(l).startswith('Сборка') for l, _ in items):
        items.append(('Сборка сруба', K.assembly_auto(items)))
    base_items = [[l, int(a)] for l, a in items]
    srub = K.srub_cost(items)
    adv_sel = v.get('adv_items')
    if adv_sel is None:
        adv_sel = [l for l, _ in items if str(l).startswith(K.ADV_PREFIX)]
    adv_sel = set(adv_sel)

    def money(a):
        return f'{int(a):,}'.replace(',', ' ')

    def item_row(l, a):
        lab = f'<input type="hidden" name="item_label" value="{e(l)}">'
        if str(l).startswith(('Доставка', 'Самовывоз')):   # доставка — полем ниже (одно место для суммы)
            return f'<div hidden>{lab}<input type="hidden" name="item_amount" value="{int(a)}" class="ct-item ct-dl" data-label="{e(l)}"></div>'
        asm = str(l).startswith('Сборка')
        cls = 'num ct-item ct-money' + (' ct-asm' if asm else '')
        amt = (f'<span class="ct-a"><input name="item_amount" value="{money(a)}" inputmode="numeric" class="{cls}" data-label="{e(l)}"><i>₽</i></span>')
        if asm:
            return (f'<div class="ct-row ct-asm-row">{lab}<span class="ct-l">Сборка сруба<span class="muted small ct-asm-h"></span></span>'
                    f'<span class="ct-note">оплата после сборки, по акту</span>{amt}</div>')
        adv = (f'<label class="adv-cb" title="Считать аванс 30 % от этой позиции"><input type="checkbox" name="adv_item" '
               f'value="{e(l)}"{" checked" if l in adv_sel else ""}><span>в аванс</span></label>')
        return f'<div class="ct-row">{lab}<span class="ct-l">{e(l)}</span>{adv}{amt}</div>'
    srub_rows = ''.join(item_row(l, a) for l, a in items if not str(l).startswith(('Сборка', 'Доставка', 'Самовывоз')))
    asm_rows = ''.join(item_row(l, a) for l, a in items if str(l).startswith('Сборка'))
    dl_rows = ''.join(item_row(l, a) for l, a in items if str(l).startswith(('Доставка', 'Самовывоз')))
    rc = v.get('rc') or {}
    geo = v.get('_geo') or {}
    def rcv(k, d=''):
        return rc.get(k, d) if rc.get(k, '') not in ('', None) else d
    def rnum(k, label, ph='', step='0.01', d=''):
        return (f'<label><span>{e(label)}</span><input name="rc_{k}" value="{e(str(rcv(k, d)))}" inputmode="decimal" '
                f'placeholder="{e(ph)}" data-step="{step}"></label>')
    own_roof = any(rc.get(k) for k in ('roof_over', 'roof_rate', 'roof_area'))
    own_lum = any(rc.get(k) for k in ('lumber_m3', 'lumber_price', 'lumber_sum', 'lumber_m3_roof', 'lumber_m3_floor', 'lumber_m3_ceiling'))
    from ui_kp import lumber_parts_html
    geo_html = (f'<input type="hidden" name="rc_floors" value="{e(str(geo.get("floors") or 1))}">'
                f'<input type="hidden" name="rc_ridge" value="{e(str(geo.get("ridge") or 0))}">'
                + ''.join(f'<input type="hidden" name="rc_{k}" value="{e(str(rcv(k)))}">' for k in ('extension_mode', 'extension_side', 'veranda_length')))
    has_ver = rcv('extension_mode') == 'veranda' and rcv('veranda_length') not in ('', '0')

    def rradio(k, val, opts):
        return '<div class="seg">' + ''.join(f'<label><input type="radio" name="rc_{k}" value="{x}"{" checked" if val == x else ""}><span>{e(t)}</span></label>'
                                             for x, t in opts) + '</div>'
    roof_sw = rradio('roof_type', rcv('roof_type', 'gable'), (('gable', 'Двускатная'), ('shed', 'Односкатная')))
    if has_ver:
        roof_sw += rradio('roof_ver', rc.get('roof_ver') or '0', (('1', 'Крыша с верандой — одна общая'), ('0', 'Только на срубе')))
    vfloor = (f'<label class="check-row"><input type="checkbox" name="rc_ver_floor" value="1"{" checked" if rcv("ver_floor") else ""}> '
              'Пол на веранде (балки и доска 40 мм)</label>') if has_ver else ''
    dm = v.get('delivery_mode') or 'own'
    seg = ''.join(f'<label><input type="radio" name="delivery_mode" value="{k}"{" checked" if dm == k else ""}><span>{t}</span></label>'
                  for k, t in (('own', 'Наша доставка (в цене)'), ('carrier', 'Перевозчик, клиент платит сам'), ('pickup', 'Самовывоз')))
    rm = v.get('roof_materials') or 'executor'
    rseg = ''.join(f'<label><input type="radio" name="roof_materials" value="{k}"{" checked" if rm == k else ""}><span>{t}</span></label>'
                   for k, t in (('executor', 'Наши (входят в цену)'), ('customer', 'Заказчика')))
    roof_on = str(v.get('roof') or '') in ('1', 'on')
    chips = ''.join(f'<button type="button" class="chip" data-add="{k}" data-name="{e(t[0])}" data-ph="{e(t[1])}">+ {e(t[0] or "Своя строка")}</button>'
                    for k, t in K.EXTRA_KINDS.items())
    rows = ''.join(_extra_row(x) for x in (v.get('extras') or []))
    stage_cb = ('' if cl['stage'] in ('contract', 'production', 'delivery', 'won') else
                '<label class="check-row"><input type="checkbox" name="to_stage" checked> Перевести клиента в этап «Договор / предоплата»</label>')
    base_json = json.dumps({'items': base_items, 'srub': srub}, ensure_ascii=False).replace('</', '<' + chr(92) + '/')
    who = f'{e(cl["name"])} <span class="muted">{e(cl["phone"] or "")}</span>'
    body = f'''<a class="back" href="/c/{cl["id"]}">← Карточка клиента</a>
<div class="toolbar"><h1>{"Изменить договор" if contract_id else "Договор для клиента"}</h1></div>
<p class="hint">{who} · по КП № GL-{e(q["number"] or "")} · {e(obj_line)}. Всё, что есть в карточке и КП, уже подставлено.
Поля со звёздочкой нужны для договора, остальные можно не заполнять.</p>
<form method="post" action="/contract/make" id="ct-form" class="kp ct"><input type="hidden" name="csrf" value="{csrf}">
<input type="hidden" name="client_id" value="{cl["id"]}"><input type="hidden" name="quote_id" value="{q["id"]}">
<input type="hidden" name="contract_id" value="{contract_id or ""}">
<script id="ct-base" type="application/json">{base_json}</script>
<div class="grid2"><div>
<section class="panel"><header class="ph"><h2>Заказчик</h2></header><div class="pb"><div class="fields">
{_inp("fio", "ФИО полностью", v.get("fio"), ph="Иванов Иван Иванович", cls="full")}
{_inp("birth", "Дата рождения", v.get("birth"), ph="дд.мм.гггг", extra=' data-mask="date" inputmode="numeric" maxlength="10"')}
{_inp("phone", "Телефон", v.get("phone"), ph="+7…")}
{_inp("passport", "Паспорт: серия и номер", v.get("passport"), ph="5600 123456", extra=' data-mask="passport" inputmode="numeric" maxlength="11"')}
{_inp("passport_date", "Дата выдачи", v.get("passport_date"), ph="дд.мм.гггг", extra=' data-mask="date" inputmode="numeric" maxlength="10"')}
{_inp("passport_by", "Кем выдан", v.get("passport_by"), ph="начните вводить — появятся подсказки", cls="full", extra=' list="ct-pby" id="ct-pby-in" autocomplete="off"',
      chips=_chips("ct-pby-in", list(zip(("Пензенская обл.", "Саратовская обл.", "Ульяновская обл.", "Мордовия", "Самарская обл."), PASSPORT_BY[:5]))))}
<datalist id="ct-pby">{"".join(f'<option value="{e(x)}">' for x in PASSPORT_BY)}</datalist>
{_inp("reg_addr", "Адрес регистрации", v.get("reg_addr"), cls="full", ph="обл., город / село, улица, дом, кв.", extra=' id="ct-reg"',
      chips=_chips("ct-reg", [("= адрес объекта", {"copy": "ct-obj"})]))}
</div></div></section>

<section class="panel"><header class="ph"><h2>Сруб, доставка, сборка</h2><span class="muted small">суммы из КП — можно менять</span></header><div class="pb">
<div class="rb ct-box"><div class="rb-h"><b>Сруб</b><b class="num" id="ct-srub-sum">—</b></div>
<div class="ct-rows">{srub_rows}</div>{dl_rows}
<div class="ct-hint muted small">Галочка «в аванс» — позиция входит в расчёт аванса 30 %.</div></div>

<div class="rb ct-box" id="ct-asm-box"><div class="rb-h"><label class="ct-chk"><input type="checkbox" name="assembly" value="1"{" checked" if str(v.get("assembly")) in ("1", "on") else ""}><b>Сборка на участке заказчика</b></label><b class="num" id="ct-asm-sum">—</b></div>
<div class="ct-rows">{asm_rows}</div></div>

<div class="rb ct-box"><div class="rb-h"><b>Доставка</b><b class="num" id="ct-dl-sum">—</b></div>
<div class="seg">{seg}</div>
<div class="ct-dl-grid" id="ct-dl-grid">
<label class="ct-big"><span>Расстояние от Никольска</span><span class="ct-a"><input name="delivery_km" value="{e(str(v.get("delivery_km") or ""))}" inputmode="numeric" id="ct-km" placeholder="0" class="num"><i>км</i></span></label>
<label class="ct-big"><span>Стоимость доставки</span><span class="ct-a"><input name="delivery_cost" value="{e(money(v.get("delivery_cost")) if str(v.get("delivery_cost") or "").isdigit() else str(v.get("delivery_cost") or ""))}" inputmode="numeric" id="ct-dcost" placeholder="0" class="num ct-money"><i>₽</i></span></label>
</div>
<div class="muted small ct-hint" id="ct-dhint"></div>
<div class="fields">{_inp("obj_addr", "Адрес объекта (доставка / сборка)", v.get("obj_addr"), cls="full", ph="обл., район, село / СНТ, участок", extra=' id="ct-obj"',
      chips=_chips("ct-obj", ([(cl["city"], cl["city"])] if cl["city"] else []) + [("= адрес регистрации", {"copy": "ct-reg"})]))}</div></div>

<div class="rb ct-box"><div class="rb-h"><b>Параметры сруба</b></div><div class="fields">
{_inp("wood", "Порода дерева", v.get("wood") or "сосна", extra=' id="ct-wood"', chips=_chips("ct-wood", [("сосна", "сосна"), ("ель", "ель"), ("сосна или ель", "сосна или ель"), ("лиственница", "лиственница")]))}
{_inp("extra", "Дополнительно к параметрам сруба", v.get("extra"), req=False, ph="например: первый венец дубовый")}
</div></div>
<div class="kp-total ct-total"><span>Сруб, сборка и доставка</span><b id="ct-sec-total">—</b></div>
</div></section>

<section class="panel"><header class="ph"><h2>Кровельные работы</h2><span class="muted small">стропильная система и обрешётка · покрытие делает клиент</span></header><div class="pb">
<label class="check-row"><input type="checkbox" name="roof" value="1" id="ct-roof"{" checked" if roof_on else ""}> Делаем кровельные работы по этому договору</label>
<div id="roof-box"{"" if roof_on else " hidden"}>
<div class="rb"><div class="rb-h"><b>Расчёт · <span id="ct-rtname">{'односкатная' if rcv('roof_type') == 'shed' else 'двускатная'}</span> крыша</b><b class="num" id="ct-roof-sum">—</b></div>
{geo_html}{roof_sw}<div class="fields">{rnum('roof_ridge', 'Высота конька над стенами (односкатная — подъём), м', 'как фронтоны или 1,5')}</div>
<div id="ct-roof-r" class="rb-calc muted small">Считаем…</div>
<div id="ct-own-roof" class="fields own"{"" if own_roof else " hidden"}>
{rnum('L', 'Длина сруба, м', '', '0.1', geo.get('L', ''))}{rnum('W', 'Ширина сруба, м', '', '0.1', geo.get('W', ''))}
{rnum('roof_over', 'Свес крыши, м', '0,5')}{rnum('roof_rate', 'Цена работ, ₽/м²', '1800')}
{rnum('roof_area', 'Своя площадь крыши, м²', 'по расчёту')}</div>
<div class="row"><button type="button" class="chip" data-toggle="ct-own-roof">✎ Свои значения</button></div></div>
<div class="fields">
{_inp("roof_price", "Стоимость кровельных работ, ₽", v.get("roof_price"), req=False, extra=' inputmode="numeric" id="ct-roof-price"')}
<div class="muted small" id="ct-roof-hint"></div>
{_inp("roof_type", "Тип и форма крыши", v.get("roof_type") or "двускатная", req=False, ph="двускатная", extra=' id="ct-rtype"', chips=_chips("ct-rtype", [("двускатная", "двускатная"), ("односкатная", "односкатная")]))}
{_inp("roof_more", "Что ещё входит", v.get("roof_more"), req=False, ph="например: подшивка карнизов", cls="full")}
{_inp("roof_deadline", "Срок кровельных работ", v.get("roof_deadline") or ROOF_DL_DEFAULT, req=False, ph="дата или «в течение 20 рабочих дней после сборки»", cls="full", extra=' id="ct-rdl"',
      chips=_chips("ct-rdl", [(f"{d} раб. дней после сборки", f"в течение {d} рабочих дней после сборки") for d in (10, 20, 30)], "до даты", "до "))}
</div><div class="tf-l">Пиломатериалы для крыши</div><div class="seg">{rseg}</div></div>
</div></section>
</div><div>

<section class="panel"><header class="ph"><h2>Доп. работы и материалы</h2></header><div class="pb">
<div class="rb"><div class="rb-h"><b>Пиломатериалы · расчёт</b><b class="num" id="ct-lum-sum">—</b></div>
{lumber_parts_html(rcv('lumber_parts', ''), 'rc_lumber_parts')}
{vfloor}
<div id="ct-lum-r" class="rb-calc muted small">Считаем…</div>
<div id="ct-own-lum" class="fields own"{"" if own_lum else " hidden"}>
{rnum('lumber_m3_roof', 'Крыша, м³', 'по таблице')}{rnum('lumber_m3_floor', 'Пол, м³', 'по таблице')}
{rnum('lumber_m3_ceiling', 'Потолок, м³', 'по таблице')}{rnum('lumber_m3', 'Свой общий объём, м³', 'сумма частей')}
{rnum('lumber_price', 'Цена, ₽/м³', '17500')}{rnum('lumber_sum', 'Своя сумма, ₽', 'по расчёту')}</div>
<div class="row"><button type="button" class="chip" data-toggle="ct-own-lum">✎ Свои значения</button>
<button type="button" class="chip" id="ct-lum-add">+ Пиломатериалы в договор</button></div></div>
<p class="muted small">Кран, лён или джут, конопатка — добавьте строкой. Для каждой услуги в договор сам добавится нужный пункт. Суммы в строках можно менять.</p>
<div class="chips">{chips}</div><div id="ex-rows">{rows}</div>
</div></section>

<section class="panel"><header class="ph"><h2>Цена, оплата, сроки</h2></header><div class="pb"><div class="fields">
{_inp("price", "Цена договора, ₽", v.get("price"), extra=' inputmode="numeric" id="ct-price"')}
{_inp("advance", "Аванс, ₽", v.get("advance"), extra=' inputmode="numeric" id="ct-adv"')}
<input type="hidden" name="srub_cost" value="{srub}">
<div class="full" id="ct-calc"></div>
{_inp("deadline", "Срок изготовления — до", v.get("deadline"), ph="30.12.2026", extra=' id="ct-dl" data-mask="date" inputmode="numeric" maxlength="10"',
      chips=_chips("ct-dl", [(f"+{d} дней", {"days": d}) for d in (30, 45, 60, 90)], "дата"))}
{_inp("shipment", "Отгрузка / доставка", v.get("shipment") or SHIP_DEFAULT, ph="в течение 10 дней после изготовления", extra=' id="ct-ship"',
      chips=_chips("ct-ship", [("сразу после изготовления", "сразу после изготовления"), ("10 дней после", "в течение 10 дней после изготовления"),
                               ("30 дней после", "в течение 30 дней после изготовления")], "до даты", "до ", "ship-chips"))}
{_inp("number", "Номер договора", v.get("number"), extra=' id="ct-num"', chips='<div class="muted small">следующий по порядку — подставлен сам</div>')}
{_inp("date", "Дата договора", v.get("date"), ph="дд.мм.гггг", extra=' id="ct-date" data-mask="date" inputmode="numeric" maxlength="10"',
      chips=_chips("ct-date", [("сегодня", {"now": 0}), ("завтра", {"now": 1})], "дата"))}
</div></div></section>

<section class="panel"><div class="pb">{stage_cb}
<div class="row"><button class="btn primary big">📝 Сформировать договор</button>
<button class="btn" formnovalidate name="blanks" value="1" title="Пустые поля останутся линиями — заполните от руки">С пропусками</button></div>
<p class="muted small">Аванс по умолчанию — 30 % от стен, рубленых фронтонов, веранды и выносов (галочки «в аванс» в таблице), округление до 1 000 ₽ вверх. Сборка — 30 % от сруба, пересчитывается сама, пока сумму не поменяли руками. Сборка и кровельные работы оплачиваются после выполнения, по акту. Любую сумму можно поменять вручную.</p>
</div></section>
</div></div></form>
<template id="ex-tpl">{_extra_row({"kind": "__K__"})}</template>
<script>{JS}</script>'''
    return page('Договор', body, active='', csrf=csrf, user=me, **kw)


JS = r'''
(function(){
  var f=document.getElementById('ct-form'); if(!f) return;
  var $=function(id){return document.getElementById(id);};
  var price=$('ct-price'), adv=$('ct-adv'), info=$('ct-calc');
  var rows=$('ex-rows'), tpl=$('ex-tpl').innerHTML;
  var rp=$('ct-roof-price'), rhint=$('ct-roof-hint'), R=null;
  var km=$('ct-km'), dcost=$('ct-dcost'), dhint=$('ct-dhint');
  var asmEl=f.querySelector('.ct-asm'), asmH=f.querySelector('.ct-asm-h');
  function n(v){v=String(v||'').replace(/[^0-9,.-]/g,'').replace(',','.');return Math.round(parseFloat(v)||0);}
  function fmt(x){x=Math.round(x);return (x<0?'− ':'')+String(Math.abs(x)).replace(/\B(?=(\d{3})+(?!\d))/g,' ')+' ₽';}
  function fnum(x,d){return Number(x).toLocaleString('ru-RU',{minimumFractionDigits:d||0,maximumFractionDigits:d||0});}
  function mode(){var r=f.querySelector('[name=delivery_mode]:checked');return r?r.value:'own';}
  function lab(i){return i.dataset.label;}
  function sp(x){x=Math.round(+x||0);return String(x).replace(/\B(?=(\d{3})+(?!\d))/g,' ');}
  function setv(el,x){ el.value=x?sp(x):''; }
  // позиции КП (суммы можно менять в таблице)
  function items(){return [].map.call(f.querySelectorAll('.ct-item'),function(i){return [lab(i),n(i.value),i];});}
  var DL=/^(Доставка|Самовывоз)/, ASM=/^Сборка/, ASM_BASE=/^(Стены|Первый венец|Выносы|Рубленые фронтоны|Веранда)/;
  function asmAuto(){return Math.round(items().reduce(function(s,i){return s+(ASM_BASE.test(i[0])?i[1]:0);},0)*0.3);}
  function advSel(){var o={};f.querySelectorAll('[name=adv_item]:checked').forEach(function(c){o[c.value]=1;});return o;}
  function advItems(){var o=advSel();return items().filter(function(i){return o[i[0]];});}
  function advBase(){return advItems().reduce(function(s,i){return s+i[1];},0);}
  function advAuto(){return Math.ceil(advBase()*0.3/1000)*1000;}
  function dAuto(){var k=parseFloat(String(km.value||'').replace(',','.'));if(!(k>0)) return null;return k<=200?25000:Math.ceil(k*150/1000)*1000;}
  function srub(){return items().reduce(function(s,i){return s+((DL.test(i[0])||ASM.test(i[0]))?0:i[1]);},0);}
  function later(){
    var l=0; if(f.assembly.checked) items().forEach(function(i){ if(ASM.test(i[0])) l+=i[1]; });
    if(f.assembly.checked) rows.querySelectorAll('.ex-row').forEach(function(r){ if(/^(crane|insul)$/.test(r.querySelector('[name=extra_kind]').value)) l+=n(r.querySelector('[name=extra_price]').value); });   // кран и утеплитель — вместе со сборкой
    if(f.roof.checked) l+=n(rp.value); return l;
  }
  function total(){
    var s=0; items().forEach(function(i){ if(DL.test(i[0])) return; if(ASM.test(i[0])&&!f.assembly.checked) return; s+=i[1]; });
    if(mode()==='own') s+=n(dcost.value);
    if(f.roof.checked) s+=n(rp.value);
    rows.querySelectorAll('[name=extra_price]').forEach(function(i){s+=n(i.value);});
    return s;
  }
  function setH(el,h){ if(el && el._h!==h){ el._h=h; el.innerHTML=h; } }   // не перерисовываем без нужды — иначе клик по «вернуть» теряется
  function rst(k,t){return ' · <a href="#" data-reset="'+k+'">'+t+'</a>';}
  function upd(){
    // сборка — 30 % от сруба, пока сумму не поменяли руками
    if(asmEl){
      var aa0=asmAuto(); if(!asmEl.dataset.manual) setv(asmEl,aa0);
      var on=f.assembly.checked; asmEl.closest('.ct-row').classList.toggle('off',!on); $('ct-asm-box').classList.toggle('off',!on);
      setH(asmH,!on?'не входит в договор — снята галочка «Сборка»':(n(asmEl.value)!==aa0?'своя · 30 % от сруба = '+fmt(aa0)+rst('asm','вернуть'):'30 % от сруба — считается сама'));
    }
    // доставка — по километрам, пока сумму не поменяли руками
    var da=dAuto(), m=mode();
    if(m==='own'&&da!==null&&!dcost.dataset.manual) setv(dcost,da);
    $('ct-dl-grid').hidden=(m==='pickup');
    setH(dhint,m==='carrier'?'Перевозчику клиент платит сам — в цену договора не входит (сумма в договоре — ориентировочно).'
      :m==='pickup'?'Самовывоз — доставки в цене нет.'
      :da===null?'Укажите километры — сумма посчитается: до 200 км — 25 000 ₽, дальше 150 ₽/км.'
      :(n(dcost.value)!==da?'своя сумма · по км было бы '+fmt(da)+rst('dl','вернуть'):'по км: до 200 км — 25 000 ₽, дальше 150 ₽/км'));
    f.querySelectorAll('.ct-dl').forEach(function(h){h.value=m==='own'?n(dcost.value):0;});
    f.srub_cost.value=srub();
    var t=total(), aa=advAuto();
    if(!price.dataset.manual) setv(price,t);
    if(!adv.dataset.manual) setv(adv,aa);
    // суммы по блокам — как в КП
    var sr=srub(), asmV=(asmEl&&f.assembly.checked)?n(asmEl.value):0, dlV=m==='own'?n(dcost.value):0;
    setH($('ct-srub-sum'),fmt(sr));
    setH($('ct-asm-sum'),f.assembly.checked?fmt(asmV):'<span class="muted">не входит</span>');
    setH($('ct-dl-sum'),m==='own'?fmt(dlV):m==='carrier'?'<span class="muted">платит клиент</span>':'<span class="muted">самовывоз</span>');
    setH($('ct-sec-total'),fmt(sr+asmV+dlV));
    var L=later(), P=n(price.value), A=n(adv.value), rawBefore=P-A-L, before=Math.max(0,rawBefore), diff=P-t;
    var names=advItems().map(function(i){return i[0].toLowerCase();}).join(', ')||'—';
    function row(k,v,note){return '<tr><td>'+k+'</td><td class="num"><b>'+v+'</b></td><td class="muted">'+(note||'')+'</td></tr>';}
    function esc(x){return String(x).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
    // состав цены — то же, что будет в п. 2.1
    var comp=[];
    items().forEach(function(i){ if(DL.test(i[0])||!i[1]) return; if(ASM.test(i[0])&&!f.assembly.checked) return; comp.push([i[0],i[1]]); });
    var dlab=(items().filter(function(i){return /^Доставка/.test(i[0]);})[0]||['Доставка'])[0], kmv=String(km.value||'').trim();
    if(/^\d+$/.test(kmv)) dlab=/\d+ км/.test(dlab)?dlab.replace(/\d+ км/,kmv+' км'):'Доставка, '+kmv+' км';
    if(m==='own'&&n(dcost.value)) comp.push([dlab,n(dcost.value)]);
    if(f.roof.checked&&n(rp.value)) comp.push(['Кровельные работы (стропильная система и обрешётка)',n(rp.value)]);
    rows.querySelectorAll('.ex-row').forEach(function(r){var nm=r.querySelector('[name=extra_name]').value.trim(), pr=n(r.querySelector('[name=extra_price]').value); if(nm) comp.push([nm,pr]);});
    if(P&&diff) comp.push([diff<0?'Скидка':'Прочие работы и материалы',diff]);
    var G=[['Сруб',/^(Стены|Первый венец|Выносы|Рубленые фронтоны|Веранда)/],['Работы и доставка',/^(Сборка|Доставка|Кровельные работы)/],['Дополнительные работы и материалы',/./]];
    var gh='', disc=comp.filter(function(c){return /^(Скидка|Прочие работы и материалы)$/.test(c[0]);}), used={};
    G.forEach(function(g){
      var r=comp.filter(function(c,ix){ if(used[ix]||disc.indexOf(c)>=0||!g[1].test(c[0])) return false; used[ix]=1; return true; });
      if(!r.length) return;
      gh+='<tr class="grp"><td>'+g[0]+'</td><td class="num">'+fmt(r.reduce(function(s,c){return s+c[1];},0))+'</td></tr>'
        +r.map(function(c){return '<tr><td>'+esc(c[0])+'</td><td class="num">'+(c[1]?fmt(c[1]):'входит в цену')+'</td></tr>';}).join('');
    });
    gh+=disc.map(function(c){return '<tr class="disc"><td>'+esc(c[0])+'</td><td class="num">'+fmt(c[1])+'</td></tr>';}).join('');
    var h='<div class="ct-sum-h">Состав цены (п. 2.1):</div><table class="ct-comp">'+gh
      +'<tr class="tot"><td>Цена договора<div class="muted small">'+(P!==t?'своя · по позициям '+fmt(t)+rst('price','вернуть расчёт'):'сумма всех позиций')+'</div></td><td class="num">'+fmt(P)+'</td></tr></table>';
    h+='<div class="ct-sum-h">Оплата:</div><table class="ct-sum">'
      +row('Аванс (п. 2.2)',fmt(A),A!==aa?'свой · 30 % было бы '+fmt(aa)+rst('adv','вернуть 30 %'):'30 % от: '+names+' ('+fmt(advBase())+')')
      +row('Остаток после получения сруба (п. 2.3)',fmt(before),'цена − аванс'+(L?' − оплата после работ':''))
      +(L?row('По факту выполнения работ (п. 2.4)',fmt(L),[f.assembly.checked&&asmEl?'сборка':'',f.assembly.checked&&[].some.call(rows.querySelectorAll('[name=extra_kind]'),function(k){return /^(crane|insul)$/.test(k.value);})?'кран / утеплитель':'',f.roof.checked?'кровельные работы':''].filter(Boolean).join(', ')+' — по факту'):'')
      +'</table>';
    if(!advItems().length&&!adv.dataset.manual) h+='<p class="warn">Не выбрано ни одной позиции «в аванс» — отметьте галочки в таблице или впишите аванс сами.</p>';
    if(diff<0) h+='<p class="warn">Цена меньше суммы позиций на '+fmt(-diff)+' — в п. 2.1 будет строка «Скидка — '+fmt(-diff)+'».</p>';
    if(diff>0) h+='<p class="warn">Цена больше суммы позиций на '+fmt(diff)+' — в п. 2.1 будет строка «Прочие работы и материалы по соглашению Сторон». Лучше добавьте нужную строку в «Доп. работы».</p>';
    if(rawBefore<0) h+='<p class="warn">Аванс больше, чем остаётся оплатить до работ ('+fmt(Math.max(0,P-L))+'). Уменьшите аванс или проверьте цену.</p>';
    setH(info,h);
  }
  f.addEventListener('click',function(ev){
    var a=ev.target.closest('[data-reset]'); if(!a) return; ev.preventDefault();
    var k=a.dataset.reset, el={price:price,adv:adv,asm:asmEl,dl:dcost}[k]; if(el) delete el.dataset.manual; upd();
  });
  // кровельные работы и пиломатериалы — расчёт на сервере (та же методика, что в КП)
  var rt=null, seq=0;
  function rcalc(){
    var q=new URLSearchParams(); f.querySelectorAll('[name^=rc_]').forEach(function(el){ if(el.type==='radio'&&!el.checked) return; q.set(el.name.slice(3),el.type==='checkbox'?(el.checked?'1':''):el.value);});
    var my=++seq;
    fetch('/roofcalc?'+q.toString(),{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(d){
      if(my!==seq) return;
      var rr=$('ct-roof-r'), rl=$('ct-lum-r');
      if(!d.ok){ R=null; rr.textContent=rl.textContent=d.error||'Нет размеров сруба — откройте «Свои значения» и укажите длину и ширину.'; return; }
      R=d.roof;
      $('ct-roof-sum').textContent=fmt(R.roof_cost);
      $('ct-lum-sum').textContent=fmt(R.lumber_cost);
      rr.innerHTML=(R.area_own?'Площадь крыши (своя): <b>'+fnum(R.area,2)+' м²</b>'
        :(R.cover?'<b>'+R.cover+'</b> · под крышей '+fnum(R.roof_L,2)+' × '+fnum(R.roof_W,2)+' м<br>':'')
          +'Площадь крыши = '+(R.shed?'1 скат':'2 ската')+' × '+fnum(R.slope,2)+' м × '+fnum(R.length,2)+' м = <b>'+fnum(R.area,2)+' м²</b><br><span>'+(R.shed?'подъём ':'конёк ')+fnum(R.rise,2)+' м, свес '+fnum(R.over,2)+' м</span>')
        +'<br>'+fnum(R.area,2)+' м² × '+fnum(R.rate)+' ₽ = <b>'+fmt(R.roof_cost)+'</b>';
      rl.innerHTML=window.lumberHtml(R);
      var tn=$('ct-rtname'); if(tn) tn.textContent=R.type_name;
      var rte=$('ct-rtype'), rtAuto=['','двускатная','односкатная','двускатная, единая над срубом и верандой','односкатная, единая над срубом и верандой'];
      if(rte&&rtAuto.indexOf(rte.value.trim())>=0) rte.value=R.type_name+(R.ver_roof?', единая над срубом и верандой':'');
      rr.classList.remove('muted'); rl.classList.remove('muted');
      if(!rp.dataset.manual) setv(rp,R.roof_cost);
      var auto=rows.querySelector('.ex-row[data-auto]');
      if(auto){ setv(auto.querySelector('[name=extra_price]'),R.lumber_cost); auto.querySelector('[name=extra_desc]').value=R.lumber_desc; }
      hint(); upd();
    }).catch(function(){});
  }
  function hint(){
    if(!R||!rhint) return;
    setH(rhint,n(rp.value)!==R.roof_cost?'своя сумма · по расчёту '+fmt(R.roof_cost)+' · <a href="#" id="ct-roof-reset">подставить</a>':'по расчёту: площадь × ставка');
    var x=$('ct-roof-reset'); if(x) x.onclick=function(ev){ev.preventDefault();delete rp.dataset.manual;setv(rp,R.roof_cost);hint();upd();};
  }
  $('ct-lum-add').addEventListener('click',function(){
    if(!R) return;
    var row=[].filter.call(rows.querySelectorAll('.ex-row'),function(r){return r.querySelector('[name=extra_kind]').value==='lumber';})[0];
    if(!row){ var d=document.createElement('div'); d.innerHTML=tpl.replace('__K__','lumber'); row=d.firstElementChild; row.querySelector('[name=extra_name]').value='Пиломатериалы'; rows.appendChild(row); }
    row.dataset.auto='1'; setv(row.querySelector('[name=extra_price]'),R.lumber_cost); row.querySelector('[name=extra_desc]').value=R.lumber_desc; upd();
  });
  rows.addEventListener('input',function(ev){ var r=ev.target.closest('.ex-row'); if(r&&(ev.target.name==='extra_price'||ev.target.name==='extra_desc')) delete r.dataset.auto; });
  // любое своё значение запоминается и больше не перезаписывается расчётом (до «вернуть»)
  f.addEventListener('input',function(ev){
    var t=ev.target;
    if(t.name&&t.name.indexOf('rc_')===0){ clearTimeout(rt); rt=setTimeout(rcalc,350); return; }
    if(t===price||t===adv||t===dcost||t===asmEl) t.dataset.manual=1;
    if(t===rp){ rp.dataset.manual=1; hint(); }
    if(t===km) delete dcost.dataset.manual;
    if(t.type==='date') return;
    upd();
  });
  f.addEventListener('change',function(ev){ if(ev.target.classList.contains('lp')){ clearTimeout(rt); rt=setTimeout(rcalc,50); } upd(); });
  $('ct-roof').addEventListener('change',function(){$('roof-box').hidden=!this.checked;upd();});
  document.querySelectorAll('[data-add]').forEach(function(b){b.addEventListener('click',function(){
    if(b.dataset.add==='lumber'&&R){ $('ct-lum-add').click(); return; }
    var d=document.createElement('div'); d.innerHTML=tpl.replace('__K__',b.dataset.add);
    var row=d.firstElementChild; row.querySelector('[name=extra_name]').value=b.dataset.name;
    if(b.dataset.ph) row.querySelector('[name=extra_desc]').placeholder=b.dataset.ph;
    rows.appendChild(row); (b.dataset.name?row.querySelector('[name=extra_price]'):row.querySelector('[name=extra_name]')).focus(); upd();
  });});
  rows.addEventListener('click',function(ev){var x=ev.target.closest('.ex-del'); if(x){x.parentNode.remove();upd();}});
  // сроки: кнопки «+30 дней» (от даты договора), готовые формулировки и выбор даты
  function pd(s){var m=String(s||'').match(/(\d{1,2})\.(\d{1,2})\.(\d{4})/);return m?new Date(+m[3],+m[2]-1,+m[1]):new Date();}
  function ds(d){return ('0'+d.getDate()).slice(-2)+'.'+('0'+(d.getMonth()+1)).slice(-2)+'.'+d.getFullYear();}
  function mark(box){ var v=$(box.dataset.for).value.trim(); box.querySelectorAll('button.chip').forEach(function(b){ b.classList.toggle('on', !!b.dataset.txt && b.dataset.txt===v); }); }
  function put(tgt,v){ tgt.value=v; tgt.dispatchEvent(new Event('input',{bubbles:true})); }
  function chipBox(box){
    var tgt=$(box.dataset.for); if(!tgt) return;
    box.addEventListener('click',function(ev){
      var b=ev.target.closest('button'); if(!b) return;
      if(b.dataset.days){ var d=pd($('ct-date').value); d.setDate(d.getDate()+(+b.dataset.days)); put(tgt,ds(d)); }
      else if(b.dataset.now!==undefined){ var t=new Date(); t.setDate(t.getDate()+(+b.dataset.now)); put(tgt,ds(t)); }
      else if(b.dataset.copy){ var src=$(b.dataset.copy); if(src&&src.value.trim()) put(tgt,src.value.trim()); else if(src) src.focus(); }
      else if(b.dataset.txt) put(tgt,b.dataset.txt);
      mark(box);
    });
    box.querySelectorAll('label.dl-date').forEach(function(l){ l.addEventListener('click',function(ev){
      var di=l.querySelector('input'); ev.preventDefault();
      var cur=String(tgt.value).match(/(\d{2})\.(\d{2})\.(\d{4})/); if(cur) di.value=cur[3]+'-'+cur[2]+'-'+cur[1];
      try{ di.showPicker(); }catch(e){ di.focus(); di.click(); }
    }); });
    box.querySelectorAll('input[type=date]').forEach(function(di){di.addEventListener('change',function(){
      if(!di.value) return; var p=di.value.split('-'); put(tgt,(box.dataset.prefix||'')+p[2]+'.'+p[1]+'.'+p[0]); mark(box);
    });});
    tgt.addEventListener('input',function(){mark(box);}); mark(box);
  }
  document.querySelectorAll('.dl-chips').forEach(chipBox);
  // отгрузка: кнопки-месяцы — от месяца, в котором срок изготовления
  var MON=['январе','феврале','марте','апреле','мае','июне','июле','августе','сентябре','октябре','ноябре','декабре'];
  function shipMonths(){
    var box=f.querySelector('.ship-chips'); if(!box) return;
    box.querySelectorAll('.m-chip').forEach(function(x){x.remove();});
    var d=pd($('ct-dl').value), cal=box.querySelector('.dl-date');
    for(var i=0;i<3;i++){ var m=new Date(d.getFullYear(), d.getMonth()+i, 1), t='ориентировочно в '+MON[m.getMonth()]+' '+m.getFullYear()+' г.';
      var b=document.createElement('button'); b.type='button'; b.className='chip m-chip'; b.dataset.txt=t; b.textContent='в '+MON[m.getMonth()]+(i?'':' (срок)'); box.insertBefore(b,cal); }
    mark(box);
  }
  $('ct-dl').addEventListener('input',shipMonths); shipMonths();
  // маски: даты дд.мм.гггг и паспорт «0000 000000» — точки и пробел ставятся сами
  f.addEventListener('input',function(ev){
    var t=ev.target, mk=t.dataset&&t.dataset.mask; if(!mk||(ev.inputType||'').indexOf('delete')===0) return;
    var d=t.value.replace(/\D/g,'');
    if(mk==='date'){ if(/^\d{1,2}\.\d{1,2}\.\d{4}$/.test(t.value)) return; d=d.slice(0,8); t.value=d.length>4?d.slice(0,2)+'.'+d.slice(2,4)+'.'+d.slice(4):d.length>2?d.slice(0,2)+'.'+d.slice(2):d; }
    if(mk==='passport'){ d=d.slice(0,10); t.value=d.length>4?d.slice(0,4)+' '+d.slice(4):d; }
  });
  // деньги — с пробелами по разрядам (удобно читать); при вводе не мешаем, форматируем при уходе с поля
  function isMoney(el){return el&&(el.classList.contains('ct-money')||el===price||el===adv||el===rp||el.name==='extra_price');}
  f.addEventListener('focusout',function(ev){ var t=ev.target; if(isMoney(t)&&t.value.trim()&&!/[^\d\s]/.test(t.value)) t.value=sp(n(t.value)); });
  [price,adv,rp,dcost].concat([].slice.call(f.querySelectorAll('.ct-money,[name=extra_price]'))).forEach(function(el){ if(el&&/^\d+$/.test(el.value.trim())) el.value=sp(el.value); });
  // что уже отличается от расчёта при открытии — считаем своим значением
  if(rp.value) rp.dataset.manual=1;
  if(asmEl && n(asmEl.value)!==asmAuto()) asmEl.dataset.manual=1;
  if(dcost.value && dAuto()!==null && n(dcost.value)!==dAuto()) dcost.dataset.manual=1;
  if(!km.value && dcost.value) dcost.dataset.manual=1;
  if(price.value && n(price.value)!==total()) price.dataset.manual=1;
  if(adv.value && n(adv.value)!==advAuto()) adv.dataset.manual=1;
  upd(); rcalc();
})();
'''


def contract_done_page(ct, data, cl, me, csrf, items=None, **kw):
    acts = ''.join(f'<a class="btn" href="/contract/{ct["id"]}/act/{k}.docx" download>📋 {e(K.ACT_KINDS[k])}</a>'
                   for k in K.act_kinds(data))
    d = K.prepare(data, K.all_items(data, items))
    paid = data.get('paid') or {}
    groups, tail = K.price_groups(d['price_rows'])
    comp = ''.join(f'<tr class="grp"><td>{e(g)}</td><td class="num">{db.rub(sum(a for _, a in r))}</td></tr>'
                   + ''.join(f'<tr><td>{e(l)}</td><td class="num">{db.rub(a)}</td></tr>' for l, a in r) for g, r in groups)
    comp += ''.join(f'<tr class="disc"><td>{e(l)}</td><td class="num">{"− " + db.rub(-a) if a < 0 else db.rub(a)}</td></tr>' for l, a in tail)
    comp += f'<tr class="tot"><td>Цена договора</td><td class="num">{db.rub(d["price"])}</td></tr>'
    pays, left = '', 0
    for k, lab, when, amt in K.pay_schedule(data, items):
        on = k in paid
        left += 0 if on else amt
        btn = (f'<form method="post" action="/contract/{ct["id"]}/paid" class="inl"><input type="hidden" name="csrf" value="{csrf}">'
               f'<input type="hidden" name="key" value="{e(k)}"><input type="hidden" name="on" value="{"" if on else "1"}">'
               + (f'<span class="paid-ok">✓ оплачено {e(paid[k])}</span> <button class="link small" title="Снять отметку">снять</button>' if on else
                  '<button class="btn sm">Отметить оплату</button>') + '</form>')
        pays += (f'<tr class="{"paid" if on else ""}"><td><b>{e(lab)}</b><div class="muted small">{e(when)}</div></td>'
                 f'<td class="num"><b>{db.rub(amt)}</b></td><td>{btn}</td></tr>')
    pays += f'<tr class="tot"><td>Осталось получить</td><td class="num">{db.rub(left)}</td><td></td></tr>'
    rows = [('Заказчик', d['fio']), ('Изготовление', K._deadline_text(d['deadline'])), ('Отгрузка', str(data.get('shipment') or '').strip() or d['shipment']),
            ('Доставка', {'own': 'наша (сторонний перевозчик), стоимость ориентировочная', 'carrier': 'перевозчик, оплачивает Заказчик', 'pickup': 'самовывоз'}[d['delivery_mode']]),
            ('Сборка', 'входит' if d['assembly'] else 'не входит'),
            ('Кровельные работы', ('входят, срок ' + d['roof_deadline']) if d['roof'] else 'не входят')]
    blanks = [lab for k, lab, req in K.FIELDS if req and not str(data.get(k) or '').strip()]
    warn = (f'<p class="warn">Не заполнено: {e(", ".join(blanks))}. В документе на этих местах линии — впишите от руки '
            f'или <a href="/contract/new?from={ct["id"]}">дополните</a>.</p>' if blanks else '')
    body = f'''<a class="back" href="/c/{cl["id"]}">← Карточка клиента</a>
<h1>Договор № {e(ct["number"])}</h1>
<p class="hint">{e(cl["name"])} · {e(db.fmt_dt(ct["updated"] or ct["created"]))} · составил {e(ct["user_name"] or "")}</p>{warn}
<div class="grid2"><div><section class="panel"><header class="ph"><h2>Документы</h2></header><div class="pb">
<p>Файлы Word (.docx) — можно открыть, поправить и распечатать.</p>
<div class="row"><a class="btn primary" href="/contract/{ct["id"]}.docx" download>📄 Скачать договор</a>{max_button(cl["phone"] or "", cl["max_link"] if "max_link" in cl.keys() else "")}</div>
<div class="tf-l">Акты — отдельными документами, под этого клиента:</div><div class="row">{acts}</div>
<div class="row"><a class="btn" href="/contract/new?from={ct["id"]}">✎ Изменить договор</a><a class="btn" href="/c/{cl["id"]}">Карточка клиента</a></div>
</div></section>
<section class="panel"><header class="ph"><h2>Оплаты</h2><span class="muted small">отметки попадут в историю клиента</span></header><div class="pb">
<table class="tbl ct-pays">{pays}</table></div></section></div>
<div><section class="panel"><header class="ph"><h2>Состав цены</h2><span class="muted small">п. 2.1 договора</span></header><div class="pb">
<table class="tbl ct-comp">{comp}</table></div></section>
<section class="panel"><header class="ph"><h2>Кратко</h2></header><div class="pb"><table class="tbl">
{"".join(f"<tr><td>{e(k)}</td><td>{e(str(v))}</td></tr>" for k, v in rows)}</table></div></section></div></div>'''
    return page(f'Договор № {ct["number"]}', body, active='', csrf=csrf, user=me, **kw)
