"""Договор подряда на изготовление сруба (.docx) — формируется в CRM под конкретного клиента.

build_docx(data, r=None, items=None) -> bytes
  data  — поля формы (ФИО, паспорт, адреса, сроки, оплата и т. д.), см. FIELDS;
  r     — результат калькулятора (service.calculate) — из него — параметры сруба (п. 1.2);
  items — позиции КП [(название, сумма), ...] — цена договора.

Тексты пунктов — ниже, в одном месте. Правовая логика:
 * Заказчик — потребитель, поэтому ограничивать его права по Закону о защите прав потребителей нельзя
   (такие пункты ничтожны и штрафуются). Защищаемся иначе: точно описываем предмет и что в него НЕ входит,
   прямо перечисляем естественные свойства дерева и ручной рубки (это не недостатки), фиксируем крышу,
   правила эксплуатации (ст. 29 ЗоЗПП — за нарушение правил исполнитель не отвечает), приёмку по акту
   с фото/видео и правило о явных недостатках (ст. 720 ГК).
"""
import io
import re
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

EXECUTOR = {
    'short': 'ИП Громов О. Н.',
    'full': 'Индивидуальный предприниматель Громов Олег Николаевич',
    'ogrnip': '305582609800033',
    'inn': '582610004815',
    'account': '40802810848190000274',
    'bank': 'Пензенское отделение № 8624 ПАО Сбербанк',
    'bik': '045655635',
    'corr': '30101810000000000635',
    'city': 'Пензенская обл., г. Никольск',
    'phone': '+7 999 884-19-36',
    'sign': 'Громов О. Н.',
}

# поля формы: ключ → (подпись, обязательно)
FIELDS = [
    ('fio', 'ФИО заказчика полностью', True),
    ('birth', 'Дата рождения', True),
    ('passport', 'Паспорт: серия и номер', True),
    ('passport_by', 'Кем выдан', True),
    ('passport_date', 'Дата выдачи', True),
    ('reg_addr', 'Адрес регистрации', True),
    ('phone', 'Телефон заказчика', True),
    ('obj_addr', 'Адрес объекта (куда доставить / где собрать)', True),
    ('wood', 'Порода дерева', True),
    ('extra', 'Дополнительно к параметрам сруба (необязательно)', False),
    ('price', 'Цена договора, ₽', True),
    ('advance', 'Аванс, ₽', True),
    ('deadline', 'Срок изготовления (до даты)', True),
    ('shipment', 'Отгрузка / доставка (дата или месяц)', True),
    ('delivery_mode', 'Доставка', True),            # own | carrier | pickup
    ('delivery_cost', 'Стоимость доставки, ₽', False),
    ('assembly', 'Сборка на участке заказчика', False),  # '1' / ''
    ('roof', 'Кровля входит в договор', False),         # '1' / ''
    ('roof_type', 'Крыша: тип и форма', False),
    ('roof_more', 'Кровля: что ещё входит', False),
    ('roof_materials', 'Пиломатериалы для крыши', False),  # executor | customer
    ('roof_price', 'Стоимость кровельных работ, ₽', False),
    ('roof_deadline', 'Срок кровельных работ', False),
    ('number', 'Номер договора', True),
    ('date', 'Дата договора', True),
]

GREEN = RGBColor(0x24, 0x38, 0x2B)
BRONZE = RGBColor(0xB0, 0x7A, 0x3C)


# ------------------------------------------------------------------ числа прописью
_U = ['', 'один', 'два', 'три', 'четыре', 'пять', 'шесть', 'семь', 'восемь', 'девять']
_UF = ['', 'одна', 'две'] + _U[3:]
_T = ['десять', 'одиннадцать', 'двенадцать', 'тринадцать', 'четырнадцать', 'пятнадцать', 'шестнадцать',
      'семнадцать', 'восемнадцать', 'девятнадцать']
_D = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят', 'шестьдесят', 'семьдесят', 'восемьдесят', 'девяносто']
_H = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот', 'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']


def _plural(n, forms):
    n = abs(n) % 100
    if 10 < n < 20:
        return forms[2]
    n %= 10
    return forms[0] if n == 1 else forms[1] if 2 <= n <= 4 else forms[2]


def _triad(n, fem=False):
    h, rest = divmod(n, 100)
    out = [_H[h]]
    if 10 <= rest < 20:
        out.append(_T[rest - 10])
    else:
        d, u = divmod(rest, 10)
        out += [_D[d], (_UF if fem else _U)[u]]
    return [w for w in out if w]


def words(n):
    """120000 -> «сто двадцать тысяч»."""
    n = int(n)
    if n == 0:
        return 'ноль'
    mil, rest = divmod(n, 1_000_000)
    th, u = divmod(rest, 1000)
    out = []
    if mil:
        out += _triad(mil) + [_plural(mil, ('миллион', 'миллиона', 'миллионов'))]
    if th:
        out += _triad(th, True) + [_plural(th, ('тысяча', 'тысячи', 'тысяч'))]
    if u:
        out += _triad(u)
    return ' '.join(out)


_MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября',
           'ноября', 'декабря']


def date_words(s):
    """«29.11.2026» -> «29 ноября 2026 г.»; иначе как есть."""
    try:
        dt = datetime.strptime(s.strip(), '%d.%m.%Y')
    except ValueError:
        return s
    return f'{dt.day} {_MONTHS[dt.month - 1]} {dt.year} г.'


# Позиции КП, из которых состоит стоимость самого сруба (аванс — 30 % от неё)
NOT_SRUB = ('Доставка', 'Самовывоз', 'Сборка')


def srub_cost(items):
    return sum(int(a) for l, a in (items or []) if not str(l).startswith(NOT_SRUB))


# Аванс — 30 % от стен, фронтонов, веранды и выносов (по умолчанию; в форме договора набор позиций можно поменять)
ADV_PREFIX = ('Стены', 'Рубленые фронтоны', 'Веранда', 'Выносы')
# Сборка — 30 % от всего сруба (как в калькуляторе): стены, венец, выносы, фронтоны, веранда
ASM_PREFIX = ('Стены', 'Первый венец', 'Выносы', 'Рубленые фронтоны', 'Веранда')


def advance_base(items, labels=None):
    """База аванса: сумма выбранных позиций (labels) или стен + веранды + выносов."""
    if labels is not None:
        want = set(str(x) for x in labels)
        return sum(int(a) for l, a in (items or []) if str(l) in want)
    return sum(int(a) for l, a in (items or []) if str(l).startswith(ADV_PREFIX))


def assembly_auto(items):
    return int(round(sum(int(a) for l, a in (items or []) if str(l).startswith(ASM_PREFIX)) * 0.3))


