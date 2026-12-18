"""Formati dei numeri all'italiana."""


def numero(v, decimali=2, migliaia=True, togli_zeri=False):
    s = f'{v:,.{decimali}f}' if migliaia else f'{v:.{decimali}f}'
    s = s.replace(',', '\x00').replace('.', ',').replace('\x00', '.')
    if togli_zeri and ',' in s:
        s = s.rstrip('0').rstrip(',')
    return s


def m2(v):
    """1660.324 -> '1.660,32 m²' (sempre due decimali)."""
    return numero(v) + ' m²'


def m2_csv(v):
    """Come nei CSV di riferimento: '30,45 m²', '25,8 m²', '11 m²'."""
    return numero(round(v, 2), togli_zeri=True) + ' m²'


def plurale(n, singolare, plurale_):
    return f'{n} {singolare if n == 1 else plurale_}'
