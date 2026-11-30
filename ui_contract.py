"""Страницы «Договор»: форма (данные из карточки клиента и КП + недостающие) и готовые документы."""
import json
from html import escape as e

import db
from kp import contract as K
from ui import max_button, page

REQ = {k for k, _, req in K.FIELDS if req}


def _inp(name, label, v, req=None, ph='', cls='', typ='text', extra=''):
    req = (name in REQ) if req is None else req
    star = ' <i class="req">*</i>' if req else ''
    return (f'<label class="{cls}"><span>{e(label)}{star}</span><input type="{typ}" name="{name}" value="{e(str(v or ""))}"'
            f'{" required" if req else ""} placeholder="{e(ph)}"{extra}></label>')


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
    base_items = [[l, int(a)] for l, a in items]
    srub = K.srub_cost(items)
    items_html = ''.join(f'<tr><td>{e(l)}</td><td class="num">{db.rub(a)}</td></tr>' for l, a in items if a)
    dm = v.get('delivery_mode') or 'own'
    seg = ''.join(f'<label><input type="radio" name="delivery_mode" value="{k}"{" checked" if dm == k else ""}><span>{t}</span></label>'
                  for k, t in (('own', 'Наша доставка (в цене)'), ('carrier', 'Перевозчик, клиент платит сам'), ('pickup', 'Самовывоз')))
    rm = v.get('roof_materials') or 'executor'
    rseg = ''.join(f'<label><input type="radio" name="roof_materials" value="{k}"{" checked" if rm == k else ""}><span>{t}</span></label>'
                   for k, t in (('executor', 'Наши (входят в цену)'), ('customer', 'Материалы заказчика')))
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
{_inp("birth", "Дата рождения", v.get("birth"), ph="дд.мм.гггг")}
{_inp("phone", "Телефон", v.get("phone"), ph="+7…")}
{_inp("passport", "Паспорт: серия и номер", v.get("passport"), ph="5600 123456")}
{_inp("passport_date", "Дата выдачи", v.get("passport_date"), ph="дд.мм.гггг")}
{_inp("passport_by", "Кем выдан", v.get("passport_by"), ph="УМВД России по …", cls="full")}
{_inp("reg_addr", "Адрес регистрации", v.get("reg_addr"), cls="full")}
</div></div></section>

<section class="panel"><header class="ph"><h2>Сруб, доставка, сборка</h2></header><div class="pb">
<table class="tbl">{items_html}</table>
<div class="fields">
{_inp("wood", "Порода дерева", v.get("wood") or "сосна")}
{_inp("extra", "Дополнительно к параметрам сруба", v.get("extra"), req=False, ph="например: первый венец дубовый")}
</div>
<div class="tf-l">Доставка</div><div class="seg">{seg}</div>
<div class="fields">{_inp("delivery_cost", "Стоимость доставки, ₽", v.get("delivery_cost"), req=False, extra=' inputmode="numeric"')}
<label class="check-row"><input type="checkbox" name="assembly" value="1"{" checked" if str(v.get("assembly")) in ("1", "on") else ""}> Сборка на участке заказчика</label>
{_inp("obj_addr", "Адрес объекта (доставка / сборка)", v.get("obj_addr"), cls="full")}</div>
</div></section>

<section class="panel"><header class="ph"><h2>Кровля</h2></header><div class="pb">
<label class="check-row"><input type="checkbox" name="roof" value="1" id="ct-roof"{" checked" if roof_on else ""}> Делаем крышу по этому договору</label>
<div id="roof-box"{"" if roof_on else " hidden"}><div class="fields">
{_inp("roof_type", "Тип и форма крыши", v.get("roof_type"), req=False, ph="двускатная")}
{_inp("roof_price", "Стоимость кровли, ₽", v.get("roof_price"), req=False, extra=' inputmode="numeric"')}
{_inp("roof_frame", "Стропильная система", v.get("roof_frame"), req=False, ph="стропила 50×150, шаг 0,9 м", cls="full")}
{_inp("roof_cover", "Кровельное покрытие", v.get("roof_cover"), req=False, ph="металлочерепица 0,45 мм", cls="full")}
{_inp("roof_more", "Что ещё входит", v.get("roof_more"), req=False, ph="обрешётка, плёнка, планки, водостоки…", cls="full")}
{_inp("roof_deadline", "Срок кровельных работ", v.get("roof_deadline"), req=False, ph="в течение 20 рабочих дней после сборки")}
{_inp("roof_warranty", "Гарантия на кровлю", v.get("roof_warranty"), req=False, ph="12 (двенадцать) месяцев")}
</div><div class="tf-l">Кровельные материалы</div><div class="seg">{rseg}</div></div>
</div></section>
</div><div>