def advance_for(srub):
    """30 % от стоимости сруба, округление до 1 000 ₽ вверх."""
    return -(-int(srub) * 30 // 100 // 1000) * 1000 if srub else 0


def money(n):
    n = int(n)
    return f"{n:,}".replace(',', ' ') + f' ({words(n)}) ' + _plural(n, ('рубль', 'рубля', 'рублей'))


def rub(n):
    return f"{int(n):,}".replace(',', ' ') + ' ₽'


def _m(x):
    return f'{float(x):g}'.replace('.', ',')


# ------------------------------------------------------------------ описание сруба из расчёта
def spec_line(r, data):
    """Параметры сруба одной строкой для п. 1.2."""
    from .calculator import CUT_STYLES, partition_label
    wood = (data.get('wood') or 'сосна').strip().lower()
    parts = []
    if r:
        floors = int(r.get('floors', 1))
        parts.append(f"{(r.get('project_type') or 'баня').lower()}, {floors} {'этаж' if floors == 1 else 'этажа'}")
        parts.append(f"размер {_m(r['L'])} × {_m(r['W'])} м по длине бревна")
        parts.append(f"высота стен 1 этажа {_m(r['H'])} м, 2 этажа {_m(r.get('H2') or r['H'])} м" if floors == 2
                     else f"высота стен {_m(r['H'])} м")
        parts.append(f"рубленые фронтоны высотой {_m(r['ridge'])} м" if r['ridge'] else 'без фронтонов')
        dia = {'20-25': '20–25 см', '25-32': '25–32 см'}.get(r['D'], r['D'])
        fin = 'под рубанок' if r.get('finish') == 'plane' else 'окорённое с сохранением луба'
        parts.append(f'бревно: {wood}, естественной влажности, {fin}, диаметр {dia}')
        if r.get('cut_style') in CUT_STYLES:
            parts.append(f"рубка {CUT_STYLES[r['cut_style']]}")
        if r.get('partitions'):
            pc = r.get('partition_count')
            part = f"{pc} шт. ({partition_label(pc, r['L'], r['W'])})" if pc else f"{_m(r.get('partition_length', 0))} м"
            if floors == 2:
                part += ' на каждом этаже' if r.get('partitions2', True) else ' только на 1 этаже'
            parts.append('рубленые перегородки: ' + part)
        else:
            parts.append('без перегородок')
        if r.get('veranda_length'):
            parts.append(f"рубленая веранда {_m(r['veranda_length'])} × {_m(r['veranda_width'])} м {'у длинной' if r.get('extension_side') == 'long' else 'у короткой'} стены"
                         + (' под тёплую (4 венца снизу)' if r.get('veranda_warm') else ''))
        elif r.get('overhang_length'):
            parts.append(f"выносы {_m(r['overhang_length'])} м (длина каждого бревна) {'у длинной' if r.get('extension_side') == 'long' else 'у короткой'} стены")
        parts.append('первый венец в плоскость' if r.get('flat_crown') else 'первый венец обычный')
    else:
        parts.append(f'бревно: {wood}, естественной влажности, окорённое')
    if (data.get('extra') or '').strip():
        parts.append('дополнительно: ' + data['extra'].strip().rstrip('.'))
    return '; '.join(parts)


def roof_area_line(data):
    """«Площадь крыши — 47,09 м²; стоимость — 1 800 ₽ за 1 м²» (если цена считалась по площади)."""
    try:
        a, r = float(str(data.get('roof_area') or 0).replace(',', '.')), int(float(str(data.get('roof_rate') or 0)))
    except ValueError:
        return ''
    if a <= 0 or r <= 0:
        return ''
    return (f'Площадь крыши — {format(round(a, 2), ".2f").replace(".", ",")} м², стоимость кровельных работ — '
            f'{rub(r)} за 1 м² площади крыши.')


def _roof_area_line(d):
    t = roof_area_line(d['raw'])
    return ' ' + t if t else ''


def roof_line(data):
    rows = [('тип', data.get('roof_type')), ('также входит', data.get('roof_more'))]
    return '; '.join(f'{k} — {str(v).strip()}' for k, v in rows if str(v or '').strip())


def _num(sec, items):
    """Нумерует пункты раздела: «5.1.», «5.2.»…; строки с отступом (а), б)…) не нумеруются."""
    out, i = [], 0
    for it in items:
        if it.startswith(('   ', '\x00')):
            out.append(it)
        else:
            i += 1
            out.append(f'{sec}.{i}. {it}')
    return out


def clauses(d):
    """Список (заголовок, [пункты]). d — подготовленные значения (prepare)."""
    asm, dm, roof, ex = d['assembly'], d['delivery_mode'], d['roof'], d['extras']
    works = ['изготавливает из своего материала сруб ручной рубки (далее — Сруб)']
    move = ('доставляет и собирает' if dm == 'own' and asm else 'доставляет' if dm == 'own' else 'собирает' if asm else '')
    if move:
        works.append(f"{move} его по адресу: {d['obj_addr']}")
    more = (['крышу (п. 5.1)'] if roof else []) + (['дополнительные работы (п. 1.3)'] if ex else [])
    if more:
        works.append('выполняет ' + ' и '.join(more))
    s1 = [f"Исполнитель {', '.join(works)}, а Заказчик принимает и оплачивает работу.",
          f"Параметры Сруба: {d['spec']}. Рубка ручная (топор, бензопила), под усадку, с маркировкой брёвен, на площадке "
          f"Исполнителя ({EXECUTOR['city']}); после изготовления Сруб разбирается для перевозки."]
    if ex:
        s1.append('Дополнительные работы и материалы: ' + '; '.join(
            x['name'][:1].lower() + x['name'][1:] + (f": {x['desc']}" if x['desc'] else '') + ' — ' +
            (rub(x['price']) if x['price'] else 'входит в цену') for x in ex) + '.')
    s1 += ['Всё, что не указано в Договоре, в цену не входит, в частности: ' + '; '.join(exclusions(d)) + '.',
           ('3D-модель Сруба (Приложение № 2) — пример и ориентир внешнего вида для ручной рубки. Обязательны параметры '
            'п. 1.2; форма, диаметр и рисунок отдельных брёвен, вид и длина выпусков, цвет древесины могут отличаться от '
            'модели и недостатком не являются.' if d.get('model') else
            'Изображения и 3D-модель Сруба носят иллюстративный характер: форма, рисунок и цвет отдельных брёвен могут '
            'от них отличаться.')]
    out = [('1. Предмет договора', _num(1, s1))]

    later, at_asm = [], []   # at_asm — то, что оплачивается в день окончания сборки
    if asm and d['assembly_cost']:
        at_asm.append(f"сборку — {money(d['assembly_cost'])}")
    if d['asm_extra_cost']:
        at_asm.append(f"{d['asm_extra_names']} (п. 1.3) — {money(d['asm_extra_cost'])}")
    if at_asm:
        later.append(', а также '.join(at_asm))
    if roof and d['roof_price']:
        later.append(f"кровельные работы — {money(d['roof_price'])}")
    dl_no = '2.6' if later else '2.5'   # номер пункта о доставке (идёт после п. об оплате)
    firm = (f'Цена твёрдая, кроме ориентировочной стоимости доставки (п. {dl_no}) и непредвиденных расходов '
            '(п. \x01UNF); в остальном цена меняется только по соглашению Сторон.' if dm == 'own' else
            'Цена твёрдая и меняется только по соглашению Сторон; непредвиденные расходы оплачиваются по п. \x01UNF.')
    s2 = ([f"Цена Договора — {money(d['price'])}, в том числе:", '\x00PRICE', '\x00C' + firm] if d['price_rows'] else
          [f"Цена Договора — {money(d['price'])}. {firm}"]) + [
          f"Аванс — {money(d['advance'])}" +
          ' — сразу после подписания Договора; аванс идёт на закупку леса под заказ.',
          f"Остаток{' (кроме сумм по п. 2.4)' if later else ''} в размере {money(d['before'])} Заказчик оплачивает после получения Сруба: в день " +
          ('его разгрузки на объекте' if dm == 'own' else 'погрузки Сруба в транспорт ' +
           ('перевозчика' if dm == 'carrier' else 'Заказчика') + ' на площадке Исполнителя') +
          '.' +
          (' До этой оплаты Исполнитель вправе не начинать сборку, срок сборки сдвигается на время задержки.' if asm else '')]
    if later:
        if len(later) > 1:
            s2.append('Заказчик оплачивает по факту выполнения:')
            s2.append(f'   а) {later[0]} — в день окончания сборки;')
            s2.append(f'   б) {later[1]} — в день окончания кровельных работ.')
        else:
            what = 'сборки' if at_asm else 'кровельных работ'
            s2.append(f'Заказчик оплачивает {later[0]} по факту выполнения: в день окончания {what}.')
    s2.append('\x00PAY')
    s2.append('Оплата — на расчётный счёт Исполнителя или наличными; оплата считается произведённой в день поступления '
              'денег Исполнителю. Право собственности на Сруб переходит к Заказчику после оплаты по п. 2.3.')
    if dm == 'own':
        s2.append('Доставку Исполнитель организует с привлечением стороннего перевозчика. Стоимость доставки в п. 2.1 — '
                  'ориентировочная (ст. 709 ГК РФ): она рассчитана по предварительному расстоянию и весу и уточняется по '
                  'фактическому километражу и итоговому весу (тоннажу) Сруба, а также при изменении тарифов перевозчика по '
                  'любым причинам, в том числе из-за роста цен на топливо и изменения экономической ситуации в стране. '
                  'Исполнитель за такое изменение стоимости не отвечает. Уточнённую стоимость Исполнитель сообщает Заказчику '
                  'до отгрузки (п. 9.1); разница (в большую или меньшую сторону) учитывается в остатке по п. 2.3. Если Заказчик '
                  'не согласен с уточнённой стоимостью, он вправе вывезти Сруб сам или своим перевозчиком — тогда стоимость '
                  'доставки исключается из цены Договора.')
        s2.append('Заказчик обеспечивает проезд длинномерного грузовика и площадку для разгрузки; '
                  'если проезда нет, разгрузка — в ближайшем доступном месте, а дополнительная техника и простой оплачиваются '
                  'Заказчиком.')
    elif dm == 'carrier':
        s2.append('Перевозку выполняет перевозчик (по просьбе Заказчика Исполнитель помогает его найти). Стоимость перевозки'
                  + (f" (ориентировочно {rub(d['delivery_cost'])})" if d['delivery_cost'] else '') +
                  ' в цену не входит, оплачивается перевозчику напрямую, и её изменение не меняет цену Договора.')
    else:
        s2.append('Самовывоз с площадки Исполнителя: погрузка — силами Исполнителя, перевозка — силами и за счёт Заказчика.')
    s2.append('Непредвиденные расходы. Если при выполнении Договора возникнет необходимость в работах, технике, '
              'материалах или услугах, которые не предусмотрены Договором и не могли быть учтены при его заключении, в '
              'том числе: дополнительная техника для разгрузки или подъёма брёвен, трактор или тягач при плохом подъезде к '
              'объекту, перенос места разгрузки или сборки, повторный выезд, простой бригады или транспорта по причинам, '
              'зависящим от Заказчика, изменения и дополнения по просьбе Заказчика, — Исполнитель до их выполнения '
              'сообщает Заказчику причину, состав и стоимость (п. 9.1). Согласованные расходы Заказчик оплачивает '
              'дополнительно к цене Договора по факту: в день выполнения работ (оказания услуг).')
    s2.append('Если Заказчик не согласен с непредвиденными расходами, Исполнитель вправе их не выполнять, а если без них '
              'исполнить Договор невозможно, — приостановить работы и отказаться от Договора по п. 8.4 с оплатой '
              'выполненной части работы и понесённых расходов (ст. 709, 716, 719 ГК РФ; ст. 33 Закона РФ «О защите прав '
              'потребителей»). Расходы, вызванные неисполнением Заказчиком его обязанностей по Договору (подъезд, '
              'площадка, доступ на объект, своевременная приёмка), Заказчик возмещает по фактическим затратам '
              '(ст. 406 ГК РФ).')
    unf = sum(1 for x in s2 if not x.startswith(('   ', '\x00'))) - 1   # номер пункта «Непредвиденные расходы»
    s2 = [x.replace('\x01UNF', f'2.{unf}') for x in s2]
    out.append(('2. Цена и оплата', _num(2, s2)))

    out.append(('3. Сроки', _num(3, [
        f"Изготовление — до {d['deadline']}; отгрузка — {d['shipment']}. Точную дату отгрузки Стороны согласуют не позднее "
        'чем за 7 дней.',
        'Сроки продлеваются на время задержки оплаты или других действий Заказчика, непреодолимой силы, распутицы, '
        'ограничений движения грузового транспорта и погоды, при которой работы невозможны.',
        'До отгрузки Сруб хранится у Исполнителя бесплатно. Если отгрузка задержана по причинам, зависящим от Заказчика, '
        'более чем на 30 дней, Исполнитель не отвечает за изменения древесины из-за увеличения срока хранения.',
    ])))

    out.append(('4. Качество и свойства древесины', _num(4, [
        'Заказчик уведомлён и согласен, что естественные свойства натурального бревна и ручной рубки не являются '
        'недостатками, в том числе:',
        '   а) разные диаметры брёвен в пределах п. 1.2, сбег, кривизна, овальность, неровности и следы инструмента;',
        '   б) сучки, трещины усушки, смоляные кармашки, выход смолы, изменение цвета, не снижающие прочность;',
        '   в) щели и зазоры между венцами и в соединениях из-за формы бревна, ручной подгонки, усушки и усадки — '
        'они устраняются конопаткой и не влияют на прочность Сруба;',
        '   г) усадка по высоте (обычно 5–10 % за 1–2 года), закручивание и смещение отдельных брёвен без нарушения '
        'целостности конструкции;',
        '   д) разная длина и форма выпусков и торцов.',
        _not_incl(d),
    ])))

    if roof:
        mats = ('Пиломатериалы для крыши — Исполнителя, их стоимость входит в цену Договора.' if d['roof_materials'] == 'executor' else
                'Пиломатериалы для крыши предоставляет Заказчик к началу работ; за их качество Исполнитель не отвечает, а при их нехватке '
                'или непригодности приостанавливает работы (ст. 716 ГК РФ), и срок продлевается.')
        rl = roof_line(d['raw'])
        s5 = ["Исполнитель выполняет на собранном Срубе кровельные работы — стропильную систему и обрешётку" + (f" ({rl})" if rl else '')
              + f'.{_roof_area_line(d)} {mats} Кровельное покрытие и его монтаж в Договор не входят и выполняются Заказчиком.',
              f"Срок кровельных работ — {d['roof_deadline']}; он продлевается на время осадков, сильного ветра и другой "
              'погоды, при которой работы на высоте небезопасны.',
              'Стропила устанавливаются с учётом усадки (скользящие опоры). Окна, двери и другие элементы, которые '
              'устанавливают третьи лица, также должны учитывать усадку. Повреждения от жёсткого крепления без учёта усадки '
              'или от неровного или непрочного основания не являются недостатками.',
              'Исполнитель не отвечает за протечки, так как кровельное покрытие выполняет Заказчик, а также за повреждения '
              'стропильной системы и обрешётки из-за механических повреждений, переделок, проходок и оборудования (дымоходы, '
              'антенны и т. п.), сделанных без его участия, неочищенного снега и наледи, стихийных явлений.',
              'Если перерыв между сборкой и кровельными работами возник по причинам, зависящим от Заказчика, укрытие Сруба '
              'на это время обеспечивает Заказчик.']
    else:
        s5 = ['Сруб передаётся без крыши: стропильная система и кровля в Договор не входят и выполняются Заказчиком '
              'самостоятельно или по отдельному соглашению с Исполнителем.',
              'Исполнитель не отвечает за намокание, гниение, плесень, поражение насекомыми, растрескивание, потемнение '
              'и деформацию Сруба, возникшие после передачи из-за отсутствия или несвоевременного устройства кровли, '
              'укрытия или защитной обработки.',
              'Крыша, окна и двери устраиваются с учётом усадки (скользящие опоры, обсада). Повреждения от жёсткого '
              'крепления без учёта усадки или от неровного или непрочного основания не являются недостатками Сруба.']
    s5.append('Исполнитель не отвечает за недостатки, возникшие из-за нарушения Памятки (Приложение № 1), действий '
              'третьих лиц или непреодолимой силы.')
    seen = set()
    for x in ex:
        text = EXTRA_KINDS[x['kind']][2]
        if text and x['kind'] not in seen:
            seen.add(x['kind'])
            s5.append(text)
    t5 = '5. Крыша, дополнительные работы, эксплуатация' if any(EXTRA_KINDS[x['kind']][2] for x in ex) else \
        '5. Крыша и эксплуатация'
    out.append((t5, _num(5, s5)))

    acts = []
    if asm:
        acts.append('сборка')
    if roof:
        acts.append('кровельные работы')
    if ex:
        acts.append('дополнительные работы')
    s6 = ['Сруб принимается при получении (п. 2.3): Стороны подписывают акт приёмки Сруба. Если Заказчик отказывается '
          'подписать акт, он в тот же день письменно указывает причины (в акте или по п. 9.1); иначе Сруб считается '
          'принятым.',
          'До разборки Заказчик вправе осмотреть Сруб на площадке Исполнителя лично или по фото и видео (п. 9.1).',
          ((('Сборка выполняется на подготовленном Заказчиком ровном и прочном основании с подъездом. ' if asm else '') +
            (', '.join(acts[:-1]) + ' и ' + acts[-1] if len(acts) > 1 else acts[0]).capitalize() +
            (' принимаются по актам' if len(acts) > 1 or acts[0].endswith('ы') else ' принимается по акту') +
            ' после выполнения в том же порядке (п. 6.1).') if acts else
           'Отдельные акты на другие работы не требуются.'),
          'Риск случайной гибели или повреждения Сруба переходит к Заказчику с даты приёмки (п. 6.1).']
    out.append(('6. Приёмка', _num(6, s6)))

    s7 = ['Гарантийный срок на Сруб и работы по Договору Исполнитель не устанавливает. Требования о недостатках '
          'Заказчик вправе предъявить в сроки, установленные законом, если докажет, что недостаток возник до приёмки '
          'работы или по причинам, возникшим до этого момента.',
          'Исполнитель не отвечает за недостатки, возникшие после приёмки, в том числе из-за: свойств древесины и ручной '
          'рубки (раздел 4); ' + ('' if roof else 'отсутствия кровли, ') + 'отсутствия защитной обработки, нарушения '
          'Памятки' + (', переделки крыши третьими лицами' if roof else '') + '; недостатков основания; разборки, '
          'перемещения, сборки и переделки Сруба третьими лицами; повреждений при перевозке и разгрузке перевозчиком или '
          'Заказчиком; естественного износа.',
          'Недостатки, за которые отвечает Исполнитель, устраняются бесплатно в согласованный срок, но не более 45 дней '
          'с даты требования. Исполнитель вправе осмотреть Сруб, а при споре о причинах недостатка — провести экспертизу.']
    out.append(('7. Недостатки работы', _num(7, s7)))
    out.append(('8. Ответственность и отказ от Договора', _num(8, [
        'Стороны отвечают по законодательству РФ. За просрочку оплаты Заказчик платит пени 0,1 % от неоплаченной суммы '
        'за каждый день.',
        'Исполнитель не отвечает за просрочку, вызванную Заказчиком, привлечёнными им лицами или обстоятельствами п. 3.2.',
        'Заказчик вправе отказаться от Договора до сдачи работы, оплатив фактические расходы Исполнителя (в том числе '
        'закупку и заготовку леса под его размеры и выполненную часть работы); остаток полученных денег возвращается в '
        'течение 10 дней.',
        'Исполнитель вправе отказаться от исполнения Договора полностью или в невыполненной части, письменно уведомив '
        'Заказчика (п. 9.1), если:',
        '   а) Заказчик просрочил аванс или другой платёж более чем на 10 дней;',
        '   б) Заказчик не обеспечил условия для выполнения работ (основание, подъезд, площадку для разгрузки, доступ на '
        'объект), не принял или не забрал Сруб более чем через 30 дней после согласованной даты или иным образом '
        'препятствует выполнению работ (ст. 719 ГК РФ);',
        '   в) Заказчик, несмотря на предупреждение Исполнителя, настаивает на указаниях или условиях, которые приведут '
        'к недостаткам или угрожают прочности Сруба (ст. 716 ГК РФ);',
        '   г) выполнение работ стало невозможным по обстоятельствам, за которые Исполнитель не отвечает: непреодолимая '
        'сила, пожар, стихийные явления, запрет или ограничение заготовки или вывоза леса, решения органов власти, '
        'болезнь или травма мастера, выполняющего ручную рубку, и другие подобные обстоятельства (ст. 416, 417 ГК РФ);',
        '   д) в других случаях, предусмотренных законом.',
        'При отказе по п. 8.4 Договор прекращается с даты получения уведомления Заказчиком. Исполнитель в течение 10 дней '
        'возвращает полученные деньги за вычетом стоимости выполненной части работы и фактических расходов (в том числе '
        'закупки и заготовки леса под размеры Заказчика); результат выполненной части работы передаётся Заказчику. '
        'При отказе по подпунктам «а»–«в» расходы Исполнителя, превышающие полученные деньги, возмещает Заказчик.',
    ])))
    out.append(('9. Прочие условия', _num(9, [
        f"Уведомления, фото и видео для приёмки, согласования и претензии Стороны направляют в MAX, Telegram, WhatsApp или "
        f"СМС с телефонов: Исполнитель — {EXECUTOR['phone']}, Заказчик — {d['phone']}. Такая переписка признаётся "
        'письменной формой; сообщение считается полученным в день доставки.',
        'Изменения Договора действительны, если согласованы письменно, в том числе по п. 9.1.',
        'Персональные данные Заказчика обрабатываются для исполнения Договора (п. 5 ч. 1 ст. 6 Федерального закона '
        '№ 152-ФЗ).',
        'Заказчик до подписания получил полную информацию о Срубе, свойствах древесины и ручной рубки, ' +
        ('объёме работ по крыше' if roof else 'отсутствии крыши в Договоре') +
        ' и правилах эксплуатации (Приложение № 1 — Памятка)' +
        (', ознакомлен с 3D-моделью Сруба (Приложение № 2).' if d.get('model') else '.'),
        'Договор действует с даты подписания до исполнения обязательств; составлен в двух экземплярах, по одному для '
        'каждой Стороны.',
    ])))
    return out


def _not_incl(d):
    miss = [n for k, n in (('caulk', 'конопатка'), ('insul', 'межвенцовый утеплитель'), ('treat', 'защитная обработка'))
            if not _has(d, k)]
    tail = ('Повторную конопатку' if _has(d, 'caulk') else 'Конопатку') + ' рекомендуется делать после основной усадки.'
    if not miss:
        return tail
    what = miss[0] if len(miss) == 1 else ', '.join(miss[:-1]) + ' и ' + miss[-1]
    verb = 'не входит' if len(miss) == 1 else 'не входят'
    return f"{what[:1].upper() + what[1:]} в цену {verb}, если не указаны в Договоре. {tail}".replace(
        'не входит, если не указаны', 'не входит, если не указана' if miss[0] != 'межвенцовый утеплитель' else
        'не входит, если не указан')


MEMO_ROOF_FIRST = ('Если между сборкой и устройством крыши есть перерыв, укройте Сруб от осадков. Своевременно очищайте '
                   'крышу от снега и наледи; проходки и оборудование на крыше делайте с учётом усадки.')


MEMO = [
    'Сразу после сборки устройте кровлю или надёжное временное укрытие: намокший Сруб темнеет, гниёт и деформируется.',
    'В первые недели обработайте торцы и поверхность брёвен защитными составами (антисептик, торцевой герметик).',
    'Сруб ставят на ровное, прочное, горизонтальное основание с гидроизоляцией под первым венцом и проветриванием снизу.',
    'Учитывайте усадку: стропила — на скользящих опорах, окна и двери — в обсаде (окосячке); не крепите к Срубу жёстко '
    'стойки, перегородки и обшивку.',
    'Конопатку делайте после основной усадки (обычно через 6–12 месяцев), повторную — через 1–1,5 года.',
    'В первый год не прогревайте помещение резко и сильно: быстрая сушка усиливает растрескивание.',
    'Не допускайте застоя воды у нижних венцов и сугробов, мусора вплотную к стенам.',
]


# ------------------------------------------------------------------ docx
def _font(run, size=10.5, bold=False, color=None, italic=False):
    run.font.name = 'Times New Roman'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _russian(doc):
    """Язык документа — русский (иначе Word подчёркивает весь текст как ошибки)."""
    styles = doc.styles.element
    rpr = styles.find(qn('w:docDefaults')).find(qn('w:rPrDefault')).find(qn('w:rPr'))
    for holder in [rpr] + [st.element.get_or_add_rPr() for st in doc.styles if st.type == 1]:
        lang = holder.find(qn('w:lang'))
        if lang is None:
            lang = OxmlElement('w:lang'); holder.append(lang)
        lang.set(qn('w:val'), 'ru-RU'); lang.set(qn('w:eastAsia'), 'ru-RU'); lang.set(qn('w:bidi'), 'ar-SA')
    settings = doc.settings.element
    for tag in ('w:hideSpellingErrors', 'w:hideGrammaticalErrors'):
        if settings.find(qn(tag)) is not None:
            settings.remove(settings.find(qn(tag)))


def _p(doc, text='', size=10.5, bold=False, align=None, before=0, after=3, indent=None, italic=False, color=None):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), 1.12
    if indent is not None:
        pf.left_indent = Cm(indent)
    if align:
        p.alignment = align
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if text:
        _font(p.add_run(text), size, bold, color, italic)
    return p


