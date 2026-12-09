"""Monto con su moneda, en formato venezolano: «USD 75,00», «Bs. 1.234,50».

Solo presentación: no convierte ni infiere monedas. El llamador indica la moneda.
"""
from decimal import ROUND_HALF_UP, Decimal

_LABELS = {"USD": "USD", "VES": "Bs."}
MISSING_CURRENCY = "Moneda no registrada"


def format_amount(value) -> str:
    """Número con punto de miles y coma decimal, siempre con dos decimales."""
    amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole, frac = f"{abs(amount):,.2f}".split(".")
    text = whole.replace(",", ".") + "," + frac
    return f"-{text}" if amount < 0 else text


def format_money(value, currency) -> str:
    if value is None:
        return "—"
    label = _LABELS.get(currency, currency) or MISSING_CURRENCY
    return f"{label} {format_amount(value)}"
