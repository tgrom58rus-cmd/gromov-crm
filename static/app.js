(function () {
  var csrf = document.body.dataset.csrf;

  // быстрые кнопки: время задачи, текст задачи, причина отказа
  document.addEventListener('click', function (e) {
    var b = e.target.closest('.chip');
    if (b) {
      var form = b.closest('form');
      if (b.dataset.when) { form.querySelector('[name=due]').value = b.dataset.when; mark(b); }
      if (b.dataset.title) { var t = form.querySelector('[name=title]'); t.value = b.dataset.title; t.focus(); mark(b); }
      if (b.dataset.reason) { form.querySelector('[name=reason]').value = b.dataset.reason; mark(b); }
      return;
    }
    var o = e.target.closest('[data-open]');
    if (o) { var d = document.getElementById(o.dataset.open); if (d && d.showModal) d.showModal(); return; }
    var c = e.target.closest('[data-close]');
    if (c) { c.closest('dialog').close(); }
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

  // flash-сообщение исчезает, параметр ok убираем из адреса
  var f = document.querySelector('.flash');
  if (f) {
    setTimeout(function () { f.style.transition = 'opacity .4s'; f.style.opacity = '0'; setTimeout(function () { f.remove(); }, 400); }, 3500);
    if (history.replaceState) { var u = new URL(location.href); u.searchParams.delete('ok'); history.replaceState(null, '', u.pathname + u.search); }
  }
})();