LINE = 'B07A3C'      # бронзовые линии
SHADE = 'F3ECDF'     # бежевая заливка
_MONEY = re.compile(r'\d{1,3}(?: \d{3})*(?: \([^()]*\) (?:рубль|рубля|рублей)| ₽)')
_NUMBERED = re.compile(r'^(\d+(?:\.\d+)?\.)\s+(.*)$', re.S)


def _rich(p, text, size=10.5, bold=False, color=None, italic=False):
    """Текст абзаца; суммы денег — жирным, чтобы их было легко найти."""
    pos = 0
    for m in _MONEY.finditer(text):
        if m.start() > pos:
            _font(p.add_run(text[pos:m.start()]), size, bold, color, italic)
        _font(p.add_run(m.group(0)), size, True, color, italic)
        pos = m.end()
    if pos < len(text):
        _font(p.add_run(text[pos:]), size, bold, color, italic)


def _pborder(p, side='bottom', color=LINE, sz=6, space=1):
    ppr = p._p.get_or_add_pPr()
    bdr = ppr.find(qn('w:pBdr'))
    if bdr is None:
        bdr = OxmlElement('w:pBdr'); ppr.append(bdr)
    el = OxmlElement(f'w:{side}')
    el.set(qn('w:val'), 'single'); el.set(qn('w:sz'), str(sz)); el.set(qn('w:space'), str(space)); el.set(qn('w:color'), color)
    bdr.append(el)


