"""Страница «Объявление для Авито»: параметры сруба → заголовки, текст, цена и фото для ручной публикации."""
from html import escape as e
from urllib.parse import urlencode

from kp.delivery import CITIES
from ui import page, panel
from ui_kp import DEFAULTS, _num, _radio

PRESETS = [('Баня 3×4', {'project_type': 'баня', 'length': '4', 'width': '3'}), ('Баня 4×4', {'project_type': 'баня', 'length': '4', 'width': '4'}),
           ('Баня 6×3', {'project_type': 'баня', 'length': '6', 'width': '3'}), ('Баня 6×4', {'project_type': 'баня', 'length': '6', 'width': '4'}),
           ('Баня 6×6', {'project_type': 'баня', 'length': '6', 'width': '6'}),
           ('Дом 8×8', {'project_type': 'дом', 'length': '8', 'width': '8', 'height': '2.7', 'diameter': '25-32'})]


def result_html(ad, error=''):
    if error:
        return f'<div class="err">{e(error)}</div>'
    titles = ''.join(
        f'<li><span>{e(t)}</span><small class="muted">{len(t)}/50</small><button type="button" class="btn sm" data-copy="{e(t)}">Копировать</button></li>'
        for t in ad['titles'])
    photos = ''.join(
        f'<a class="ad-ph" href="/ad/photo/{p}" download="{p}" title="Скачать"><img src="/ad/photo/{p}?w=240" alt="" loading="lazy">'
        f'<i>{i + 1}</i></a>' for i, p in enumerate(ad['photos']))
    zip_q = urlencode({'v': ad['variant']})
    price_s = f'{ad["price"]:,}'.replace(',', ' ')
    price_city = (f'<p class="muted small">С доставкой в {e(ad["city"])}: <b>{ad["price_city"]:,} ₽</b> — это уже написано в тексте.</p>'.replace(',', ' ')
                  if ad.get('price_city') else '')
    return f'''<div class="ad-block"><div class="ad-h">1. Заголовок <span class="muted small">выберите один</span></div><ul class="ad-titles">{titles}</ul></div>
<div class="ad-block"><div class="ad-h">2. Цена</div><div class="ad-price"><b>{price_s} ₽</b>
<button type="button" class="btn sm" data-copy="{ad["price"]}">Копировать</button></div>{price_city}</div>
<div class="ad-block"><div class="ad-h">3. Описание <span class="muted small" id="ad-len"></span></div>
<textarea id="ad-text" rows="16">{e(ad["text"])}</textarea>
<div class="row"><button type="button" class="btn primary" id="ad-copy-rich">Копировать с оформлением</button>
<button type="button" class="btn" data-copy-from="ad-text">Копировать простым текстом</button></div>
<details class="ad-prev-wrap" open><summary class="muted small">Как будет выглядеть с оформлением</summary><div class="ad-prev" id="ad-prev"></div></details>
<p class="muted small">Если Авито не сохранит жирный шрифт и списки при вставке — вставьте простым текстом и выделите разделы кнопками «Ж» и «Список» в редакторе Авито.</p></div>
<div class="ad-block"><div class="ad-h">4. Фото <span class="muted small">первое — обложка</span></div>
<div class="ad-photos">{photos}</div>
<a class="btn" href="/ad/photos.zip?{zip_q}">⬇ Скачать все {len(ad["photos"])} фото (ZIP)</a></div>'''


