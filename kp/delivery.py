import json
import math
from decimal import Decimal, ROUND_CEILING

# Справочник расстояний от г. Никольск, Пензенская область (км).
CITIES = json.loads('''{"Пенза":200,"Саратов":470,"Балаково":510,"Кузнецк":120,"Заречный":230,"Сердобск":290,"Каменка":180,"Нижний Ломов":280,"Москва":700,"Рязань":550,"Тольятти":420,"Самара":480,"Ульяновск":300,"Сызрань":350,"Ярославль":850,"Углич":920,"Рыбинск":900,"Иваново":750,"Владимир":650,"Нижний Новгород":550,"Чебоксары":480,"Казань":600,"Тула":650,"Калуга":700,"Тверь":850,"Санкт-Петербург":1400,"Воронеж":650,"Липецк":600,"Тамбов":450,"Волгоград":700,"Астрахань":900,"Оренбург":800,"Челябинск":1200,"Екатеринбург":1400,"Пермь":1100,"Киров":800,"Кинешма":800,"Кострома":850,"Смоленск":950,"Брянск":900,"Орел":750,"Курск":850,"Белгород":950,"Ростов-на-Дону":950,"Краснодар":1300,"Сочи":1600,"Муром":550,"Арзамас":450,"Саранск":180,"Уфа":800,"Ижевск":900}''')
NOTICE = 'Предварительный расчёт, точную стоимость подтвердим после уточнения'
DELIVERY_RATE = 150        # ₽ за км
DELIVERY_MIN = 25000       # фиксированная цена до Пензы включительно
DELIVERY_FLAT_KM = 200     # Никольск → Пенза

def delivery_quote(mode='pickup', city=None, distance=None):
    if mode == 'pickup':
        return {'mode': mode, 'distance': 0, 'cost': 0, 'city': ''}
    if mode == 'city':
        if not isinstance(city, str) or city not in CITIES:
            raise ValueError('Выберите город из списка.')
        distance = CITIES[city]
    elif mode != 'manual':
        raise ValueError('Выберите доставку или самовывоз.')
    try:
        if isinstance(distance, bool):
            raise ValueError
        km = Decimal(str(distance).strip().replace(',', '.'))
        if not km.is_finite() or not 10 <= km <= 5000:
            raise ValueError
    except Exception:
        raise ValueError('Введите расстояние от 10 до 5000 км.') from None
    if km <= DELIVERY_FLAT_KM:
        cost = DELIVERY_MIN
    else:
        cost = int((km * DELIVERY_RATE / 1000).to_integral_value(rounding=ROUND_CEILING)) * 1000
    return {'mode': mode, 'distance': float(km), 'cost': cost, 'city': city if mode == 'city' else 'Ваш населённый пункт'}
