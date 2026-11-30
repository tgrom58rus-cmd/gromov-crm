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
    items_html = ''.join(f'<tr><td>{e(l)}<input type="hidden" name="item_label" value="{e(l)}"></td>'
                         f'<td class="num"><input name="item_amount" value="{int(a)}" inputmode="numeric" class="num ct-item"></td></tr>'
                         for l, a in items)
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
                f'<input type="hidden" name="rc_ridge" value="{e(str(geo.get("ridge") or 0))}">')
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

<section class="panel"><header class="ph"><h2>Кровельные работы</h2><span class="muted small">стропильная система и обрешётка · покрытие делает клиент</span></header><div class="pb">
<label class="check-row"><input type="checkbox" name="roof" value="1" id="ct-roof"{" checked" if roof_on else ""}> Делаем кровельные работы по этому договору</label>
<div id="roof-box"{"" if roof_on else " hidden"}>
<div class="rb"><div class="rb-h"><b>Расчёт · двускатная крыша</b><b class="num" id="ct-roof-sum">—</b></div>
{geo_html}<div class="fields">{rnum('roof_ridge', 'Высота конька над стенами, м', 'как фронтоны или 1,5')}</div>
<div id="ct-roof-r" class="rb-calc muted small">Считаем…</div>
<div id="ct-own-roof" class="fields own"{"" if own_roof else " hidden"}>
{rnum('L', 'Длина сруба, м', '', '0.1', geo.get('L', ''))}{rnum('W', 'Ширина сруба, м', '', '0.1', geo.get('W', ''))}
{rnum('roof_over', 'Свес крыши, м', '0,5')}{rnum('roof_rate', 'Цена работ, ₽/м²', '1800')}
{rnum('roof_area', 'Своя площадь крыши, м²', 'по расчёту')}</div>
<div class="row"><button type="button" class="chip" data-toggle="ct-own-roof">✎ Свои значения</button></div></div>
<div class="fields">
{_inp("roof_price", "Стоимость кровельных работ, ₽", v.get("roof_price"), req=False, extra=' inputmode="numeric" id="ct-roof-price"')}
<div class="muted small" id="ct-roof-hint"></div>
{_inp("roof_type", "Тип и форма крыши", v.get("roof_type") or "двускатная", req=False, ph="двускатная")}
{_inp("roof_frame", "Стропильная система и обрешётка", v.get("roof_frame"), req=False, ph="стропила 50×150 мм с шагом до 0,6 м, обрешётка 25×100 мм", cls="full")}
{_inp("roof_more", "Что ещё входит", v.get("roof_more"), req=False, ph="например: подшивка карнизов", cls="full")}
{_inp("roof_deadline", "Срок кровельных работ", v.get("roof_deadline"), req=False, ph="в течение 20 рабочих дней после сборки")}
</div><div class="tf-l">Пиломатериалы для крыши</div><div class="seg">{rseg}</div></div>
</div></section>
</div><div>

<section class="panel"><header class="ph"><h2>Доп. работы и материалы</h2></header><div class="pb">
<div class="rb"><div class="rb-h"><b>Пиломатериалы · расчёт</b><b class="num" id="ct-lum-sum">—</b></div>
{lumber_parts_html(rcv('lumber_parts', ''), 'rc_lumber_parts')}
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
{_inp("deadline", "Срок изготовления — до", v.get("deadline"), ph="30.12.2026")}
{_inp("shipment", "Отгрузка / доставка", v.get("shipment"), ph="ориентировочно в мае 2027 г.")}
{_inp("number", "Номер договора", v.get("number"))}
{_inp("date", "Дата договора", v.get("date"), ph="дд.мм.гггг")}
</div></div></section>