def _shade(cell, fill=SHADE):
    tcpr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement('w:shd'); sh.set(qn('w:val'), 'clear'); sh.set(qn('w:color'), 'auto'); sh.set(qn('w:fill'), fill)
    tcpr.append(sh)


FULL_IND = 0.19   # сдвиг на поле ячейки: рамка таблицы ровно по полям страницы, ширина 17 см = ширина текста


def _tbl_indent(table, cm):
    ind = OxmlElement('w:tblInd'); ind.set(qn('w:w'), str(int(cm * 567))); ind.set(qn('w:type'), 'dxa')
    table._tbl.tblPr.append(ind)


def _no_split(table):
    for row in table.rows:
        trpr = row._tr.get_or_add_trPr()
        trpr.append(OxmlElement('w:cantSplit'))


def _heading(doc, title, before=10):
    """Заголовок раздела: зелёный, с тонкой бронзовой линией, не отрывается от первого пункта."""
    p = _p(doc, title.upper() if len(title) < 60 else title, 10.5, True, WD_ALIGN_PARAGRAPH.LEFT, before=before, after=4, color=GREEN)
    p.paragraph_format.keep_with_next = True
    _pborder(p, 'bottom', LINE, 4, 2)
    return p


def _clause(doc, text, after=3, indent=1.0, size=10.5):
    """Пункт «2.1. …» — номер жирным на поле слева, текст ровной колонкой."""
    m = _NUMBERED.match(text)
    p = _p(doc, after=after)
    pf = p.paragraph_format
    pf.left_indent, pf.first_line_indent = Cm(indent), Cm(-indent)
    pf.tab_stops.add_tab_stop(Cm(indent))
    if m:
        _font(p.add_run(m.group(1) + '\t'), size, True, GREEN)
        _rich(p, m.group(2), size)
    else:
        _rich(p, text, size)
    return p


