"""Генератор объявлений для Авито: заголовки, текст, цена и подборка фото по параметрам сруба.

Правила текста (договорённости с заказчиком): без фундамента, без формул/количества брёвен/тарифов,
без «только топор», без слова «менеджер». Контакты и ссылки в текст не ставим — Авито за них блокирует.
"""
from pathlib import Path

from kp import service
from kp.calculator import CUT_STYLES, DIAMETER_LABELS
from kp.pdf_quote import _m

PHOTO_DIR = Path(__file__).parent / 'kp' / 'assets' / 'ad'
PHOTOS = sorted(p.name for p in PHOTO_DIR.glob('srub-*.jpg'))
TITLE_MAX = 50
CATEGORY = 'Для дома и дачи → Ремонт и строительство → Готовые строения и срубы'


def _acc(city):
    """«в Пензу», «в Саратов», «в Москву»."""
    if not city or ' ' in city or '-' in city:
        return city
    if city.endswith('а'):
        return city[:-1] + 'у'
    if city.endswith('я'):
        return city[:-1] + 'ю'
    return city


def _rub(n):
    return f'{int(round(n)):,}'.replace(',', ' ') + ' ₽'


def _parts_text(r):
    n = r.get('partition_count')
    if not r.get('partitions'):
        return ''
    if n == 1:
        return '1 внутренняя перегородка'
    if n == 2:
        return '2 внутренние перегородки'
    return 'внутренние перегородки по вашей планировке'


def build(params, variant=1):
    """params — значения формы (как у КП). variant 1–3 — разные тексты и порядок фото."""
    variant = variant if variant in (1, 2, 3) else 1
    p = dict(params)
    city = p.get('city') if p.get('delivery_mode') == 'city' else ''
    pickup = service.calculate({**p, 'delivery_mode': 'pickup'})
    city_r = service.calculate({**p, 'delivery_mode': 'city', 'city': city}) if city else None
    r = pickup
    kind = r.get('project_type', 'баня')
    gen = 'бани' if kind == 'баня' else 'дома'
    Kind = kind.capitalize()
    size = f'{_m(r["L"])}×{_m(r["W"])}'
    D = DIAMETER_LABELS.get(r['D'], r['D'])
    cut = CUT_STYLES.get(r.get('cut_style') or 'чаша', 'в чашу')
    cut_t = 'в диком стиле' if cut == 'дикий стиль' else cut
    two = int(r.get('floors', 1)) == 2
    ver = f'{_m(r["veranda_length"])}×{_m(r["veranda_width"])}' if r.get('veranda_length') else ''
    ovh = _m(r['overhang_length']) if r.get('overhang_length') else ''
    sd = ' у длинной стены' if r.get('extension_side') == 'long' else ''
    price = int(round(r['total']))

    # ---- заголовки (Авито: до 50 символов)
    titles = [f'Сруб {gen} {size} ручной рубки', f'Сруб {gen} {size} из бревна {D}', f'Сруб {gen} {size} {cut_t}']
    if ver:
        titles.insert(0, f'Сруб {gen} {size} с верандой {ver}')
    if two:
        titles.insert(0, f'Сруб {gen} {size} в 2 этажа')
    if city:
        titles.append(f'Сруб {gen} {size} с доставкой в {_acc(city)}')
    titles.append(f'{Kind} {size} — сруб ручной рубки')
    seen, out_titles = set(), []
    for t in titles:
        if len(t) <= TITLE_MAX and t not in seen:
            seen.add(t)
            out_titles.append(t)

    # ---- комплектация
    spec = [f'Сруб {size} м' + (', 2 этажа' if two else ''),
            (f'Высота стен: 1 этаж — {_m(r["H"])} м, 2 этаж — {_m(r["H2"])} м' if two else f'Высота стен — {_m(r["H"])} м'),
            f'Бревно диаметром {D}',
            f'Рубка {cut_t}']
    if r.get('ridge'):
        spec.append(f'Рубленые фронтоны высотой {_m(r["ridge"])} м')
    pt = _parts_text(r)
    if pt:
        spec.append(pt[:1].upper() + pt[1:] + (' (на обоих этажах)' if two and r.get('partitions2') else ''))
    if ver:
        spec.append(f'Веранда {ver} м{sd}')
    if ovh:
        spec.append(f'Выносы под навес — {ovh} м{sd}')
    if r.get('flat_crown'):
        spec.append('Первый венец в плоскость')
    spec.append('Сборка сруба')
    spec_txt = '\n'.join('• ' + s for s in spec)

    deliv = (f'Доставка в {_acc(city)} — {_rub(city_r["delivery"]["cost"])}, итого с доставкой {_rub(city_r["total"])}.' if city_r
             else 'Доставку посчитаем до вашего участка — напишите город или район.')
    cities = 'Пензу, Саратов, Самару, Саранск, Москву'
    why = ('• Опыт рубки — более 20 лет\n'
           '• Рубим вручную: топор и бензопила, аккуратная подгонка каждого венца\n'
           '• Рубим по вашим размерам и планировке — можно изменить длину, ширину, высоту, веранду\n'
           '• Приглашаем на производство — покажем готовые срубы и лес\n'
           f'• Доставляем срубы в {cities} и другие города')

    if variant == 1:
        text = (f'Сруб {gen} {size} ручной рубки от производителя «Громов Лес» (Никольск, Пензенская область).\n\n'
                f'Комплектация:\n{spec_txt}\n\n'
                f'Цена {_rub(price)} — за сруб в этой комплектации со сборкой. {deliv}\n\n'
                f'Почему выбирают нас:\n{why}\n\n'
                'Напишите нам в сообщения — пришлём фото и видео готовых работ и посчитаем ваш вариант.')
    elif variant == 2:
        text = (f'Нужен сруб {gen} {size}? Рубим вручную на своём производстве в Никольске Пензенской области.\n\n'
                f'Что входит:\n{spec_txt}\n\n'
                f'Стоимость — {_rub(price)}. {deliv}\n\n'
                f'Можно изменить размеры, диаметр бревна, тип рубки, добавить веранду или перегородки — пересчитаем быстро.\n\n'
                f'О нас:\n{why}\n\n'
                'Пишите в сообщения на Авито — ответим на вопросы и покажем, как мы работаем.')
    else:
        text = (f'«Громов Лес» — срубы ручной рубки. {Kind} {size}, бревно {D}, рубка {cut_t}.\n\n'
                f'{spec_txt}\n\n'
                f'Цена: {_rub(price)} со сборкой сруба. {deliv}\n\n'
                '• Более 20 лет рубим срубы бань и домов\n'
                '• Работаем по вашим размерам\n'
                '• Можно приехать и посмотреть готовые срубы\n'
                f'• Доставка в {cities} и по России\n\n'
                'Напишите в сообщения — подберём размеры и посчитаем стоимость под ваш участок.')

    k = (variant - 1) * 3
    photos = (PHOTOS[k:] + PHOTOS[:k])[:10]
    return {'titles': out_titles, 'text': text, 'price': price, 'price_city': int(round(city_r['total'])) if city_r else None,
            'city': city or '', 'photos': photos, 'category': CATEGORY, 'object': service.object_line(r), 'variant': variant}

