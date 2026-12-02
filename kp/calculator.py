"""Предварительное коммерческое предложение на бревенчатые конструкции."""
import math
from decimal import Decimal, ROUND_HALF_UP
from .delivery import delivery_quote, NOTICE
DIAMETERS=('20-25','25-32')
DIAMETER_LABELS={'20-25':'20–25 см','25-32':'25–32 см'}
# Вид рубки — пожелание клиента, на стоимость не влияет.
CUT_STYLES={'чаша':'в чашу','дикий':'дикий стиль','лапа':'в лапу'}

def partition_parts(count,L,W):
    """Перегородки по выбору клиента: 1-я — во всю короткую сторону, 2-я — половина длинной стороны."""
    L,W=float(L),float(W);short,long_=min(L,W),max(L,W)
    parts=[short]+([round(long_/2,2)] if int(count)==2 else [])
    return parts

def partition_label(count,L,W):
    """«4 м» или «4 м и 3 м» — длина каждой перегородки."""
    return ' и '.join(f'{x:g}'.replace('.',',')+' м' for x in partition_parts(count,L,W))

def partition_length_for(count,L,W):
    return round(sum(partition_parts(count,L,W)),2)
TARIFF_WALL_STD=3500
TARIFF_WALL_LONG=4500
ASSEMBLY_PERCENT=.30
LOG_METER_PRICE=3500
FLAT_CROWN_PRICE=10000
CHANNEL='https://t.me/gromovles'
LIMITS={k:100 for k in ('length','width','veranda_length','veranda_width','overhang_length','balcony_length','balcony_width')}
LIMITS.update(height=30,height2=30,ridge=30,partition_length=1000)
def parse_number(value,field):
    try:
        if isinstance(value,bool):raise ValueError
        n=float(str(value).strip().replace(',','.'))
        if not math.isfinite(n) or n>LIMITS[field] or n<0 or (n==0 and field in ('length','width','height','height2')):raise ValueError
        return n
    except (ValueError,TypeError,OverflowError):
        raise ValueError(f'Введите число {"больше 0" if field in ("length","width","height","height2") else "от 0"} до {LIMITS[field]}. Можно использовать запятую.') from None
