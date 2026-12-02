(function () {
  var csrf = document.body.dataset.csrf;

  // быстрые кнопки: время задачи, текст задачи, причина отказа
  document.addEventListener('click', function (e) {
    var h = e.target.closest('[data-hist]');
    if (h) { filterHist(h); return; }
    var ti = e.target.closest('[data-tpl]');
    if (ti) { pickTpl(ti.dataset.tpl); return; }
    if (e.target.closest('#tpl-send')) { sendTpl(); return; }
    if (e.target.closest('#tpl-copy')) { copy(tplText.value).then(function () { toast('Текст скопирован'); }); return; }
    var mk = e.target.closest('[data-mark]');
    if (mk) { markTouch(mk.dataset.mark, 'wrote', ''); return; }
    var b = e.target.closest('.chip:not([data-toggle])');
    if (b) {
      var form = b.closest('form');
      if (!form) return;
      if (b.dataset.when) { form.querySelector('[name=due]').value = b.dataset.when; mark(b); }
      if (b.dataset.title) { var t = form.querySelector('[name=title]'); t.value = b.dataset.title; t.focus(); mark(b); }
      if (b.dataset.reason) { form.querySelector('[name=reason]').value = b.dataset.reason; mark(b); }
      return;
    }
    var mx = e.target.closest('[data-max-phone]');
    if (mx) {
      openMax(mx.dataset.maxPhone, mx.dataset.maxLink, mx.dataset.cid);
      return;
    }
    var cf = e.target.closest('[data-copy-from]');
    if (cf) { var src = document.getElementById(cf.dataset.copyFrom); copy(src.value).then(function () { toast(cf.dataset.toast || 'Скопировано — вставьте в Авито'); }); return; }
    var cp = e.target.closest('[data-copy]');
    if (cp) { copy(cp.dataset.copy).then(function () { toast(cp.classList.contains('tg-code') ? 'Код скопирован — вставьте его в чат с ботом' : 'Скопировано'); }); return; }
    var tg = e.target.closest('[data-toggle]');
    if (tg) {
      var box = document.getElementById(tg.dataset.toggle), info = document.getElementById('info-box');
      box.hidden = !box.hidden; if (info) info.hidden = !box.hidden;
      if (!box.hidden) { var f = box.querySelector('input:not([type=hidden])'); if (f) f.focus(); }
      return;
    }
    var o = e.target.closest('[data-open]');
    if (o) { var d = document.getElementById(o.dataset.open); if (d && d.showModal) d.showModal(); return; }
    var c = e.target.closest('[data-close]');
    if (c) { c.closest('dialog').close(); }
  });
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).catch(fallback);
    return Promise.resolve(fallback());
    function fallback() {
      var t = document.createElement('textarea'); t.value = text; t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.appendChild(t); t.select(); try { document.execCommand('copy'); } catch (x) {} t.remove();
    }
  }
  function toast(msg, long) {
    var t = document.getElementById('toast');
    if (!t) { t = document.createElement('div'); t.id = 'toast'; document.body.appendChild(t); }
    t.innerHTML = msg; t.className = 'show'; clearTimeout(t._h);
    t._h = setTimeout(function () { t.className = ''; }, long ? 7000 : 2200);
  }
  // MAX не умеет открывать чат по номеру: копируем номер и открываем MAX, дальше «Найти по номеру» → вставить
  function markBtn(cid) {
    return cid ? '<br><button type="button" class="toast-btn" data-mark="' + cid + '">✓ Отметить в истории: написали клиенту</button>' : '';
  }
  function openMax(phone, link, cid, noCopy) {
    if (link) {
      window.open(link, '_blank', 'noopener');
      if (cid) toast('Открыли профиль клиента в MAX.' + markBtn(cid), true);
      return;
    }
    window.open('https://web.max.ru/', '_blank', 'noopener');
    if (noCopy) return;
    copy(phone).then(function () {
      toast('<b>Номер ' + phone.replace(/[<>&]/g, '') + ' скопирован.</b><br>В MAX: «Контакты» → «+» → «Найти по номеру» → вставьте номер.' + markBtn(cid), true);
    });
  }
  function markTouch(cid, kind, text) {
    return fetch('/ui/touch/' + cid, {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF': csrf},
      body: JSON.stringify({kind: kind, text: text})
    }).then(function (r) { return r.json(); }).then(function (j) {
      if (j.ok) { toast('✓ В историю: ' + j.label.replace(/[<>&]/g, '')); setTimeout(function () { location.reload(); }, 1300); }
    }).catch(function () { toast('Не удалось сохранить — обновите страницу'); });
  }
  // история: фильтр по типу событий
  function filterHist(btn) {
    mark(btn);
    var g = btn.dataset.hist;
    document.querySelectorAll('.timeline .ev').forEach(function (li) { li.hidden = g !== 'all' && li.dataset.g !== g; });
  }
  // шаблоны сообщений
  var tplData = [], tplText = document.getElementById('tpl-text'), tplCur = null;
  try { tplData = JSON.parse((document.getElementById('tpl-data') || {}).textContent || '[]'); } catch (x) {}
  function pickTpl(id) {
    tplCur = tplData.filter(function (t) { return t.id === id; })[0];
    if (!tplCur || !tplText) return;
    tplText.value = tplCur.text;
    document.querySelectorAll('[data-tpl]').forEach(function (b) { b.classList.toggle('on', b.dataset.tpl === id); });
  }
  if (tplData.length) pickTpl(tplData[0].id);
  function sendTpl() {
    var b = document.getElementById('tpl-send');
    copy(tplText.value).then(function () {
      openMax(b.dataset.maxPhone, b.dataset.maxLink, null, true);
      var dlg = b.closest('dialog'); if (dlg) dlg.close();
      var phone = b.dataset.maxPhone.replace(/[<>&]/g, '');
      toast('<b>Текст скопирован.</b> ' + (b.dataset.maxLink ? 'Вставьте его в чат с клиентом.' :
        'В MAX найдите клиента по номеру ' + phone + ' («Контакты» → «+» → «Найти по номеру») и вставьте текст.') +
        '<br><button type="button" class="toast-btn" data-mark-tpl="1">✓ Отметить в истории: «' + (tplCur ? tplCur.title : '') + '»</button>', true);
    });
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest('[data-mark-tpl]') || !tplCur) return;
    var cid = document.getElementById('tpl-send').dataset.cid;
    markTouch(cid, tplCur.kind, tplCur.title);
  });
  function mark(b) {
    b.parentNode.querySelectorAll('.chip').forEach(function (x) { x.classList.remove('on'); });
    b.classList.add('on');
  }

  // доска: перетаскивание карточек между этапами
  var dragged = null;
  document.querySelectorAll('.card[draggable]').forEach(function (card) {
    card.addEventListener('dragstart', function (e) {
      dragged = card; card.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', card.dataset.id);
    });
    card.addEventListener('dragend', function () { card.classList.remove('dragging'); dragged = null; });
  });
  document.querySelectorAll('.col').forEach(function (col) {
    col.addEventListener('dragover', function (e) { if (dragged) { e.preventDefault(); col.classList.add('over'); } });
    col.addEventListener('dragleave', function (e) { if (!col.contains(e.relatedTarget)) col.classList.remove('over'); });
    col.addEventListener('drop', function (e) {
      e.preventDefault(); col.classList.remove('over');
      if (!dragged) return;
      var card = dragged, from = card.closest('.col'), stage = col.dataset.stage, reason = '';
      if (from === col) return;
      if (stage === 'lost') { reason = prompt('Причина отказа?', '') ; if (reason === null) return; }
      var list = col.querySelector('.cards'), empty = list.querySelector('.empty');
      if (empty) empty.remove();
      list.prepend(card);
      recount();
      fetch('/ui/stage/' + card.dataset.id, {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF': csrf},
        body: JSON.stringify({stage: stage, reason: reason})
      }).then(function (r) { if (!r.ok) throw 0; }).catch(function () { alert('Не удалось сохранить этап — обновите страницу.'); location.reload(); });
    });
  });
  function recount() {
    document.querySelectorAll('.col').forEach(function (col) {
      var n = col.querySelectorAll('.card').length;
      col.querySelector('.cnt').textContent = n;
      if (!n && !col.querySelector('.empty')) col.querySelector('.cards').innerHTML = '<div class="empty">Пусто</div>';
    });
  }

  // телефон: чипы этапов листают доску к нужной колонке и подсвечиваются
  var board = document.querySelector('.board');
  document.querySelectorAll('.sn').forEach(function (a) {
    a.addEventListener('click', function (e) {
      e.preventDefault();
      var col = document.querySelector(a.getAttribute('href'));
      if (col && board) board.scrollTo({left: col.offsetLeft - board.offsetLeft, behavior: 'smooth'});
    });
  });
  if (board && document.querySelector('.sn')) {
    var hl = function () {
      var x = board.scrollLeft, best = null, d = 1e9;
      board.querySelectorAll('.col').forEach(function (c) { var k = Math.abs(c.offsetLeft - board.offsetLeft - x); if (k < d) { d = k; best = c.id; } });
      document.querySelectorAll('.sn').forEach(function (a) {
        var on = a.getAttribute('href') === '#' + best; a.classList.toggle('on', on);
        if (on && a.scrollIntoView) a.parentNode.scrollTo({left: a.offsetLeft - 12, behavior: 'smooth'});
      });
    };
    board.addEventListener('scroll', function () { clearTimeout(board._t); board._t = setTimeout(hl, 80); });
    hl();
  }

  // настройки: ждём подключения Telegram и сразу показываем результат
  if (document.getElementById('tg-box')) {
    var tgPoll = setInterval(function () {
      fetch('/ui/tg-status', {credentials: 'same-origin'}).then(function (r) { return r.json(); }).then(function (j) {
        if (j.linked) { clearInterval(tgPoll); location.href = '/settings?ok=' + encodeURIComponent('✅ Telegram подключён!'); }
      }).catch(function () {});
    }, 3000);
    setTimeout(function () { clearInterval(tgPoll); var w = document.getElementById('tg-wait'); if (w) w.textContent = 'Если бот не ответил — обновите страницу и отправьте код ещё раз.'; }, 600000);
  }
  // клиент с Авито: разбор вставленной переписки
  var avChat = document.getElementById('av-chat');
  if (avChat) {
    var avT = null, touched = {};
    ['name', 'phone', 'object', 'city', 'link'].forEach(function (k) {
      var el = document.getElementById('av-' + k);
      el.addEventListener('input', function () { touched[k] = true; el.classList.remove('filled'); });
    });
    var run = function () {
      fetch('/ui/avito-parse', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF': csrf},
        body: JSON.stringify({text: avChat.value})}).then(function (r) { return r.json(); }).then(function (p) {
        var map = {name: p.name, phone: p.phone, object: p.object, city: p.city, link: p.chat_link || p.ad_link}, found = [];
        Object.keys(map).forEach(function (k) {
          var el = document.getElementById('av-' + k);
          if (touched[k]) return;
          el.value = map[k] || ''; el.classList.toggle('filled', !!map[k]);
          if (map[k]) found.push({name: 'имя', phone: 'телефон', object: 'объект', city: 'город', link: 'ссылку'}[k]);
        });
        document.getElementById('av-found').textContent = avChat.value.trim() ?
          (found.length ? '✓ Нашли: ' + found.join(', ') + '. Проверьте поля.' : 'Данные не распознаны — заполните поля вручную.') : '';
      }).catch(function () {});
    };
    avChat.addEventListener('input', function () { clearTimeout(avT); avT = setTimeout(run, 350); });
  }
  // объявление для Авито: пересчёт при изменении параметров
  var adForm = document.getElementById('ad-form');
  if (adForm) {
    var adT = null;
    var adVal = function (n) { var el = adForm.querySelector('[name="' + n + '"]:checked') || adForm.querySelector('[name="' + n + '"]'); return el ? el.value : ''; };
    var adVis = function () {
      var f2 = adVal('floors') === '2', ext = adVal('extension_mode');
      adForm.querySelectorAll('.if-2fl').forEach(function (el) { el.hidden = !f2; });
      adForm.querySelectorAll('.if-p2').forEach(function (el) { el.hidden = !(f2 && adVal('partitions') !== 'no'); });
      adForm.querySelectorAll('.if-ver').forEach(function (el) { el.hidden = ext !== 'veranda'; });
      adForm.querySelectorAll('.if-ovh').forEach(function (el) { el.hidden = ext !== 'overhang'; });
      adForm.querySelectorAll('.if-side').forEach(function (el) { el.hidden = ext !== 'veranda' && ext !== 'overhang'; });
      adForm.querySelector('[name=delivery_mode]').value = adVal('city') ? 'city' : 'pickup';
    };
    var adEsc = function (t) { return t.replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); };
    // текст → HTML для редактора Авито: заголовки разделов жирным, «•»-строки списком, первая цена жирным
    var adHtml = function (text) {
      var out = [], list = [], priceDone = false;
      var flush = function () { if (list.length) { out.push('<ul>' + list.map(function (li) { return '<li>' + li + '</li>'; }).join('') + '</ul>'); list = []; } };
      text.split('\n').forEach(function (raw) {
        var line = raw.trim();
        if (!line) { flush(); return; }
        var h = adEsc(line);
        if (!priceDone && /\d ₽/.test(h)) { h = h.replace(/(\d[\d\u00a0 ]*\d ₽)/, '<b>$1</b>'); priceDone = true; }
        if (/^[•\-–]\s*/.test(line)) { list.push(h.replace(/^[•\-–]\s*/, '')); return; }
        flush();
        if (line.length < 45 && /:$/.test(line)) out.push('<p><b>' + h + '</b></p>'); else out.push('<p>' + h + '</p>');
      });
      flush();
      return out.join('');
    };
    var adPrev = function () { var t = document.getElementById('ad-text'), p = document.getElementById('ad-prev'); if (t && p) p.innerHTML = adHtml(t.value); };
    var copyRich = function (html, plain) {
      if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write && window.isSecureContext) {
        return navigator.clipboard.write([new ClipboardItem({'text/html': new Blob([html], {type: 'text/html'}), 'text/plain': new Blob([plain], {type: 'text/plain'})})])
          .catch(function () { return legacyRich(html); });
      }
      return Promise.resolve(legacyRich(html));
    };
    var legacyRich = function (html) {
      var d = document.createElement('div'); d.contentEditable = 'true'; d.innerHTML = html;
      d.style.position = 'fixed'; d.style.left = '-9999px'; document.body.appendChild(d);
      var r = document.createRange(); r.selectNodeContents(d); var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
      try { document.execCommand('copy'); } catch (x) {} s.removeAllRanges(); d.remove();
    };
    document.addEventListener('click', function (ev) {
      if (!ev.target.closest('#ad-copy-rich')) return;
      var t = document.getElementById('ad-text');
      copyRich(adHtml(t.value), t.value).then(function () { toast('Скопировано с оформлением — вставьте в описание на Авито'); });
    });
    var adLen = function () { var t = document.getElementById('ad-text'), l = document.getElementById('ad-len'); if (t && l) l.textContent = t.value.length + ' / 7500 знаков'; };
    var adRun = function () {
      adVis();
      var q = new URLSearchParams(new FormData(adForm)); q.set('partial', '1');
      fetch('/avito-ad?' + q.toString(), {credentials: 'same-origin'}).then(function (r) { return r.text(); }).then(function (h) {
        document.getElementById('ad-result').innerHTML = h; adLen(); adPrev();
        q.delete('partial'); if (history.replaceState) history.replaceState(null, '', '/avito-ad?' + q.toString());
      });
    };
    adForm.addEventListener('input', function () { adVis(); clearTimeout(adT); adT = setTimeout(adRun, 400); });
    adForm.addEventListener('change', function () { clearTimeout(adT); adT = setTimeout(adRun, 50); });
    adForm.addEventListener('submit', function (ev) { ev.preventDefault(); adRun(); });
    document.addEventListener('input', function (ev) { if (ev.target.id === 'ad-text') { adLen(); adPrev(); } });
    adVis(); adLen(); adPrev();
  }
  // flash-сообщение исчезает, параметр ok убираем из адреса
  var f = document.querySelector('.flash');
  if (f) {
    setTimeout(function () { f.style.transition = 'opacity .4s'; f.style.opacity = '0'; setTimeout(function () { f.remove(); }, 400); }, 3500);
    if (history.replaceState) { var u = new URL(location.href); u.searchParams.delete('ok'); history.replaceState(null, '', u.pathname + u.search); }
  }
})();