def _sub(doc, text, indent=1.0):
    """Подпункт «а) …» внутри пункта."""
    p = _p(doc, after=1)
    pf = p.paragraph_format
    pf.left_indent, pf.first_line_indent = Cm(indent + 0.6), Cm(-0.6)
    pf.tab_stops.add_tab_stop(Cm(indent + 0.6))
    m = re.match(r'^([а-я]\))\s+(.*)$', text, re.S)
    if m:
        _font(p.add_run(m.group(1) + '\t'), 10.5)
        _rich(p, m.group(2))
    else:
        _rich(p, text)
    return p


def _cont(doc, text, indent=1.0):
    """Продолжение пункта (после таблицы) — с тем же отступом."""
    p = _p(doc, after=3)
    p.paragraph_format.left_indent = Cm(indent)
    _rich(p, text)
    return p


def _money_table(doc, rows, total=None, head=None, indent=FULL_IND, widths=(13.0, 4.0)):
    """Аккуратная таблица сумм: строки с тонкими линиями, итог в бежевой полосе."""
    n = len(rows) + (1 if total else 0) + (1 if head else 0)
    cols = len(widths)
    t = doc.add_table(rows=n, cols=cols)
    _borders(t, 'D8CBB5'); _tbl_indent(t, indent); _no_split(t)
    i = 0
    if head:
        for j, h in enumerate(head):
            _cell(t.rows[0].cells[j], h, True, 9.5, WD_ALIGN_PARAGRAPH.RIGHT if j == cols - 1 else None)
            _shade(t.rows[0].cells[j])
        i = 1
    for r in rows:
        for j, v in enumerate(r):
            _cell(t.rows[i].cells[j], v, False, 10, WD_ALIGN_PARAGRAPH.RIGHT if j == cols - 1 else None)
        i += 1
    if total:
        for j, v in enumerate(total):
            _cell(t.rows[i].cells[j], v, True, 10, WD_ALIGN_PARAGRAPH.RIGHT if j == cols - 1 else None)
            _shade(t.rows[i].cells[j])
    _widths(t, widths)
    _keep_rows(t)
    gap = _p(doc, after=2); gap.paragraph_format.line_spacing = 0.6
    return t


def _widths(t, widths):
    """Фиксированные ширины колонок (Word и LibreOffice)."""
    t.autofit = False
    grid = t._tbl.tblGrid
    for j, gc in enumerate(grid.findall(qn('w:gridCol'))):
        if j < len(widths):
            gc.set(qn('w:w'), str(int(widths[j] * 567)))
    for row in t.rows:
        for j, w in enumerate(widths):
            row.cells[j].width = Cm(w)
    lay = OxmlElement('w:tblLayout'); lay.set(qn('w:type'), 'fixed'); t._tbl.tblPr.append(lay)


_TBLPR_ORDER = ('tblStyle', 'tblpPr', 'tblOverlap', 'bidiVisual', 'tblStyleRowBandSize', 'tblStyleColBandSize', 'tblW',
                'jc', 'tblCellSpacing', 'tblInd', 'tblBorders', 'shd', 'tblLayout', 'tblCellMar', 'tblLook')


def _fix_tables(doc):
    """Каждой таблице — фиксированная ширина (сумма колонок), раскладка fixed, свойства по порядку схемы, без дублей."""
    for t in doc.tables:
        pr = t._tbl.tblPr
        width = sum(int(g.get(qn('w:w')) or 0) for g in t._tbl.tblGrid.findall(qn('w:gridCol')))
        kids = {}
        for el in list(pr):
            kids[el.tag] = el   # последний из дублей
            pr.remove(el)
        w = OxmlElement('w:tblW'); w.set(qn('w:w'), str(width)); w.set(qn('w:type'), 'dxa')
        kids[qn('w:tblW')] = w
        lay = OxmlElement('w:tblLayout'); lay.set(qn('w:type'), 'fixed')
        kids[qn('w:tblLayout')] = lay
        for name in _TBLPR_ORDER:
            el = kids.get(qn('w:' + name))
            if el is not None:
                pr.append(el)
        for row in t.rows:   # ширина ячеек = ширина колонок сетки
            for c, g in zip(row.cells, t._tbl.tblGrid.findall(qn('w:gridCol'))):
                c.width = Emu(int(g.get(qn('w:w'))) * 635)


def _keep_rows(t):
    """Небольшая таблица не разрывается между страницами."""
    for row in t.rows[:-1]:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.keep_with_next = True


PRICE_GROUPS = (('Сруб', ('Стены', 'Первый венец', 'Выносы', 'Рубленые фронтоны', 'Веранда')),
                ('Работы и доставка', ('Сборка', 'Доставка', 'Кровельные работы')))


def price_groups(rows):
    """Позиции п. 2.1 по группам: Сруб → Работы и доставка → Дополнительно; скидка/прочее — отдельно в конце."""
    groups = [[name, []] for name, _ in PRICE_GROUPS] + [['Дополнительные работы и материалы', []]]
    tail = []
    for l, a in rows:
        if l.startswith(('Скидка', 'Прочие работы и материалы по соглашению')):
            tail.append((l, a)); continue
        for i, (_, pref) in enumerate(PRICE_GROUPS):
            if l.startswith(pref):
                groups[i][1].append((l, a)); break
        else:
            groups[-1][1].append((l, a))
    for gi, (_, pref) in enumerate(PRICE_GROUPS):   # внутри группы — в постоянном порядке (сборка → доставка → кровля)
        groups[gi][1].sort(key=lambda x: next(j for j, p in enumerate(pref) if x[0].startswith(p)))
    return [(g, r) for g, r in groups if r], tail


def _price_table(doc, d):
    """Таблица п. 2.1: группы с подытогом, нумерация позиций, итог — зелёной полосой."""
    groups, tail = price_groups(d['price_rows'])
    n = sum(1 + len(r) for _, r in groups) + len(tail) + 1
    t = doc.add_table(rows=n, cols=3)
    _borders(t, 'D8CBB5'); _tbl_indent(t, FULL_IND); _no_split(t)
    R = WD_ALIGN_PARAGRAPH.RIGHT
    i, k = 0, 0
    one = len(groups) == 1 and not tail
    for g, rows in groups:
        c = t.rows[i].cells
        _cell(c[0], ''); _cell(c[1], g.upper(), True, 9); _cell(c[2], '' if one else rub(sum(a for _, a in rows)), True, 9, R)
        for x in c:
            _shade(x)
        i += 1
        for l, a in rows:
            k += 1
            c = t.rows[i].cells
            lab = l + (' (ориентировочно)' if l.startswith('Доставка') and d['delivery_mode'] == 'own' else '')
            _cell(c[0], f'{k}.', False, 9.5, R); _cell(c[1], lab); _cell(c[2], rub(a), align=R)
            i += 1
    for l, a in tail:
        c = t.rows[i].cells
        _cell(c[0], ''); _cell(c[1], l, False, 10); _cell(c[2], ('− ' + rub(abs(a))) if a < 0 else rub(a), align=R)
        i += 1
    c = t.rows[i].cells
    for j, txt in enumerate(('', 'ЦЕНА ДОГОВОРА', rub(d['price']))):
        _cell(c[j], txt, True, 10.5, R if j == 2 else None)
        _shade(c[j], '24382B')
        for r in c[j].paragraphs[0].runs:
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    _widths(t, (0.9, 12.6, 3.5))
    _keep_rows(t)
    gap = _p(doc, after=2); gap.paragraph_format.line_spacing = 0.6


def _pay_table(doc, d):
    p = _p(doc, 'График платежей (сводно по пп. 2.2–2.4):', 10, True, WD_ALIGN_PARAGRAPH.LEFT, before=2, after=2)
    p.paragraph_format.keep_with_next = True
    rows = [(a, b, rub(c)) for a, b, c in d['pay_rows']]
    t = _money_table(doc, rows, ('Итого', '', rub(sum(c for _, _, c in d['pay_rows']))),
                     head=('Платёж', 'Срок', 'Сумма'), widths=(4.7, 9.1, 3.2))
    for c in t.rows[-1].cells:
        _shade(c, '24382B')
        for r in c.paragraphs[0].runs:
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for row in t.rows[1:-1]:   # название платежа — жирным
        for r in row.cells[0].paragraphs[0].runs:
            r.bold = True