def rub(n):return int(Decimal(str(n)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def fmt(n):return f'{rub(n):,}'.replace(',',' ')
def calc_banya(L,W,H,ridge,D,veranda_length=0,veranda_width=0,gables=True,roof=False,delivery_mode='pickup',city=None,distance=None,floors=1,balcony_length=0,balcony_width=0,extension_mode='none',overhang_length=0,flat_crown=False,partitions=False,partition_length=0,height2=None,partitions2=True,extension_side='short',tariff_add=0):
    if isinstance(floors,bool) or str(floors) not in ('1','2'):raise ValueError('Выберите 1 или 2 этажа.')
    floors=int(floors)
    # Второй этаж может быть другой высоты; не указана — как первый.
    L,W,H,ridge=[parse_number(v,k) for v,k in zip((L,W,H,ridge),('length','width','height','ridge'))]
    if D not in DIAMETERS:raise ValueError('Выберите один из двух диаметров.')
    if extension_mode not in ('none','overhang','veranda'):raise ValueError('Выберите выносы, веранду или сруб без них.')
    # Веранда / выносы — вдоль короткой (торец) или длинной стены; на формулу не влияет.
    if extension_side not in ('short','long'):raise ValueError('Выберите стену: короткую или длинную.')
    if extension_mode=='none':extension_side='short'
    if type(flat_crown) is not bool:raise ValueError('Выберите способ рубки первого венца.')
    # Устаревшие параметры крыши не участвуют в расчёте.
    veranda_length=parse_number(veranda_length,'veranda_length') if extension_mode=='veranda' else 0
    # Ширина веранды не вводится: веранда во всю длину выбранной стены (короткой или длинной).
    veranda_width=(max(L,W) if extension_side=='long' else min(L,W)) if extension_mode=='veranda' else 0
    if extension_mode=='veranda' and not veranda_length:raise ValueError('Укажите длину веранды больше 0.')
    overhang_length=parse_number(overhang_length,'overhang_length') if extension_mode=='overhang' else 0
    if extension_mode=='overhang' and not overhang_length:raise ValueError('Укажите длину выносов больше 0.')
    if type(partitions) is not bool:raise ValueError('Выберите, нужны ли перегородки.')
    partition_length=parse_number(partition_length,'partition_length') if partitions else 0
    if partitions and not partition_length:raise ValueError('Укажите общую длину перегородок больше 0.')
    H2=(parse_number(height2,'height2') if height2 not in (None,'') else H) if floors==2 else 0
    wall_area=2*(L+W)*(H+H2)
    # Перегородки: при 2 этажах такие же на втором этаже (по высоте второго) — или второй этаж без перегородок.
    if type(partitions2) is not bool:raise ValueError('Выберите перегородки второго этажа.')
    partition_area=partition_length*(H+(H2 if partitions2 else 0))
    # Бревно 25–32 см — всегда 4500, любой размер. 20–25 см: 4500, если хотя бы одна сторона больше 6 м, иначе 3500.
    wall_tariff=TARIFF_WALL_LONG if (D=='25-32' or max(L,W)>6) else TARIFF_WALL_STD
    # Бревно под рубанок (только CRM): +500 ₽ к тарифам за метр — стены, перегородки, фронтоны, веранда, выносы.
    wall_tariff+=tariff_add
    partition_cost=rub(partition_area*wall_tariff)
    srub_cost=rub(wall_area*wall_tariff)+partition_cost
    # Выносы и веранда: бревно 25–32 см — 4500 за метр, 20–25 см — 3500.
    log_meter_price=(TARIFF_WALL_LONG if D=='25-32' else LOG_METER_PRICE)+tariff_add
    # Выносы: каждое из двух брёвен-выпусков выходит от стены на указанную длину.
    overhang_cost=rub(overhang_length*2*log_meter_price)
    # Рубленые фронтоны: площадь треугольника = (основание × высота) / 2, фронтонов два, × тариф стен.
    # Основание — меньшая сторона сруба (торец).
    gable_area=(min(L,W)*ridge)/2*2
    ridge_cost=rub(gable_area*wall_tariff)
    veranda_log_count=8 if extension_mode=='veranda' else 0
    veranda_log_length=4*veranda_length+2*veranda_width+2*H if veranda_log_count else 0
    veranda_cost=rub(veranda_log_length*log_meter_price)
    # Балкон не рассчитываем (убран по решению заказчика); старые параметры игнорируются.
    balcony_length=balcony_width=0
    balcony_cost=0
    # Первый венец в плоскость — 10 000 ₽ в стоимость сруба (не в сборку).
    crown_cost=FLAT_CROWN_PRICE if flat_crown else 0
    # Сборка — 30% от всей стоимости сруба: стены, перегородки, венец, выносы, фронтоны, веранда.
    assembly_base=srub_cost+crown_cost+overhang_cost+ridge_cost+veranda_cost+balcony_cost
    assembly_cost=rub(assembly_base*ASSEMBLY_PERCENT)
    veranda_assembly=rub(veranda_cost*ASSEMBLY_PERCENT)
    balcony_assembly=rub(balcony_cost*ASSEMBLY_PERCENT)
    base_assembly=assembly_cost-veranda_assembly-balcony_assembly
    delivery=delivery_quote(delivery_mode,city,distance)
    total=assembly_base+assembly_cost+delivery['cost']
    return dict(locals())
def cost_items(r):
    items=[('Стены сруба',r['srub_cost']),('Первый венец в плоскость',r.get('crown_cost',0)),('Выносы',r['overhang_cost']),('Рубленые фронтоны',r['ridge_cost']),('Веранда',r['veranda_cost']),('Сборка сруба',r['assembly_cost']),('Доставка',r['delivery']['cost'])]
    # Нулевые позиции не показываем; доставку — всегда (0 ₽ = самовывоз).
    return [(label,amount) for label,amount in items if amount or label=='Доставка']
def side_label(r):
    """«вдоль короткой стены» / «вдоль длинной стены» — где стоит веранда или выносы."""
    return 'вдоль длинной стены' if r.get('extension_side')=='long' else 'вдоль короткой стены'
def spec_lines(r):
    """Описание комплектации — общий источник для Telegram, сайта и PDF."""
    lines=[f"Сруб: {r['L']:g} × {r['W']:g} м • {r['floors']} эт.",(f"Высота стен: 1 эт. {r['H']:g} м, 2 эт. {r['H2']:g} м • Бревно: {DIAMETER_LABELS[r['D']]}" if r['floors']==2 else f"Высота стен: {r['H']:g} м • Бревно: {DIAMETER_LABELS[r['D']]}"),(f"Рубленые фронтоны: высота {r['ridge']:g} м" if r['ridge'] else 'Рубленые фронтоны: без фронтонов')]
    pc=r.get('partition_count')
    each=('' if r['floors']!=2 else ' на каждом этаже' if r.get('partitions2',True) else ' только на первом этаже')
    lines.append((f"Перегородки: {pc} шт. — {partition_label(pc,r['L'],r['W'])}{each}, включены в стены сруба." if pc else f"Перегородки: {r.get('partition_length',0):g} м{each or ' суммарно'}, включены в стены сруба.") if r.get('partitions') else 'Перегородки: без перегородок.')
    sd=side_label(r)
    if r['veranda_length']:lines.append(f"Веранда: {r['veranda_length']:g} × {r['veranda_width']:g} м, {sd}. Столбы высотой {r['H']:g} м.")
    if r['overhang_length']:lines.append(f"Выносы: {r['overhang_length']:g} м (длина каждого бревна), {sd}.")
    lines.append('Первый венец в плоскость: '+('да, +10 000 ₽ к стоимости сруба.' if r['flat_crown'] else 'нет.'))
    if r.get('cut_style') in CUT_STYLES:lines.append(f"Вид рубки: {CUT_STYLES[r['cut_style']]} — на стоимость не влияет.")
    return lines
def delivery_note(r):
    return NOTICE if r['delivery']['cost'] else 'Самовывоз из г. Никольск, Пензенская обл.'
EXTRAS_NOTE='Дополнительно мы можем установить крышу и пиломатериалы. Кран и манипулятор обсуждаются отдельно вместе с утеплителем. Свяжитесь с нами для уточнения.'
PHONE='+7 999 884-19-36'
def format_result(r):
    lines=['<b>ГРОМОВ ЛЕС | Ваш проект</b>','Ручная рубка. Натуральное дерево. Создаём под вас.','']+spec_lines(r)
    lines+=['','<b>Стоимость по позициям</b>']+[f'{label}: {fmt(amount)} ₽' for label,amount in cost_items(r)]
    lines+=['',f"<b>Итого: {fmt(r['total'])} ₽</b>",'Предварительное КП. Стоимость подтвердим после уточнения деталей.']
    lines.append(delivery_note(r))
    lines+=['',EXTRAS_NOTE,'','Обсудим детали? '+PHONE,'Смотрите проекты, подписывайтесь: '+CHANNEL]
    return '\n'.join(lines)