// пиломатериалы: части «крыша / пол / потолок» и итог (КП и договор)
window.lumberHtml = function (R) {
  var f = function (x, d) { return Number(x).toLocaleString('ru-RU', {minimumFractionDigits: d || 0, maximumFractionDigits: d || 0}); };
  var m = function (n) { return f(Math.round(n)) + ' ₽'; };
  var parts = (R.groups || []).map(function (g) {
    var t = g.name + ' ' + f(g.m3, 2) + ' м³' + (g.own ? ' (своё)' : '');
    return g.on ? t : '<s>' + t + '</s>';
  }).join(' · ');
  var none = (R.groups || []).every(function (g) { return !g.on; });
  if (R.lumber_own) return (parts ? parts + '<br>' : '') + 'Сумма указана вручную: <b>' + m(R.lumber_cost) + '</b>';
  if (none && !/вручную/.test(R.m3_src)) return parts + '<br>Ничего не выбрано — отметьте, что считать.';
  return (parts ? parts + '<br>' : '') + '<b>' + f(R.m3, 2) + ' м³</b> (' + R.m3_src + ') × ' + f(R.lumber_price) + ' ₽ = <b>' + m(R.lumber_cost) + '</b>';
};
// галочки частей пиломатериалов → скрытое поле lumber_parts
document.addEventListener('change', function (e) {
  if (!e.target.classList || !e.target.classList.contains('lp')) return;
  var row = e.target.closest('.lp-row'), h = row.querySelector('input[type=hidden]');
  var on = [].map.call(row.querySelectorAll('.lp:checked'), function (x) { return x.value; });
  h.value = on.length ? on.join(',') : 'none';
}, true);

