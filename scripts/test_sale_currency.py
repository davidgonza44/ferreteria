"""Moneda de la venta: se toma del precio de venta del catálogo, una sola por venta y sin convertir.

    python scripts/test_sale_currency.py -v
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.sale import Sale
from app.services import sale_service
from app.services.exceptions import ValidationError


def lines(*currencies):
    return [SimpleNamespace(product=SimpleNamespace(sale_price_currency=c)) for c in currencies]


class MonedaDeLaVenta(unittest.TestCase):
    def test_una_moneda_en_dolares(self):
        self.assertEqual(sale_service._sale_currency(lines("USD", "USD")), "USD")

    def test_una_moneda_en_bolivares(self):
        self.assertEqual(sale_service._sale_currency(lines("VES")), "VES")

    def test_no_mezcla_monedas(self):
        with self.assertRaisesRegex(ValidationError, "No se mezclan monedas"):
            sale_service._sale_currency(lines("USD", "VES"))

    def test_producto_sin_moneda_no_se_vende(self):
        with self.assertRaisesRegex(ValidationError, "sin moneda de venta"):
            sale_service._sale_currency(lines("USD", None))

    def test_moneda_desconocida_no_se_acepta(self):
        with self.assertRaisesRegex(ValidationError, "sin moneda de venta"):
            sale_service._sale_currency(lines("EUR"))

    def test_resumen_dice_la_moneda(self):
        self.assertEqual(Sale(currency="VES", lines=[], subtotal=0, discount_total=0, total=0).to_summary_dict()["currency_label"], "Bolívares (Bs.)")
        self.assertEqual(Sale(currency=None, lines=[], subtotal=0, discount_total=0, total=0).to_summary_dict()["currency_label"], "Moneda no registrada")


if __name__ == "__main__":
    unittest.main()