<section class="panel"><header class="ph"><h2>Доп. работы и материалы</h2></header><div class="pb">
<p class="muted small">Кран, пиломатериалы, лён или джут, конопатка — добавьте строкой. Для каждой услуги в договор сам добавится нужный пункт.</p>
<div class="chips">{chips}</div><div id="ex-rows">{rows}</div>
</div></section>

<section class="panel"><header class="ph"><h2>Цена, оплата, сроки</h2></header><div class="pb"><div class="fields">
{_inp("price", "Цена договора, ₽", v.get("price"), extra=' inputmode="numeric" id="ct-price"')}
{_inp("advance", "Аванс, ₽", v.get("advance"), extra=' inputmode="numeric" id="ct-adv"')}
<input type="hidden" name="srub_cost" value="{srub}">
<div class="full muted small" id="ct-calc"></div>
{_inp("deadline", "Срок изготовления — до", v.get("deadline"), ph="30.12.2026")}
{_inp("shipment", "Отгрузка / доставка", v.get("shipment"), ph="ориентировочно в мае 2027 г.")}
{_inp("warranty", "Гарантия на сруб", v.get("warranty") or "12 (двенадцать) месяцев", req=False)}
{_inp("number", "Номер договора", v.get("number"))}
{_inp("date", "Дата договора", v.get("date"), ph="дд.мм.гггг")}
</div></div></section>