// ---------------------------------------------------------------- КП: калькулятор для сотрудников
(function () {
  var form = document.getElementById('kp-form');
  if (!form) return;
  var csrf = document.body.dataset.csrf;
  var tbody = document.querySelector('#items tbody'), totalEl = document.getElementById('total'), errEl = document.getElementById('kp-error');
  var init = JSON.parse(document.getElementById('kp-init').textContent || '{}');
  var rows = (init.items || []).map(function (r) { return {label: r[0], amount: r[1], on: true, custom: !!r[2]}; });
  // сборка — 30 % от сруба (стены, венец, выносы, фронтоны, веранда — только включённые в КП), пока её не поменяли руками
  var ASM_BASE = /^(Стены|Первый венец|Выносы|Рубленые фронтоны|Веранда)/;
  function asmFix() {
    var a = rows.filter(function (r) { return /^Сборка/.test(r.label) && !r.custom; })[0];
    if (!a || a.own) return false;
    var v = Math.round(rows.reduce(function (s, r) { return s + (r.on && ASM_BASE.test(r.label) ? (+r.amount || 0) : 0); }, 0) * 0.3);
    if (a.amount === v) return false;
    a.amount = v; a.calc = v; return true;
  }
  var PARAMS = ['project_type', 'floors', 'length', 'width', 'height', 'height2', 'ridge', 'diameter', 'cut_style', 'flat_crown', 'partitions',
                'partition_length', 'partitions2', 'extension_mode', 'extension_side', 'veranda_length', 'veranda_width', 'overhang_length', 'delivery_mode', 'city', 'distance',
                'roof_ridge', 'roof_over', 'roof_rate', 'roof_area', 'roof_sum', 'lumber_price', 'lumber_m3', 'lumber_sum',
                'lumber_parts', 'lumber_m3_roof', 'lumber_m3_floor', 'lumber_m3_ceiling',
                'door', 'door_w', 'door_h', 'win_n', 'win1', 'win2', 'win3', 'win4', 'win_w', 'win_h', 'roof_type', 'roof_ver', 'ver_floor', 'ver_warm', 'st_own', 'finish'];
  var ROOF = 'Кровельные работы', LUMBER = 'Пиломатериалы', roofData = null;
  function fnum(x, d) { return Number(x).toLocaleString('ru-RU', {minimumFractionDigits: d || 0, maximumFractionDigits: d || 0}); }
  function roofRender(R) {
    roofData = R; var rr = document.getElementById('roof-r'), rl = document.getElementById('roof-l'); if (!rr || !R) return;
    document.getElementById('roof-sum').textContent = fmt(R.roof_cost);
    document.getElementById('lumber-sum').textContent = fmt(R.lumber_cost);
    var tn = document.getElementById('roof-tname'); if (tn && R.type_name) tn.textContent = R.type_name;
    var cover = R.cover ? '<b>' + esc(R.cover) + '</b> · под крышей ' + fnum(R.roof_L, 2) + ' × ' + fnum(R.roof_W, 2) + ' м<br>' : '';
    var area = R.area_own ? 'Площадь крыши (своя): <b>' + fnum(R.area, 2) + ' м²</b>'
      : cover + 'Площадь крыши = ' + (R.shed ? '1 скат' : '2 ската') + ' × ' + fnum(R.slope, 2) + ' м × ' + fnum(R.length, 2) + ' м = <b>' + fnum(R.area, 2) + ' м²</b>' +
        '<br><span>' + (R.shed ? 'скат — от края до края со свесами (подъём ' + fnum(R.rise, 2) + ' м' : 'скат — от края свеса до конька (конёк ' + fnum(R.rise, 2) + ' м') +
        ', свес ' + fnum(R.over, 2) + ' м); длина — ' + (R.shed ? 'вдоль ската' : 'по коньку') + ' со свесами</span>';
    rr.innerHTML = area + '<br>' + (R.roof_own ? 'Сумма указана вручную: <b>' + fmt(R.roof_cost) + '</b>'
      : fnum(R.area, 2) + ' м² × ' + fnum(R.rate) + ' ₽ = <b>' + fmt(R.roof_cost) + '</b>');
    rl.innerHTML = lumberHtml(R);
    rr.classList.remove('muted'); rl.classList.remove('muted');
    var changed = false;
    rows.forEach(function (r) {
      if (r.custom && r.label === ROOF && r.amount !== R.roof_cost) { r.amount = R.roof_cost; changed = true; }
      if (r.custom && r.label === LUMBER && r.amount !== R.lumber_cost) { r.amount = R.lumber_cost; changed = true; }
    });
    if (changed) render();
  }
  function addFixed(label, amount) {
    if (!roofData) return;
    var ex = rows.filter(function (r) { return r.label === label; })[0];
    if (ex) { ex.amount = amount; ex.on = true; } else rows.push({label: label, amount: amount, on: true, custom: true});
    render();
  }
  function val(n) {
    var el = form.querySelector('[name="' + n + '"]'); if (!el) return '';
    if (el.type === 'radio') { el = form.querySelector('[name="' + n + '"]:checked'); return el ? el.value : ''; }
    if (el.type === 'checkbox') return el.checked ? '1' : '';
    return el.value;
  }
  function fmt(n) { var s = Math.abs(Math.round(n)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' '); return (n < 0 ? '− ' : '') + s + ' ₽'; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); }
  function render() {
    tbody.innerHTML = rows.map(function (r, i) {
      return '<tr class="' + (r.on ? '' : 'off') + '"><td><input type="checkbox" data-i="' + i + '" data-k="on"' + (r.on ? ' checked' : '') + ' title="Включить в КП"></td>' +
        '<td><input data-i="' + i + '" data-k="label" value="' + esc(r.label) + '" maxlength="90"></td>' +
        '<td><input data-i="' + i + '" data-k="amount" value="' + r.amount + '" inputmode="numeric" class="num' + (r.own ? ' own' : '') + '"' +
        (r.own ? ' title="Своя сумма — пересчёт её не меняет. По формуле: ' + fmt(r.calc || 0) + '"' : '') + '></td>' +
        '<td>' + (r.custom ? '<button type="button" class="x" data-del="' + i + '" title="Удалить">×</button>'
          : r.own ? '<button type="button" class="x" data-undo="' + i + '" title="Вернуть по формуле: ' + fmt(r.calc || 0) + '">↺</button>' : '') + '</td></tr>';
    }).join('') || '<tr><td colspan="4" class="muted">Задайте размеры — позиции появятся здесь.</td></tr>';
    total();
  }
  function total() {
    var t = rows.reduce(function (s, r) { return s + (r.on ? (+r.amount || 0) : 0); }, 0);
    totalEl.textContent = rows.length ? fmt(t) : '—';
  }
  tbody.addEventListener('input', function (e) {
    var i = e.target.dataset.i, k = e.target.dataset.k; if (i === undefined) return;
    if (k === 'on') { rows[i].on = e.target.checked; e.target.closest('tr').classList.toggle('off', !e.target.checked); }
    else if (k === 'amount') {
      rows[i].amount = parseInt(e.target.value.replace(/[^\d-]/g, ''), 10) || 0;
      if (!rows[i].custom) { rows[i].own = true; e.target.classList.add('own'); }
    }
    else rows[i][k] = e.target.value;
    if (k !== 'label' && asmFix()) {   // поменяли сруб — сборка пересчиталась; обновим только её поле
      rows.forEach(function (r, j) { if (/^Сборка/.test(r.label)) { var el = tbody.querySelector('input[data-i="' + j + '"][data-k=amount]'); if (el && el !== e.target) el.value = r.amount; } });
    }
    total();
  });
  tbody.addEventListener('click', function (e) {
    var d = e.target.dataset.del, u = e.target.dataset.undo;
    if (d !== undefined) { rows.splice(+d, 1); asmFix(); render(); }
    if (u !== undefined) { var r = rows[+u]; r.own = false; r.amount = r.calc || 0; asmFix(); render(); }
  });
  document.getElementById('add-row').onclick = function () { rows.push({label: 'Дополнительно', amount: 0, on: true, custom: true}); render(); focusLast(); };
  document.getElementById('add-discount').onclick = function () { rows.push({label: 'Скидка', amount: -10000, on: true, custom: true}); render(); focusLast(); };
  document.getElementById('recalc').onclick = function () { calc(true); };
  var ar = document.getElementById('add-roof'), al = document.getElementById('add-lumber');
  if (ar) ar.onclick = function () { addFixed(ROOF, roofData && roofData.roof_cost); };
  if (al) al.onclick = function () { addFixed(LUMBER, roofData && roofData.lumber_cost); };

  function focusLast() { var ins = tbody.querySelectorAll('input[data-k=label]'); if (ins.length) ins[ins.length - 1].select(); }

  var timer = null, seq = 0;
  function calc(force, modelOnly) {
    var body = {}; PARAMS.forEach(function (n) { body[n] = val(n); });
    var my = ++seq;
    fetch('/kp/calc', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF': csrf}, body: JSON.stringify(body)})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (my !== seq) return;
        if (!d.ok) { errEl.textContent = d.error || 'Проверьте параметры'; errEl.hidden = false; return; }
        errEl.hidden = true;
        model(d); staff(d); roofRender(d.roof);
        if (modelOnly) return;
        // свои суммы и снятые галочки сохраняем; «Пересчитать по формулам» (force) — всё по расчёту
        var custom = rows.filter(function (r) { return r.custom; }), old = {};
        rows.forEach(function (r) { if (!r.custom) old[r.label] = r; });
        rows = d.items.map(function (it) {
          var o = old[it[0]], r = {label: it[0], amount: it[1], calc: it[1], on: true, custom: false};
          if (o && !force) { r.on = o.on; if (o.own) { r.own = true; r.amount = o.amount; } }
          return r;
        }).concat(custom);
        asmFix();
        render();
      }).catch(function () { errEl.textContent = 'Нет связи с сервером'; errEl.hidden = false; });
  }
  // 3D-модель: картинка (рисуется на сервере ~5 с) и ссылка для клиента
  var mImg = document.getElementById('kp-model'), mWait = document.getElementById('kp-model-wait'), lastQ = '', mTimer = null;
  function model(d) {
    if (!d.model_q || !mImg) return;
    document.getElementById('kp-link').value = d.model_url;
    document.getElementById('kp-copy').dataset.copy = d.model_url;
    document.getElementById('kp-open').href = d.model_url;
    if (d.model_q === lastQ) return;
    lastQ = d.model_q; clearTimeout(mTimer);
    mWait.textContent = 'Рисуем модель…'; mWait.hidden = false; mImg.classList.add('busy');
    mTimer = setTimeout(function () {
      var q = lastQ, im = new Image();
      im.onload = function () { if (q !== lastQ) return; mImg.src = im.src; mImg.hidden = false; mWait.hidden = true; mImg.classList.remove('busy'); };
      im.onerror = function () { if (q === lastQ) mWait.textContent = 'Не получилось нарисовать модель'; };
      im.src = '/kp/model.png?' + q;
    }, 700);
  }
  // 3D «для нас»: встроенная вращаемая модель; новые параметры — сообщением, без перезагрузки (камера остаётся)
  // пока модель внутри ещё грузится, изменения не теряются: как только она готова — получит последние параметры
  // 3D «На весь экран» открывается отдельной вкладкой и тоже получает все изменения формы
  var stQ = '', stTimer = null, stReady = false, stWin = null;
  function stSend() {
    var fr = document.getElementById('kp-st-frame'), m = {type: 'staff3d-q', q: stQ};
    if (!stQ) return;
    if (fr && stReady && fr.contentWindow) fr.contentWindow.postMessage(m, location.origin);
    if (stWin && !stWin.closed) stWin.postMessage(m, location.origin);
  }
  window.addEventListener('message', function (e) {
    if (e.origin !== location.origin || !e.data) return;
    var fr = document.getElementById('kp-st-frame');
    if (e.data.type === 'staff3d-ready') {
      if (fr && e.source === fr.contentWindow) { stReady = true; var w = document.getElementById('kp-st-wait'); if (w) w.hidden = true; }
      if (e.data.q !== stQ && stQ && e.source) e.source.postMessage({type: 'staff3d-q', q: stQ}, location.origin);
    } else if (e.data.type === 'staff3d-own') {   // свои значения из 3D-конструктора — сохраняются в КП (на суммы не влияют)
      var h = form.querySelector('[name="st_own"]');
      if (h && h.value !== e.data.own) { h.value = e.data.own; h.dispatchEvent(new Event('input', {bubbles: true})); }
    }
  });
  var stOpen = document.getElementById('kp-st-open');
  if (stOpen) stOpen.addEventListener('click', function (e) {
    e.preventDefault(); stWin = window.open(stOpen.href, 'staff3d');
  });
  // выбрали веранду или выносы, а длина пустая — подставляем 2 м, чтобы расчёт и 3D сразу обновились
  form.addEventListener('change', function (e) {
    if (e.target.name !== 'extension_mode') return;
    var f = {veranda: 'veranda_length', overhang: 'overhang_length'}[e.target.value];
    var el = f && form.querySelector('[name="' + f + '"]');
    if (el && !String(el.value).trim()) el.value = '2';
  }, true);
  function staff(d) {
    var fr = document.getElementById('kp-st-frame');
    if (!d.staff_q || !fr || d.staff_q === stQ) return;
    stQ = d.staff_q; clearTimeout(stTimer);
    var op = document.getElementById('kp-st-open'); if (op) { op.href = '/kp/3d?' + d.staff_q; op.hidden = false; }
    if (!fr.getAttribute('src')) { fr.src = '/kp/3d?embed=1&' + stQ; return; }
    stTimer = setTimeout(stSend, 200);
  }
  // каждое окно — на своей стене: выбрали занятую стену — окна меняются местами; добавили окно — ему свободная стена
  var WALLS = ['lf', 'lb', 'sf', 'sb'];
  function winSel(i) { return form.querySelector('[name="win' + i + '"]'); }
  for (var wi0 = 1; wi0 <= 4; wi0++) { var ws0 = winSel(wi0); if (ws0) ws0.dataset.prev = ws0.value; }
  function winFix(changed) {
    var n = Math.min(+val('win_n') || 0, 4), used = {};
    if (changed) {
      var me = winSel(changed);
      for (var i = 1; i <= n; i++) {
        var o = winSel(i);
        if (i !== changed && o && o.value === me.value) { o.value = me.dataset.prev || o.value; o.dataset.prev = o.value; }
      }
      me.dataset.prev = me.value;
    }
    for (var j = 1; j <= n; j++) {
      var s = winSel(j); if (!s) continue;
      if (used[s.value]) { s.value = WALLS.filter(function (w) { return !used[w]; })[0] || s.value; s.dataset.prev = s.value; }
      used[s.value] = 1;
    }
  }
  form.addEventListener('change', function (e) {
    var m = /^win([1-4])$/.exec(e.target.name || '');
    if (m) winFix(+m[1]); else if (e.target.name === 'win_n') winFix(0);
  });
  function vis() {
    var wn = +val('win_n') || 0; for (var wi = 1; wi <= 4; wi++) show('.if-w' + wi, wi <= wn);
    show('.if-door', !!val('door'));
    var f2 = val('floors') === '2', p = val('partitions'), ext = val('extension_mode'), dm = val('delivery_mode');
    show('.if-2fl', f2); show('.if-pcustom', p === 'custom'); show('.if-p2', f2 && p !== 'no');
    show('.if-ver', ext === 'veranda'); show('.if-ovh', ext === 'overhang'); show('.if-side', ext === 'veranda' || ext === 'overhang'); show('.if-city', dm === 'city'); show('.if-km', dm === 'manual');
    var cm = form.querySelector('[name=client_mode]:checked'); var nc = document.getElementById('new-client');
    if (nc && cm) nc.hidden = cm.value !== 'new';
  }
  function show(sel, on) { form.querySelectorAll(sel).forEach(function (el) { el.hidden = !on; }); }
  form.addEventListener('input', function (e) {
    if (e.target.closest('#items') || e.target.name === 'note' || /^client|source/.test(e.target.name || '')) { vis(); return; }
    vis(); clearTimeout(timer); timer = setTimeout(calc, 350);
  });
  form.addEventListener('change', function (e) { if (e.target.type === 'radio' || e.target.tagName === 'SELECT' || e.target.type === 'checkbox') form.dispatchEvent(new Event('input')); });
  form.addEventListener('submit', function (e) {
    var on = rows.filter(function (r) { return r.on; });
    if (!on.length) { e.preventDefault(); alert('Добавьте хотя бы одну позицию'); return; }
    var h = document.createElement('input'); h.type = 'hidden'; h.name = 'items_json';
    h.value = JSON.stringify(on.map(function (r) { return [r.label, +r.amount || 0, r.custom ? 1 : 0]; }));
    form.appendChild(h);
    var p = document.createElement('input'); p.type = 'hidden'; p.name = 'params_json';
    var body = {}; PARAMS.forEach(function (n) { body[n] = val(n); }); p.value = JSON.stringify(body); form.appendChild(p);
  });
  vis();
  if (rows.length) { render(); calc(false, true); } else calc();
  // открыли сохранённое КП: суммы, которые отличаются от расчёта, — свои (узнаем после первого расчёта)
  if (rows.length) {
    var first = true;
    fetch('/kp/calc', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF': csrf},
      body: JSON.stringify(PARAMS.reduce(function (o, k) { o[k] = val(k); return o; }, {}))})
      .then(function (r) { return r.json(); }).then(function (d) {
        if (!d.ok || !first) return; first = false;
        var m = {}; d.items.forEach(function (it) { m[it[0]] = it[1]; });
        var asmV = Math.round(rows.reduce(function (s, r) { return s + (r.on && ASM_BASE.test(r.label) ? (+r.amount || 0) : 0); }, 0) * 0.3);
        rows.forEach(function (r) {
          if (r.custom || !(r.label in m)) return;
          r.calc = m[r.label];
          if (/^Сборка/.test(r.label) ? +r.amount !== asmV : +r.amount !== m[r.label]) r.own = true;
        });
        render();
      }).catch(function () {});
  }
})();

// карточка клиента: показать текущий этап в ленте этапов (на телефоне лента прокручивается)
(function () {
  var s = document.querySelector('.stepper'), on = s && s.querySelector('.st.on');
  if (s && on && s.scrollWidth > s.clientWidth) s.scrollLeft = on.offsetLeft - s.clientWidth / 2 + on.clientWidth / 2;
})();