def _render_items(doc, d, items_):
    for it in items_:
        if it == '\x00PRICE':
            _price_table(doc, d)
        elif it == '\x00PAY':
            _pay_table(doc, d)
        elif it.startswith('\x00C'):
            _cont(doc, it[2:])
        elif it.startswith('   '):
            _sub(doc, it.strip())
        else:
            _clause(doc, it)


def _cell(cell, text, bold=False, size=10, align=None):
    cell.text = ''
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(1)
    if align:
        p.alignment = align
    for i, line in enumerate(str(text).split('\n')):
        r = p.add_run(line)
        _font(r, size, bold)
        if i < len(str(text).split('\n')) - 1:
            r.add_break()


def _borders(table, color='9C8F7A'):
    tbl = table._tbl
    pr = tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{side}')
        el.set(qn('w:val'), 'single'); el.set(qn('w:sz'), '4'); el.set(qn('w:color'), color)
        b.append(el)
    pr.append(b)


def _no_borders(table):
    pr = table._tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{side}'); el.set(qn('w:val'), 'nil'); b.append(el)
    pr.append(b)


def _page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _footer(doc, number):
    for s in doc.sections:
        p = s.footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(p.add_run(f'Договор № {number} · Исполнитель ____________  Заказчик ____________ · стр. '), 8.5, color=RGBColor(0x77, 0x6B, 0x5A))
        r = p.add_run()
        for t, txt in (('begin', None), (None, 'PAGE'), ('end', None)):
            if t:
                el = OxmlElement('w:fldChar'); el.set(qn('w:fldCharType'), t); r._r.append(el)
            else:
                el = OxmlElement('w:instrText'); el.set(qn('xml:space'), 'preserve'); el.text = txt; r._r.append(el)
        _font(r, 8.5, color=RGBColor(0x77, 0x6B, 0x5A))


def _requisites(doc, d):
    t = doc.add_table(rows=3, cols=2)
    _borders(t, 'D8CBB5'); _no_split(t); _tbl_indent(t, FULL_IND)
    ex = (f"{EXECUTOR['full']}\nОГРНИП {EXECUTOR['ogrnip']}\nИНН {EXECUTOR['inn']}\nр/с {EXECUTOR['account']}\n"
          f"{EXECUTOR['bank']}\nБИК {EXECUTOR['bik']}\nк/с {EXECUTOR['corr']}\n{EXECUTOR['city']}\nтел. {EXECUTOR['phone']}")
    cu = (f"{d['fio']}\nдата рождения: {d['birth']}\nпаспорт {d['passport']}\nвыдан {d['passport_by']} {d['passport_date']}\n"
          f"адрес регистрации: {d['reg_addr']}\nтел. {d['phone']}")
    for j, (head, txt, sign) in enumerate((('ИСПОЛНИТЕЛЬ', ex, EXECUTOR['sign']), ('ЗАКАЗЧИК', cu, d['fio_short']))):
        h = t.rows[0].cells[j]
        _cell(h, head, True); h.paragraphs[0].runs[0].font.color.rgb = GREEN; _shade(h)
        c = t.rows[1].cells[j]; c.text = ''
        for k, line in enumerate(txt.split('\n')):
            p = c.paragraphs[0] if k == 0 else c.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            _font(p.add_run(line), 10)
        sc = t.rows[2].cells[j]; sc.text = ''
        p = sc.paragraphs[0]; p.paragraph_format.space_before = Pt(18); p.paragraph_format.space_after = Pt(2)
        _font(p.add_run(f'____________________ / {sign}'), 10.5)
    _widths(t, (8.5, 8.5))
    _keep_rows(t)


def _cell_sign(cell, name):
    p = cell.add_paragraph(); p.paragraph_format.space_before = Pt(6)
    _font(p.add_run(f'____________________ / {name}'), 10.5)


def _signs(doc, d):
    t = doc.add_table(rows=1, cols=2)
    _no_borders(t)
    _cell(t.rows[0].cells[0], 'Исполнитель:', True); _cell(t.rows[0].cells[1], 'Заказчик:', True)
    _cell_sign(t.rows[0].cells[0], EXECUTOR['sign']); _cell_sign(t.rows[0].cells[1], d['fio_short'])


# Доп. работы/услуги: вид → (название по умолчанию, описание-подсказка, пункт договора или '')
EXTRA_KINDS = {
    'crane': ('Кран / манипулятор', 'необязательно',
              'Для крана (манипулятора) Заказчик обеспечивает подъезд, ровную площадку и отсутствие над ней проводов '
              'и других помех; простой и повторный выезд по причинам, зависящим от Заказчика, оплачивает Заказчик.'),
    'lumber': ('Пиломатериалы', 'необязательно',
               'Пиломатериалы поставляются естественной влажности, если не указано иное; сучки, трещины усушки, изменение '
               'цвета и небольшое коробление при высыхании не являются недостатками.'),
    'insul': ('Межвенцовый утеплитель (лён / джут)', 'необязательно',
              'Межвенцовый утеплитель укладывается при сборке; он не исключает щелей после усадки и не заменяет конопатку.'),
    'caulk': ('Конопатка', 'необязательно',
              'Повторная конопатка после усадки в цену не входит, если не указана в п. 1.3.'),
    'treat': ('Защитная обработка', 'необязательно',
              'Защитная обработка выполняется составами на выбор Исполнителя; она снижает, '
              'но не исключает биопоражение, трещины и изменение цвета; повторная обработка — за Заказчиком.'),
    'other': ('', '', ''),
}


# доп. позиции, которые оплачиваются вместе со сборкой (по факту): вид → подпись в графике платежей
ASM_EXTRA_KINDS = {'crane': 'Кран', 'insul': 'Утеплитель'}


def _int(v):
    try:
        return int(round(float(str(v or 0).replace(' ', '').replace('\u00a0', '').replace('₽', '').replace(',', '.') or 0)))
    except ValueError:
        return 0


def extras_of(data):
    """data['extras'] = [{'kind', 'name', 'desc', 'price'}, ...] → очищенный список."""
    out = []
    for row in data.get('extras') or []:
        if isinstance(row, (list, tuple)):
            row = dict(zip(('name', 'price', 'desc', 'kind'), row))
        kind = row.get('kind') if row.get('kind') in EXTRA_KINDS else 'other'
        name = str(row.get('name') or EXTRA_KINDS[kind][0]).strip()[:200]
        if not name:
            continue
        out.append({'kind': kind, 'name': name, 'desc': str(row.get('desc') or '').strip()[:400], 'price': _int(row.get('price'))})
    return out


def _has(d, kind):
    return any(x['kind'] == kind for x in d['extras'])


def exclusions(d):
    """Что не входит — с учётом выбранной кровли и доп. услуг."""
    out = [('кровельное покрытие и его монтаж, другие работы и материалы для крыши сверх указанных в п. 5.1' if d['roof']
            else 'стропильная система, кровля и кровельные материалы')]
    caulk, insul = _has(d, 'caulk'), _has(d, 'insul')
    if not caulk and not insul:
        out.append('конопатка и межвенцовый утеплитель')
    elif not caulk:
        out.append('конопатка')
    elif not insul:
        out.append('межвенцовый утеплитель')
    if not _has(d, 'treat'):
        out.append('защитная (антисептическая, огнезащитная) обработка')
    out.append('основание под сруб')
    if not _has(d, 'lumber'):
        out.append('пиломатериалы')
    out += ['столярные изделия', 'инженерные системы', 'отделочные работы']
    if not _has(d, 'crane'):
        out.append('работа крана и манипулятора')
    return out


def roof_rows(data):
    mats = 'Исполнителя (входят в цену)' if data.get('roof_materials') != 'customer' else 'Заказчика'
    rows = [('Тип и форма крыши', data.get('roof_type')), ('Также входит', data.get('roof_more')),
            ('Пиломатериалы для крыши', mats)]
    return [(k, str(v).strip()) for k, v in rows if str(v or '').strip()]


def ct_items(data):
    """Позиции КП для договора: доставка — по выбранному режиму и сумме из формы."""
    out, dl = [], False
    cost = int(data.get('delivery_cost') or 0) if data.get('delivery_mode') == 'own' else 0
    for l, a in data.get('items') or []:
        if str(l).startswith(('Доставка', 'Самовывоз')):
            if cost and not dl:
                lab = str(l) if str(l).startswith('Доставка') else 'Доставка'
                km = str(data.get('delivery_km') or '').strip()
                if km.isdigit():   # километры из договора, а не из КП
                    lab = re.sub(r'\d+ км', km + ' км', lab) if re.search(r'\d+ км', lab) else f'Доставка, {km} км'
                out.append((lab, cost))
                dl = True
            continue
        out.append((str(l), int(a)))
    if cost and not dl:   # в КП доставки не было, а в договоре она есть
        km = str(data.get('delivery_km') or '').strip()
        out.append((f'Доставка, {km} км' if km.isdigit() else 'Доставка', cost))
    return out


