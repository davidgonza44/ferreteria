"""Pruebas de caja blanca por caminos básicos (capítulo IV, sección de pruebas).

Cada clase recorre los caminos independientes de una función, numerados igual que en su grafo
de flujo: C1, C2, ... La complejidad ciclomática V(G) de cada función fija cuántos caminos hay.
Base SQLite en memoria (approval_test_support): no abre MySQL ni envía mensajes.

    python scripts/test_caminos_basicos.py -v
"""
import unittest
from decimal import Decimal

from approval_test_support import IsolatedCase
from test_purchase_tutor_20261005 import TutorFlowCase

from app.extensions import db
from app.models import Product, Sale, StockMovement, User
from app.models.purchase import PurchaseOrder
from app.services import predictive_metrics_service, sale_service
from app.services.exceptions import ValidationError


class CaminosWape(unittest.TestCase):
    """predictive_metrics_service.wape · V(G) = 3."""

    def test_c1_sin_pares_no_hay_wape(self):
        self.assertIsNone(predictive_metrics_service.wape([], []))

    def test_c2_demanda_registrada_en_cero_no_divide(self):
        self.assertIsNone(predictive_metrics_service.wape([0, 0], [1, 2]))

    def test_c3_calcula_el_error_porcentual(self):
        self.assertAlmostEqual(predictive_metrics_service.wape([4, 0, 6], [5, 1, 3]), 50.0)


class CaminosCobroEfectivo(unittest.TestCase):
    """sale_service._settle_cash · V(G) = 5."""

    def venta(self, subtotal, total):
        return Sale(subtotal=Decimal(subtotal), total=Decimal(total))

    def test_c1_total_mayor_al_maximo(self):
        with self.assertRaisesRegex(ValidationError, "supera el máximo"):
            sale_service._settle_cash(self.venta("10000000000.00", "10000000000.00"), None)

    def test_c2_subtotal_mayor_al_maximo_aunque_el_total_quepa(self):
        with self.assertRaisesRegex(ValidationError, "supera el máximo"):
            sale_service._settle_cash(self.venta("10000000000.00", "9000000000.00"), None)

    def test_c3_pago_sin_efectivo_no_calcula_vuelto(self):
        venta = self.venta("46.00", "42.60")
        sale_service._settle_cash(venta, None)
        self.assertIsNone(venta.cash_received)
        self.assertIsNone(venta.change_due)

    def test_c4_efectivo_menor_al_total(self):
        with self.assertRaisesRegex(ValidationError, "no cubre el total"):
            sale_service._settle_cash(self.venta("46.00", "42.60"), Decimal("40.00"))

    def test_c5_efectivo_suficiente_calcula_el_vuelto(self):
        venta = self.venta("46.00", "42.60")
        sale_service._settle_cash(venta, Decimal("50.00"))
        self.assertEqual((venta.cash_received, venta.change_due), (Decimal("50.00"), Decimal("7.40")))


class CaminosInicioSesion(IsolatedCase):
    """auth_service.login · V(G) = 6."""

    def setUp(self):
        super().setUp()
        for name, active in (("inventario", True), ("vendedor", False)):
            user = self.users[name]
            user.set_password("Clave-Prueba-2026")
            user.is_active = active
        db.session.commit()
        self.anon = self.app.test_client()

    def login(self, identifier, password):
        return self.anon.post("/api/auth/login", json={"identifier": identifier, "password": password})

    def assert_error(self, response, status, fragment):
        self.assertEqual(response.status_code, status, response.get_json())
        self.assertIn(fragment, response.get_json()["error"])

    def test_c1_falta_el_usuario(self):
        self.assert_error(self.login("", "Clave-Prueba-2026"), 400, "obligatorios")

    def test_c2_falta_la_contrasena(self):
        self.assert_error(self.login("inventario", ""), 400, "obligatorios")

    def test_c3_usuario_inexistente(self):
        self.assert_error(self.login("nadie", "Clave-Prueba-2026"), 401, "Credenciales inválidas")

    def test_c4_contrasena_incorrecta_da_el_mismo_mensaje(self):
        self.assert_error(self.login("inventario", "Otra-Clave-2026"), 401, "Credenciales inválidas")

    def test_c5_usuario_inactivo(self):
        self.assert_error(self.login("vendedor", "Clave-Prueba-2026"), 401, "inactivo")

    def test_c6_credenciales_validas_abren_la_sesion(self):
        response = self.login("inventario@example.invalid", "Clave-Prueba-2026")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.anon.get("/api/auth/me").status_code, 200)