<section class="panel"><div class="pb">{stage_cb}
<div class="row"><button class="btn primary big">📝 Сформировать договор</button>
<button class="btn" formnovalidate name="blanks" value="1" title="Пустые поля останутся линиями — заполните от руки">С пропусками</button></div>
<p class="muted small">Аванс по умолчанию — 30 % от стоимости сруба (без доставки, сборки, кровельных работ и доп. работ), округление до 1 000 ₽ вверх. Сборка и кровельные работы оплачиваются после выполнения, по акту. Любую сумму можно поменять вручную.</p>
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
  var rp=document.getElementById('ct-roof-price'), rhint=document.getElementById('ct-roof-hint'), R=null;
  function n(v){v=String(v||'').replace(/[^0-9,.-]/g,'').replace(',','.');return Math.round(parseFloat(v)||0);}
  function fmt(x){return String(x).replace(/\B(?=(\d{3})+(?!\d))/g,' ')+' ₽';}
  function fnum(x,d){return Number(x).toLocaleString('ru-RU',{minimumFractionDigits:d||0,maximumFractionDigits:d||0});}
  function mode(){var r=f.querySelector('[name=delivery_mode]:checked');return r?r.value:'own';}
  // позиции КП — суммы можно менять прямо в таблице
  function items(){return [].map.call(f.querySelectorAll('.ct-item'),function(i){return [i.closest('tr').querySelector('[name=item_label]').value,n(i.value)];});}
  var NOT_SRUB=/^(Доставка|Самовывоз|Сборка)/;
  function srub(){return items().reduce(function(s,i){return s+(NOT_SRUB.test(i[0])?0:i[1]);},0);}
  function advAuto(){return Math.ceil(srub()*0.3/1000)*1000;}
  function total(){
    var s=0; items().forEach(function(i){ if(!/^(Доставка|Самовывоз)/.test(i[0])) s+=i[1]; });
    if(mode()==='own') s+=n(f.delivery_cost.value);
    if(f.roof.checked) s+=n(rp.value);
    rows.querySelectorAll('[name=extra_price]').forEach(function(i){s+=n(i.value);});
    return s;
  }
  function upd(){
    var t=total(), aa=advAuto();
    f.srub_cost.value=srub();
    if(!price.dataset.manual) price.value=t||'';
    if(!adv.dataset.manual) adv.value=aa||'';
    var later=0; if(f.assembly.checked) items().forEach(function(i){ if(/^Сборка/.test(i[0])) later+=i[1]; });
    if(f.roof.checked) later+=n(rp.value);
    var P=n(price.value), A=n(adv.value), rawBefore=P-A-later, before=Math.max(0,rawBefore), diff=P-t;
    var ownP=P!==t, ownA=A!==aa;
    function row(k,v,note){return '<tr><td>'+k+'</td><td class="num"><b>'+v+'</b></td><td class="muted">'+(note||'')+'</td></tr>';}
    var h='<div class="ct-sum-h">В договор пойдёт:</div><table class="ct-sum">'
      +row('Цена договора',fmt(P),ownP?'своя · по расчёту '+fmt(t)+' · <a href="#" id="ct-reset">вернуть расчёт</a>':'по расчёту')
      +row('Аванс (п. 2.2)',fmt(A),ownA?'свой · 30 % от сруба было бы '+fmt(aa)+' · <a href="#" id="ct-areset">вернуть 30 %</a>':'30 % от сруба ('+fmt(srub())+')')
      +row('Остаток после получения сруба (п. 2.3)',fmt(before),'цена − аванс'+(later?' − оплата после работ':''))
      +(later?row('После выполнения работ (п. 2.4)',fmt(later),'сборка, кровельные работы — по актам'):'')
      +'</table>';
    if(diff<0) h+='<p class="warn">Цена меньше суммы позиций на '+fmt(-diff)+' — в п. 2.1 будет строка «Скидка — '+fmt(-diff)+'».</p>';
    if(diff>0) h+='<p class="warn">Цена больше суммы позиций на '+fmt(diff)+' — в п. 2.1 будет строка «Прочие работы и материалы по соглашению Сторон». Лучше добавьте нужную строку в «Доп. работы».</p>';
    if(rawBefore<0) h+='<p class="warn">Аванс больше, чем остаётся оплатить до работ ('+fmt(Math.max(0,P-later))+'). Уменьшите аванс или проверьте цену.</p>';
    info.innerHTML=h;
    var r=document.getElementById('ct-reset'); if(r) r.onclick=function(ev){ev.preventDefault();delete price.dataset.manual;upd();};
    var a=document.getElementById('ct-areset'); if(a) a.onclick=function(ev){ev.preventDefault();delete adv.dataset.manual;upd();};
  }
  // кровельные работы и пиломатериалы — расчёт на сервере (та же методика, что в КП)
  var rt=null, seq=0;
  function rcalc(){
    var q=new URLSearchParams(); f.querySelectorAll('[name^=rc_]').forEach(function(el){q.set(el.name.slice(3),el.value);});
    var my=++seq;
    fetch('/roofcalc?'+q.toString(),{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(d){
      if(my!==seq) return;
      var rr=document.getElementById('ct-roof-r'), rl=document.getElementById('ct-lum-r');
      if(!d.ok){ R=null; rr.textContent=rl.textContent=d.error||'Нет размеров сруба — откройте «Свои значения» и укажите длину и ширину.'; return; }
      R=d.roof;
      document.getElementById('ct-roof-sum').textContent=fmt(R.roof_cost);
      document.getElementById('ct-lum-sum').textContent=fmt(R.lumber_cost);
      rr.innerHTML=(R.area_own?'Площадь крыши (своя): <b>'+fnum(R.area,2)+' м²</b>'
        :'Площадь крыши = 2 ската × '+fnum(R.slope,2)+' м × '+fnum(R.length,2)+' м = <b>'+fnum(R.area,2)+' м²</b><br><span>конёк '+fnum(R.ridge,2)+' м, свес '+fnum(R.over,2)+' м</span>')
        +'<br>'+fnum(R.area,2)+' м² × '+fnum(R.rate)+' ₽ = <b>'+fmt(R.roof_cost)+'</b>';
      rl.innerHTML=window.lumberHtml(R);
      rr.classList.remove('muted'); rl.classList.remove('muted');
      if(!rp.dataset.manual) rp.value=R.roof_cost;
      var auto=rows.querySelector('.ex-row[data-auto]');
      if(auto){ auto.querySelector('[name=extra_price]').value=R.lumber_cost; auto.querySelector('[name=extra_desc]').value=R.lumber_desc; }
      hint(); upd();
    }).catch(function(){});
  }
  function hint(){
    if(!R||!rhint) return;
    rhint.innerHTML=n(rp.value)!==R.roof_cost?'По расчёту '+fmt(R.roof_cost)+' · <a href="#" id="ct-roof-reset">подставить</a>':'';
    var x=document.getElementById('ct-roof-reset'); if(x) x.onclick=function(ev){ev.preventDefault();delete rp.dataset.manual;rp.value=R.roof_cost;hint();upd();};
  }
  rp.addEventListener('input',function(){rp.dataset.manual=1;hint();});
  if(rp.value) rp.dataset.manual=1;
  document.getElementById('ct-lum-add').addEventListener('click',function(){
    if(!R) return;
    var row=[].filter.call(rows.querySelectorAll('.ex-row'),function(r){return r.querySelector('[name=extra_kind]').value==='lumber';})[0];
    if(!row){ var d=document.createElement('div'); d.innerHTML=tpl.replace('__K__','lumber'); row=d.firstElementChild; row.querySelector('[name=extra_name]').value='Пиломатериалы'; rows.appendChild(row); }
    row.dataset.auto='1'; row.querySelector('[name=extra_price]').value=R.lumber_cost; row.querySelector('[name=extra_desc]').value=R.lumber_desc; upd();
  });
  rows.addEventListener('input',function(ev){ var r=ev.target.closest('.ex-row'); if(r&&(ev.target.name==='extra_price'||ev.target.name==='extra_desc')) delete r.dataset.auto; });
  price.addEventListener('input',function(){price.dataset.manual=1;upd();});
  adv.addEventListener('input',function(){adv.dataset.manual=1;upd();});
  f.addEventListener('input',function(ev){
    if(ev.target.name&&ev.target.name.indexOf('rc_')===0){ clearTimeout(rt); rt=setTimeout(rcalc,350); return; }
    if(ev.target!==price&&ev.target!==adv) upd();
  });
  f.addEventListener('change',function(ev){ if(ev.target.classList.contains('lp')){ clearTimeout(rt); rt=setTimeout(rcalc,50); } upd(); });
  document.getElementById('ct-roof').addEventListener('change',function(){document.getElementById('roof-box').hidden=!this.checked;upd();});
  document.querySelectorAll('[data-add]').forEach(function(b){b.addEventListener('click',function(){
    if(b.dataset.add==='lumber'&&R){ document.getElementById('ct-lum-add').click(); return; }
    var d=document.createElement('div'); d.innerHTML=tpl.replace('__K__',b.dataset.add);
    var row=d.firstElementChild; row.querySelector('[name=extra_name]').value=b.dataset.name;
    if(b.dataset.ph) row.querySelector('[name=extra_desc]').placeholder=b.dataset.ph;
    rows.appendChild(row); (b.dataset.name?row.querySelector('[name=extra_desc]'):row.querySelector('[name=extra_name]')).focus(); upd();
  });});
  rows.addEventListener('click',function(ev){var x=ev.target.closest('.ex-del'); if(x){x.parentNode.remove();upd();}});
  if(price.value && n(price.value)!==total()) price.dataset.manual=1;
  if(adv.value && n(adv.value)!==advAuto()) adv.dataset.manual=1;
  upd(); rcalc();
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