def pay_status(data):
    """Короткая строка для карточки клиента: что уже оплачено по договору."""
    paid = data.get('paid') or {}
    sched = pay_schedule(data, ct_items(data))
    done = [lab.lower() for k, lab, _, _ in sched if k in paid]
    left = sum(a for k, _, _, a in sched if k not in paid)
    if not done:
        return 'оплат ещё не было', True
    return ('оплачено: ' + ', '.join(done) + (f' · осталось {rub(left)}' if left else ' · оплачен полностью')), bool(left)


def all_items(data, items):
    """Позиции КП + кровля + доп. услуги — для цены и таблицы стоимости."""
    out = [(l, int(a)) for l, a in (items or [])]
    if str(data.get('roof') or '') in ('1', 'on', 'true', 'yes'):
        try:
            rp = int(round(float(str(data.get('roof_price') or 0).replace(' ', '').replace(',', '.') or 0)))
        except ValueError:
            rp = 0
        out.append(('Кровельные работы (стропильная система и обрешётка)', rp))
    out += [(x['name'], x['price']) for x in extras_of(data)]
    return out


def _deadline_text(v):
    """«15.06.2027» / «2027-06-15» → «до 15.06.2027»; текст («в течение 20 рабочих дней…») — как есть."""
    v = str(v or '').strip()
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', v)
    if m:
        v = f'{m.group(3)}.{m.group(2)}.{m.group(1)}'
    if re.fullmatch(r'\d{1,2}\.\d{1,2}\.\d{2,4}', v):
        return 'до ' + v
    return v


def prepare(data, items=None):
    """Нормализует значения формы для текста."""
    def num(k, default=0):
        s = str(data.get(k) or '').replace(' ', '').replace('\u00a0', '').replace('₽', '').replace(',', '.')
        try:
            return int(round(float(s)))
        except ValueError:
            return default
    d = {k: (str(data.get(k) or '').strip()) for k, _, _ in FIELDS}
    d['price'] = num('price')
    d['advance'] = num('advance')
    d['rest'] = max(0, d['price'] - d['advance'])
    d['delivery_cost'] = num('delivery_cost')
    d['assembly'] = str(data.get('assembly') or '') in ('1', 'on', 'true', 'yes')
    d['delivery_mode'] = d['delivery_mode'] if d['delivery_mode'] in ('own', 'carrier', 'pickup') else 'carrier'
    d['srub_cost'] = num('srub_cost')
    d['roof'] = str(data.get('roof') or '') in ('1', 'on', 'true', 'yes')
    d['roof_materials'] = 'customer' if d['roof_materials'] == 'customer' else 'executor'
    d['roof_price'] = num('roof_price')
    d['roof_deadline'] = _deadline_text(d['roof_deadline']) or '________________'
    d['extras'] = extras_of(data)
    d['raw'] = data
    d['assembly_cost'] = sum(int(x) for l, x in (items or []) if str(l).startswith('Сборка')) if d['assembly'] else 0
    # кран и межвенцовый утеплитель нужны на сборке — оплачиваются вместе со сборкой, по факту
    ax = [x for x in d['extras'] if x['kind'] in ASM_EXTRA_KINDS and x['price']] if d['assembly'] else []
    d['asm_extra_cost'] = sum(x['price'] for x in ax)
    d['asm_extra_names'] = ', '.join(x['name'][:1].lower() + x['name'][1:] for x in ax)
    d['asm_extra_label'] = ' и '.join(ASM_EXTRA_KINDS[k] for k in ASM_EXTRA_KINDS if any(x['kind'] == k for x in ax)).capitalize()
    d['before'] = max(0, d['price'] - d['advance'] - d['assembly_cost'] - d['asm_extra_cost']
                      - (d['roof_price'] if d['roof'] else 0))
    rows = []
    for label, amount in (items or []):
        if not amount:
            continue
        if label.startswith('Доставка') and d['delivery_mode'] != 'own':
            continue
        if label.startswith('Сборка') and not d['assembly']:
            continue
        rows.append((str(label), int(amount)))
    # цена введена вручную и не равна сумме позиций — разница отдельной строкой, чтобы п. 2.1 сходился
    diff = d['price'] - sum(a for _, a in rows)
    if rows and d['price'] and diff:
        rows.append(('Скидка' if diff < 0 else 'Прочие работы и материалы по соглашению Сторон', diff))
    d['price_rows'] = rows
    d['price_parts'] = '; '.join(f'{l[:1].lower() + l[1:]} — {rub(abs(a) if l.startswith("Скидка") else a)}' for l, a in rows)
    # график платежей (сводно по пп. 2.2–2.4)
    pay = [('Аванс', 'сразу после подписания Договора (п. 2.2)', d['advance']),
           ('Остаток' + (' (кроме сумм по п. 2.4)' if d['assembly_cost'] or d['asm_extra_cost'] or (d['roof'] and d['roof_price']) else ''),
            'после получения Сруба: в день ' + ('его разгрузки на объекте' if d['delivery_mode'] == 'own' else 'погрузки') + ' (п. 2.3)', d['before'])]
    if d['assembly_cost']:
        pay.append(('Сборка', 'по факту: в день окончания сборки (п. 2.4)', d['assembly_cost']))
    if d['asm_extra_cost']:
        pay.append((d['asm_extra_label'], 'по факту: в день окончания сборки (п. 2.4)', d['asm_extra_cost']))
    if d['roof'] and d['roof_price']:
        pay.append(('Кровельные работы', 'по факту: в день окончания кровельных работ (п. 2.4)', d['roof_price']))
    d['pay_rows'] = pay
    fio = d['fio'].split()
    d['fio_short'] = (fio[0] + ' ' + ' '.join(x[0] + '.' for x in fio[1:3])) if fio else '________________'
    for k in ('fio', 'birth', 'passport', 'passport_by', 'passport_date', 'reg_addr', 'phone', 'obj_addr', 'deadline', 'shipment'):
        if not d[k]:
            d[k] = '________________'
    d['shipment'] = d['shipment'].rstrip('.') if d['shipment'] != '________________' else d['shipment']
    d['number'] = d['number'] or '____'
    d['date'] = d['date'] or datetime.now().strftime('%d.%m.%Y')
    return d


def _new_doc():
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(1.6), Cm(1.6)
    st = doc.styles['Normal']
    st.font.name = 'Times New Roman'; st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    _russian(doc)
    return doc


def _title(doc, title, sub):
    p = _p(doc, title, 15, True, WD_ALIGN_PARAGRAPH.CENTER, after=0, color=GREEN)
    p.paragraph_format.keep_with_next = True
    p = _p(doc, sub, 11, False, WD_ALIGN_PARAGRAPH.CENTER, after=8, italic=True, color=RGBColor(0x5F, 0x55, 0x47))
    _pborder(p, 'bottom', LINE, 8, 6)


def _app_head(doc, ref, title):
    _p(doc, ref, 9.5, align=WD_ALIGN_PARAGRAPH.RIGHT, italic=True, color=RGBColor(0x77, 0x6B, 0x5A))
    p = _p(doc, title, 13, True, WD_ALIGN_PARAGRAPH.CENTER, before=6, after=8, color=GREEN)
    _pborder(p, 'bottom', LINE, 6, 4)