class CaminosSalidaInventario(IsolatedCase):
    """inventory_service.register_exit · V(G) = 6 (validaciones del producto y de la cantidad)."""

    def setUp(self):
        super().setUp()
        self.inactive = Product(code="TEST-02", name="Producto inactivo", category_id=self.product.category_id,
                                current_stock=5, minimum_stock=0, purchase_price=2, sale_price=3,
                                purchase_price_currency="USD", sale_price_currency="USD", is_active=False)
        db.session.add(self.inactive)
        db.session.commit()

    def salida(self, product_id, quantity):
        return self.clients["inventario"].post("/api/inventory/exit", json={
            "product_id": product_id, "quantity": quantity, "reason": "Prueba de caminos"})

    def assert_rejected(self, response, status, fragment):
        self.assertEqual(response.status_code, status, response.get_json())
        self.assertIn(fragment, response.get_json()["error"])
        self.assertEqual(self.stock(), 10)
        self.assertEqual(StockMovement.query.count(), 0)

    def test_c1_identificador_fuera_de_rango(self):
        self.assert_rejected(self.salida(0, 1), 400, "entero positivo")

    def test_c2_producto_inexistente(self):
        self.assert_rejected(self.salida(999999, 1), 404, "no existe")

    def test_c3_producto_inactivo(self):
        self.assert_rejected(self.salida(self.inactive.id, 1), 409, "inactivo")

    def test_c4_cantidad_no_positiva(self):
        self.assert_rejected(self.salida(self.product.id, 0), 400, "mayor a cero")

    def test_c5_cantidad_mayor_al_stock(self):
        self.assert_rejected(self.salida(self.product.id, 11), 409, "disponible 10, solicitado 11")

    def test_c6_salida_valida_descuenta_y_deja_el_movimiento(self):
        response = self.salida(self.product.id, 4)
        self.assertEqual(response.status_code, 201, response.get_json())
        self.assertEqual(self.stock(), 6)
        movement = StockMovement.query.one()
        self.assertEqual((movement.movement_type, movement.quantity, movement.previous_stock, movement.new_stock),
                         ("salida", 4, 10, 6))
        self.assertEqual(movement.user_id, self.users["inventario"].id)


class CaminosAprobacionCompra(TutorFlowCase):
    """purchase_service.decide_order · V(G) = 6."""

    def decide(self, order, action="approve", **body):
        return self.clients["admin"].post(f"/api/purchases/{order['id']}/{action}", json=body)

    def test_c1_quien_creo_la_orden_no_la_decide(self):
        order = self.draft()
        row = db.session.get(PurchaseOrder, order["id"])
        row.created_by_user_id = self.users["admin"].id  # fuerza el camino: el aprobador es el creador
        db.session.commit()
        response = self.decide(order)
        self.assertEqual(response.status_code, 403, response.get_json())
        self.assertIn("propia orden", response.get_json()["error"])

    def test_c2_orden_que_ya_no_esta_pendiente(self):
        order = self.draft()
        self.assertEqual(self.decide(order).status_code, 200)
        response = self.decide(order)
        self.assertEqual(response.status_code, 409, response.get_json())
        self.assertIn("ya no está pendiente", response.get_json()["error"])

    def test_c3_aprobar_revalida_y_rechaza_un_producto_inactivo(self):
        order = self.draft()
        db.session.get(Product, self.product.id).is_active = False
        db.session.commit()
        response = self.decide(order)
        self.assertEqual(response.status_code, 409, response.get_json())
        self.assertIn("No se puede aprobar el borrador", response.get_json()["error"])
        self.assertEqual(self.order(order["id"])["status"], "pending_approval")

    def test_c4_aprobar_deja_la_orden_aprobada_sin_mover_stock(self):
        order = self.draft()
        stock = self.stock()
        response = self.decide(order)
        self.assertEqual(response.status_code, 200, response.get_json())
        row = db.session.get(PurchaseOrder, order["id"])
        self.assertEqual((row.status, row.approved_by_user_id), ("approved", self.users["admin"].id))
        self.assertEqual(self.stock(), stock)

    def test_c5_rechazar_sin_motivo(self):
        order = self.draft()
        response = self.decide(order, "reject")
        self.assertEqual(response.status_code, 400, response.get_json())
        self.assertIn("Motivo de rechazo", response.get_json()["error"])
        self.assertEqual(self.order(order["id"])["status"], "pending_approval")

    def test_c6_rechazar_guarda_el_motivo(self):
        order = self.draft()
        response = self.decide(order, "reject", reason="Precio fuera de presupuesto")
        self.assertEqual(response.status_code, 200, response.get_json())
        row = db.session.get(PurchaseOrder, order["id"])
        self.assertEqual((row.status, row.rejection_reason), ("rejected", "Precio fuera de presupuesto"))


if __name__ == "__main__":
    unittest.main()
