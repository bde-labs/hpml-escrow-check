from datetime import date
from decimal import Decimal

SMALL_CREDITOR_ASSETS = dict(zip(range(2022, 2027), map(Decimal, ('2336000000', '2537000000', '2640000000', '2717000000', '2785000000'))))
IDI_ASSETS = dict(zip(range(2022, 2027), map(Decimal, ('10473000000', '11374000000', '11835000000', '12179000000', '12485000000'))))
APPRAISAL_AMOUNT = dict(zip(range(2022, 2027), map(Decimal, ('28500', '31000', '32400', '33500', '34200'))))
SMALL_CREDITOR_SOLD_MAX = 2000
IDI_FIRST_LIENS_MAX = 1000
CANCEL_LTV = Decimal('0.8')
PACE_FROM = date(2026, 3, 1)

def money(value):
    return '{:,}'.format(value)

def hpml_threshold(lien, amount, limit):
    if lien == 'subordinate':
        return Decimal('3.5'), '1026.35(a)(1)(iii)'
    if amount <= limit:
        return Decimal('1.5'), '1026.35(a)(1)(i)'
    return Decimal('2.5'), '1026.35(a)(1)(ii)'

def add_five_years(start):
    try:
        return start.replace(year=start.year + 5), False
    except ValueError:
        return date(start.year + 5, 3, 1), True

def threshold_for(table, year):
    return table.get(year)