def build_docx(data, r=None, items=None, model_png=None, model_url=''):
    """Договор (.docx). model_png/model_url — 3D-модель Сруба: Приложение № 2 (ориентир для ручной рубки)."""
    items = all_items(data, items)
    d = prepare(data, items)
    d['spec'] = spec_line(r, data)
    d['model'] = bool(model_png)
    doc = _new_doc()
    _footer(doc, d['number'])
    _title(doc, f"ДОГОВОР ПОДРЯДА № {d['number']}", 'на изготовление сруба ручной рубки')
    t = doc.add_table(rows=1, cols=2); _no_borders(t)
    _cell(t.rows[0].cells[0], 'г. Никольск'); _cell(t.rows[0].cells[1], date_words(d['date']), align=WD_ALIGN_PARAGRAPH.RIGHT)
    _p(doc, after=2)
    p = _p(doc, after=4)
    for txt, b in ((EXECUTOR['full'], True), (f" (ОГРНИП {EXECUTOR['ogrnip']}, ИНН {EXECUTOR['inn']}) (далее — ", False),
                   ('Исполнитель', True), (') и гражданин(ка) РФ ', False), (d['fio'], True),
                   (f", дата рождения {d['birth']}, паспорт {d['passport']}, выдан {d['passport_by']} {d['passport_date']}, "
                    f"адрес регистрации: {d['reg_addr']} (далее — ", False), ('Заказчик', True),
                   ('), вместе — Стороны, заключили настоящий договор (далее — Договор).', False)):
        _font(p.add_run(txt), 10.5, b)
    for title, items_ in clauses(d):
        _heading(doc, title)
        _render_items(doc, d, items_)
    _heading(doc, '10. Реквизиты и подписи сторон')
    _requisites(doc, d)

    # Приложение 1 — памятка
    _page_break(doc)
    _app_head(doc, f"Приложение № 1 к договору № {d['number']} от {d['date']}", 'ПАМЯТКА ПО ХРАНЕНИЮ И ЭКСПЛУАТАЦИИ СРУБА')
    _p(doc, 'Сруб сделан вручную из натурального бревна естественной влажности: после сборки он сохнет и даёт усадку, '
            'появляются трещины и щели между венцами, которые закрываются конопаткой. Это нормальные свойства дерева. '
            'Чтобы Сруб служил долго:', after=4)
    memo = ([MEMO_ROOF_FIRST] + MEMO[1:]) if d['roof'] else MEMO
    for i, m in enumerate(memo, 1):
        _clause(doc, f'{i}. {m}', after=3, indent=0.7)
    _p(doc, 'За последствия нарушения Памятки Исполнитель не отвечает (разделы 5 и 7 Договора).' if d['roof'] else
            'Крыша в Договор не входит (раздел 5 Договора). За последствия отсутствия кровли и нарушения Памятки '
            'Исполнитель не отвечает.', bold=True, before=4, after=10)
    _p(doc, 'С Памяткой ознакомлен(а), экземпляр получил(а):', after=10)
    _p(doc, f"Заказчик ____________________ / {d['fio_short']}", align=WD_ALIGN_PARAGRAPH.LEFT)

    # Приложение 2 — 3D-модель (ориентир)
    if model_png:
        _page_break(doc)
        _app_head(doc, f"Приложение № 2 к договору № {d['number']} от {d['date']}", '3D-МОДЕЛЬ СРУБА — ОРИЕНТИР ДЛЯ РУЧНОЙ РУБКИ')
        pic = doc.add_paragraph(); pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pic.add_run().add_picture(io.BytesIO(model_png), width=Cm(16.5))
        if model_url:
            from kp.render3d import pretty_url
            _p(doc, f'Модель онлайн: {pretty_url(model_url)}', 9, align=WD_ALIGN_PARAGRAPH.CENTER, after=6)
        _p(doc, f"Параметры Сруба — п. 1.2 Договора: {d['spec']}.", after=4)
        _p(doc, 'Модель — пример и ориентир внешнего вида. Сруб рубится вручную из натурального бревна, поэтому форма, '
                'диаметр и рисунок отдельных брёвен, вид и длина выпусков, цвет древесины могут отличаться от модели и '
                'недостатком не являются (пп. 1.5, 4.2 Договора).', after=12)
        t = doc.add_table(rows=1, cols=2); _no_borders(t)
        _cell(t.rows[0].cells[0], f"Исполнитель ____________ / {EXECUTOR['sign']}")
        _cell(t.rows[0].cells[1], f"Заказчик ____________ / {d['fio_short']}", align=WD_ALIGN_PARAGRAPH.RIGHT)
    _fix_tables(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ акты (отдельные документы)
ACT_KINDS = {
    'srub': 'Акт приёмки сруба',
    'assembly': 'Акт сдачи-приёмки сборки',
    'roof': 'Акт сдачи-приёмки кровельных работ',
    'extras': 'Акт сдачи-приёмки дополнительных работ',
}


def act_kinds(data):
    """Какие акты есть смысл формировать по этому договору."""
    out = ['srub']
    if str(data.get('assembly') or '') in ('1', 'on', 'true', 'yes'):
        out.append('assembly')
    if str(data.get('roof') or '') in ('1', 'on', 'true', 'yes'):
        out.append('roof')
    if extras_of(data):
        out.append('extras')
    return out


def pay_schedule(data, items=None):
    """График платежей договора: [(key, label, when, amount)] — те же суммы, что в разделе 2 договора."""
    d = prepare(data, all_items(data, items))
    keys = {'Аванс': 'advance', 'Сборка': 'assembly', 'Кровельные работы': 'roof'}
    out = []
    for label, when, amount in d['pay_rows']:
        k = keys.get(label, 'rest' if label.startswith('Остаток') else
                     'asm_extras' if label.startswith(('Кран', 'Утеплитель')) else label)
        out.append((k, 'Остаток' if k == 'rest' else label, when, int(amount or 0)))
    return out


def build_act_docx(data, kind='srub', r=None, act_date=''):
    """Отдельный акт под клиента по данным договора. Пункта «Замечания» нет."""
    d = prepare(data)
    kind = kind if kind in ACT_KINDS else 'srub'
    doc = _new_doc()
    ref = f"к договору подряда № {d['number']} от {date_words(d['date'])}"
    _title(doc, ACT_KINDS[kind].upper(), ref)
    t = doc.add_table(rows=1, cols=2); _no_borders(t)
    on_site = kind != 'srub' or d['delivery_mode'] == 'own'
    place = d['obj_addr'] if on_site and d['obj_addr'] != '________________' else 'г. Никольск'
    _cell(t.rows[0].cells[0], place)
    _cell(t.rows[0].cells[1], date_words(act_date) if act_date else '«____» ______________ 20___ г.', align=WD_ALIGN_PARAGRAPH.RIGHT)
    _p(doc, after=4)
    _p(doc, f"{EXECUTOR['full']} (ОГРНИП {EXECUTOR['ogrnip']}), именуемый в дальнейшем «Исполнитель», и {d['fio']}, "
            f"паспорт {d['passport']}, именуемый(ая) в дальнейшем «Заказчик», составили настоящий акт о нижеследующем.", after=6)
    if kind == 'srub':
        lines = [
            f"1. Исполнитель изготовил, а Заказчик принял Сруб по договору подряда № {d['number']} от {d['date']} "
            '(далее — Договор) в соответствии с п. 1.2 Договора.',
            '2. Сруб получен Заказчиком ' + ('при разгрузке на объекте' if d['delivery_mode'] == 'own' else
                                             'при погрузке на площадке Исполнителя') + ' (пп. 2.3, 6.1 Договора).',
            '3. Сруб соответствует п. 1.2 Договора по размерам, высоте стен, диаметру бревна, виду рубки и комплектации. '
            'Естественные свойства древесины и ручной рубки (раздел 4 Договора) недостатками не являются.',
            '4. Сруб промаркирован; количество мест (пачек) брёвен при разборке: _______.',
            '5. Риск случайной гибели или повреждения Сруба переходит к Заказчику с даты подписания настоящего акта '
            '(п. 6.4 Договора).',
        ]
    elif kind == 'assembly':
        lines = [
            f"1. Исполнитель выполнил, а Заказчик принял сборку Сруба по адресу: {d['obj_addr']} по договору подряда "
            f"№ {d['number']} от {d['date']} (далее — Договор).",
            '2. Сборка выполнена на основании, подготовленном Заказчиком (п. 6.4 Договора), в соответствии с Договором.',
            '3. Щели и зазоры между венцами, трещины усушки и другие естественные свойства древесины и ручной рубки, '
            'а также последующая усадка Сруба (раздел 4 Договора) недостатками не являются.',
        ]
    elif kind == 'roof':
        rr = '; '.join(f'{k.lower()}: {v}' for k, v in roof_rows(data))
        lines = [
            f"1. Исполнитель выполнил, а Заказчик принял кровельные работы (стропильная система и обрешётка) на Срубе по адресу: {d['obj_addr']} "
            f"по договору подряда № {d['number']} от {d['date']} (далее — Договор) в объёме п. 5.1 Договора"
            + (f' ({rr})' if rr else '') + '.',
            '2. Стропильная система выполнена с учётом усадки Сруба (п. 5.3 Договора).',
            '3. Правила эксплуатации крыши и Сруба — в Памятке (Приложение № 1 к Договору).',
        ]
    else:
        lines = [f"1. Исполнитель выполнил (поставил), а Заказчик принял дополнительные работы, материалы и услуги по "
                 f"договору подряда № {d['number']} от {d['date']} (далее — Договор):"]
    for line in lines:
        _clause(doc, line, after=5, indent=0.7)
    if kind == 'extras':
        t = doc.add_table(rows=len(d['extras']), cols=3); _borders(t, 'D8CBB5'); _tbl_indent(t, FULL_IND)
        for i, x in enumerate(d['extras']):
            _cell(t.rows[i].cells[0], x['name'], True); _cell(t.rows[i].cells[1], x['desc'] or '—')
            _cell(t.rows[i].cells[2], rub(x['price']) if x['price'] else 'входит в цену', align=WD_ALIGN_PARAGRAPH.RIGHT)
        _widths(t, (6.5, 7.0, 3.5))
        _p(doc, after=2)
        _clause(doc, '2. Работы выполнены, материалы поставлены в объёме, указанном в п. 1.3 Договора.', after=5, indent=0.7)
    _p(doc, 'Акт составлен в двух экземплярах, по одному для каждой Стороны.', before=4)
    _p(doc, before=12)
    _signs(doc, d)
    _fix_tables(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