<section class="panel"><div class="pb">{stage_cb}
<div class="row"><button class="btn primary big">📝 Сформировать договор</button>
<button class="btn" formnovalidate name="blanks" value="1" title="Пустые поля останутся линиями — заполните от руки">С пропусками</button></div>
<p class="muted small">Аванс по умолчанию — 30 % от стоимости сруба (без доставки, сборки, кровли и доп. работ), округление до 1 000 ₽ вверх. Сборка и крыша оплачиваются после выполнения, по акту.</p>
</div></section>
</div></div></form>
<template id="ex-tpl">{_extra_row({"kind": "__K__"})}</template>
<script>{JS}</script>'''
    return page('Договор', body, active='', csrf=csrf, user=me, **kw)


JS = r'''
(function(){
  var f=document.getElementById('ct-form'); if(!f) return;
  var base=JSON.parse(document.getElementById('ct-base').textContent);
  var price=document.getElementById('ct-price'), adv=document.getElementById('ct-adv'), info=document.getElementById('ct-calc');
  var rows=document.getElementById('ex-rows'), tpl=document.getElementById('ex-tpl').innerHTML;
  function n(v){v=String(v||'').replace(/[^0-9,.-]/g,'').replace(',','.');return Math.round(parseFloat(v)||0);}
  function fmt(x){return String(x).replace(/\B(?=(\d{3})+(?!\d))/g,' ')+' ₽';}
  function mode(){var r=f.querySelector('[name=delivery_mode]:checked');return r?r.value:'own';}
  function total(){
    var s=0; base.items.forEach(function(i){ if(!/^(Доставка|Самовывоз)/.test(i[0])) s+=i[1]; });
    if(mode()==='own') s+=n(f.delivery_cost.value);
    if(f.roof.checked) s+=n(f.roof_price.value);
    rows.querySelectorAll('[name=extra_price]').forEach(function(i){s+=n(i.value);});
    return s;
  }
  var advAuto=Math.ceil(base.srub*0.3/1000)*1000;
  function upd(){
    var t=total();
    if(!price.dataset.manual) price.value=t||'';
    if(!adv.dataset.manual) adv.value=advAuto||'';
    var later=0; if(f.assembly.checked) base.items.forEach(function(i){ if(/^Сборка/.test(i[0])) later+=i[1]; });
    if(f.roof.checked) later+=n(f.roof_price.value);
    var before=Math.max(0,n(price.value)-n(adv.value)-later);
    info.innerHTML='Сруб: '+fmt(base.srub)+' · аванс 30 % = '+fmt(advAuto)+' · по расчёту итого '+fmt(t)
      +(n(price.value)!==t?' · <b>цена изменена вручную</b> <a href="#" id="ct-reset">вернуть расчёт</a>':'')
      +'<br>До отгрузки: '+fmt(before)+(later?' · после выполнения (сборка, крыша): '+fmt(later):'');
    var r=document.getElementById('ct-reset'); if(r) r.onclick=function(ev){ev.preventDefault();delete price.dataset.manual;upd();};
  }
  price.addEventListener('input',function(){price.dataset.manual=1;upd();});
  adv.addEventListener('input',function(){adv.dataset.manual=1;upd();});
  f.addEventListener('input',function(ev){ if(ev.target!==price&&ev.target!==adv) upd(); });
  f.addEventListener('change',upd);
  document.getElementById('ct-roof').addEventListener('change',function(){document.getElementById('roof-box').hidden=!this.checked;upd();});
  document.querySelectorAll('[data-add]').forEach(function(b){b.addEventListener('click',function(){
    var d=document.createElement('div'); d.innerHTML=tpl.replace('__K__',b.dataset.add);
    var row=d.firstElementChild; row.querySelector('[name=extra_name]').value=b.dataset.name;
    if(b.dataset.ph) row.querySelector('[name=extra_desc]').placeholder=b.dataset.ph;
    rows.appendChild(row); (b.dataset.name?row.querySelector('[name=extra_desc]'):row.querySelector('[name=extra_name]')).focus(); upd();
  });});
  rows.addEventListener('click',function(ev){var x=ev.target.closest('.ex-del'); if(x){x.parentNode.remove();upd();}});
  if(price.value && n(price.value)!==total()) price.dataset.manual=1;
  if(adv.value && n(adv.value)!==advAuto) adv.dataset.manual=1;
  upd();
})();
'''


def contract_done_page(ct, data, cl, me, csrf, **kw):
    acts = ''.join(f'<a class="btn" href="/contract/{ct["id"]}/act/{k}.docx" download>📋 {e(K.ACT_KINDS[k])}</a>'
                   for k in K.act_kinds(data))
    d = K.prepare(data)
    rows = [('Заказчик', d['fio']), ('Цена', db.rub(d['price'])), ('Аванс', db.rub(d['advance'])),
            ('Остаток', db.rub(d['rest'])), ('Изготовление', 'до ' + d['deadline']), ('Отгрузка', str(data.get('shipment') or '').strip() or d['shipment']),
            ('Кровля', 'входит' if d['roof'] else 'не входит'),
            ('Доп. работы', ', '.join(x['name'] for x in d['extras']) or 'нет')]
    blanks = [lab for k, lab, req in K.FIELDS if req and not str(data.get(k) or '').strip()]
    warn = (f'<p class="warn">Не заполнено: {e(", ".join(blanks))}. В документе на этих местах линии — впишите от руки '
            f'или <a href="/contract/new?from={ct["id"]}">дополните</a>.</p>' if blanks else '')
    body = f'''<a class="back" href="/c/{cl["id"]}">← Карточка клиента</a>
<h1>Договор № {e(ct["number"])} готов</h1>
<p class="hint">{e(cl["name"])} · {e(db.fmt_dt(ct["updated"] or ct["created"]))} · составил {e(ct["user_name"] or "")}</p>{warn}
<div class="grid2"><section class="panel"><header class="ph"><h2>Документы</h2></header><div class="pb">
<p>Файлы Word (.docx) — можно открыть, поправить и распечатать.</p>
<div class="row"><a class="btn primary" href="/contract/{ct["id"]}.docx" download>📄 Скачать договор</a>{max_button(cl["phone"] or "", cl["max_link"] if "max_link" in cl.keys() else "")}</div>
<div class="tf-l">Акты — отдельными документами, под этого клиента:</div><div class="row">{acts}</div>
<div class="row"><a class="btn" href="/contract/new?from={ct["id"]}">✎ Изменить договор</a><a class="btn" href="/c/{cl["id"]}">Карточка клиента</a></div>
</div></section>
<section class="panel"><header class="ph"><h2>Кратко</h2></header><div class="pb"><table class="tbl">
{"".join(f"<tr><td>{e(k)}</td><td>{e(str(v))}</td></tr>" for k, v in rows)}</table></div></section></div>'''
    return page(f'Договор № {ct["number"]}', body, active='', csrf=csrf, user=me, **kw)