def ad_page(p, ad, me, csrf, error='', **kw):
    p = {**DEFAULTS, 'variant': '1', **{k: v for k, v in (p or {}).items() if v is not None}}
    cities = ''.join(f'<option value="{e(c)}"{" selected" if c == p.get("city") else ""}>{e(c)}</option>' for c in sorted(CITIES))
    presets = ''.join(f'<a class="chip" href="/avito-ad?{urlencode({**DEFAULTS, **v})}">{e(t)}</a>' for t, v in PRESETS)
    cut_opts = ''.join(f'<option value="{v}"{" selected" if p["cut_style"] == v else ""}>{t}</option>'
                       for v, t in (('чаша', 'В чашу'), ('дикий', 'Дикий стиль'), ('лапа', 'В лапу')))
    diam = ''.join(f'<option value="{v}"{" selected" if p["diameter"] == v else ""}>{t}</option>' for v, t in (('20-25', '20–25 см'), ('25-32', '25–32 см')))
    form = f'''<form method="get" action="/avito-ad" id="ad-form" class="kp">
<div class="tf-l">Быстрый выбор</div><div class="chips ad-presets">{presets}</div>
{_radio('project_type', p['project_type'], [('баня', 'Баня'), ('дом', 'Дом')])}
{_radio('floors', p['floors'], [('1', '1 этаж'), ('2', '2 этажа')])}
<div class="fields">{_num('length', p['length'], 'Длина, м')}{_num('width', p['width'], 'Ширина, м')}
{_num('height', p['height'], 'Высота стен 1 этажа, м')}<div class="if-2fl">{_num('height2', p['height2'], 'Высота стен 2 этажа, м')}</div>
{_num('ridge', p['ridge'], 'Рубленые фронтоны, м (0 — без)')}
<label>Бревно<select name="diameter">{diam}</select></label>
<label>Рубка<select name="cut_style">{cut_opts}</select></label>
<label class="check-row"><input type="checkbox" name="flat_crown" value="1"{" checked" if p["flat_crown"] else ""}> Первый венец в плоскость</label></div>
{_radio('partitions', p['partitions'] if p['partitions'] in ('no', '1', '2') else 'no', [('no', 'Без перегородок'), ('1', '1 перегородка'), ('2', '2 перегородки')])}
<div class="if-p2">{_radio('partitions2', p['partitions2'], [('same', '2 этаж: такие же'), ('none', '2 этаж: без перегородок')])}</div>
{_radio('extension_mode', p['extension_mode'], [('none', 'Без веранды'), ('veranda', 'Веранда'), ('overhang', 'Выносы')])}
<div class="if-side full">{_radio('extension_side', p.get('extension_side') or 'short', [('short', 'По короткой стене'), ('long', 'По длинной стене')])}</div>
<div class="fields"><div class="if-ver">{_num('veranda_length', p['veranda_length'], 'Длина веранды, м')}</div><div class="if-ver">{_num('veranda_width', p['veranda_width'], 'Ширина веранды, м')}</div>
<div class="if-ovh">{_num('overhang_length', p['overhang_length'], 'Длина выносов (каждого бревна), м')}</div></div>
<input type="hidden" name="delivery_mode" value="{"city" if p.get("city") else "pickup"}">
<div class="fields"><label class="full">Город для объявления (необязательно)<select name="city"><option value="">— без города —</option>{cities}</select></label></div>
<div class="tf-l">Вариант текста — для нескольких объявлений берите разные</div>
{_radio('variant', p['variant'], [('1', 'Вариант 1'), ('2', 'Вариант 2'), ('3', 'Вариант 3')])}
<noscript><button class="btn primary">Обновить</button></noscript>
<a class="btn primary wide mob ad-go" href="#ad-result">↓ К готовому объявлению</a></form>'''
    how = '''<ol class="av-steps"><li>На Авито: «Разместить объявление» → <b>Для дома и дачи → Ремонт и строительство → Готовые строения и срубы</b>.</li>
<li>Вставьте заголовок, описание и цену, загрузите фото из архива.</li>
<li><b>Не пишите в тексте телефон и ссылки</b> — Авито за это блокирует. Телефон указывается в отдельном поле при публикации.</li>
<li>Несколько объявлений — разные размеры и разные варианты текста, чтобы Авито не посчитало их дублями.</li></ol>'''
    body = (f'<div class="toolbar"><h1>Объявление для Авито</h1></div>'
            '<p class="hint">Выберите сруб — CRM посчитает цену по калькулятору и подготовит заголовок, текст и фото. Останется скопировать в Авито.</p>'
            f'<div class="grid2 ad"><div>{panel("Сруб для объявления", form, "А", "", "z-avito")}{panel("Как выложить", how, "?")}</div>'
            f'<div class="sticky-col">{panel("Готовое объявление", "<div id=ad-result>" + result_html(ad, error) + "</div>", "✓", "", "z-comm")}</div></div>')
    return page('Объявление для Авито', body, active='ad', csrf=csrf, user=me, **kw)
