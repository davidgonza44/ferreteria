"""Defensa F0-3 y F0-6 más consultas del chatbot (SQLite desechable, en proceso).

- F0-3: Inventario crea una solicitud manual de reposición desde Solicitudes y el
  Asistente la ve «Abierta».
- F0-6: un servicio (Product.is_service) no es mercancía agotada: no aparece en
  alertas, KPI de stock, productos críticos, notificaciones ni listas de bajo stock.
- Chatbot: frases naturales de existencia, código suelto, nombre parcial, montos con
  moneda y servicios que responden «es un servicio».
"""
import unittest

from approval_test_support import IsolatedCase

from app.extensions import db
from app.models import Product
from app.models.notification import Notification
from app.models.replenishment_request import ReplenishmentRequest
from app.services import critical_product_service, notification_service


class DefensaCase(IsolatedCase):
    def setUp(self):
        super().setUp()
        category_id = self.product.category_id

        def product(code, name, stock, minimum, price="5.00", **extra):
            return Product(code=code, name=name, category_id=category_id, current_stock=stock, minimum_stock=minimum,
                           purchase_price=1, sale_price=price, purchase_price_currency="USD",
                           sale_price_currency="USD", is_active=True, **extra)

        self.cement = product("CEM-001", "Cemento gris Portland 42,5 kg", 3, 5, price="12.40")
        self.white = product("CEM-002", "Cemento blanco 25 kg", 8, 2)
        self.cable = product("ELE-012", "Cable THW 12 AWG rollo", 4, 1)
        self.hammer = product("HER-001", "Martillo de uña 16 oz", 6, 2)
        # Mínimo positivo a propósito: antes salía «Agotado» y «Crítico».
        self.freight = product("SRV-FLETE", "E2E FLETE", 0, 2, is_service=True)
        db.session.add_all([self.cement, self.white, self.cable, self.hammer, self.freight])
        db.session.commit()

    def ask(self, message, role="inventario"):
        response = self.clients[role].post("/api/chatbot/message", json={"message": message})
        self.assertEqual(response.status_code, 200, (message, response.get_json()))
        return response.get_json()

    def codes(self, items, key="code"):
        return {item[key] for item in items}


class ChatbotPhrasings(DefensaCase):
    def assert_cements(self, body, intent):
        self.assertEqual(body["status"], "needs_clarification", body)
        self.assertEqual(body["intent"], intent, body)
        self.assertEqual(self.codes(body["data"]["items"]), {"CEM-001", "CEM-002"})

    def test_stock_questions_without_exact_names(self):
        self.assert_cements(self.ask("¿cuánto stock hay de cemento?"), "product_stock")
        self.assert_cements(self.ask("¿Hay cemento?"), "product_stock")
        self.assert_cements(self.ask("cuánto cemento queda"), "product_stock")
        self.assert_cements(self.ask("cemento"), "product_by_name")

        gray = self.ask("cuanto stock hay de cemento gris")
        self.assertEqual(gray["status"], "ok", gray)
        self.assertEqual(gray["data"]["product"]["code"], "CEM-001")
        self.assertEqual(gray["data"]["product"]["current_stock"], 3)
        self.assertIn("stock actual", gray["message"])

    def test_code_alone_and_partial_name(self):
        code = self.ask("HER-001")
        self.assertEqual((code["status"], code["data"]["product"]["code"]), ("ok", "HER-001"), code)
        partial = self.ask("Cable THW 12")
        self.assertEqual((partial["status"], partial["data"]["product"]["code"]), ("ok", "ELE-012"), partial)

    def test_unrelated_text_stays_unknown(self):
        body = self.ask("xyzzy plugh")
        self.assertEqual((body["intent"], body["status"]), ("unknown", "unknown"), body)
        self.assertEqual(self.ask("hola")["intent"], "greeting")

    def test_price_shows_currency_only_for_allowed_roles(self):
        priced = self.ask("precio de cemento gris", role="vendedor")
        self.assertEqual(priced["status"], "ok", priced)
        self.assertIn("USD 12,40", priced["message"])
        self.assertEqual(priced["data"]["product"]["sale_price_currency"], "USD")
        self.assertEqual(priced["data"]["product"]["sale_price"], 12.4)
        # Inventario no ve precios: la frase de precio se rechaza y el detalle no los trae.
        denied = self.clients["inventario"].post("/api/chatbot/message", json={"message": "precio de cemento gris"})
        self.assertEqual(denied.status_code, 403, denied.get_json())
        detail = self.ask("HER-001")["data"]["product"]
        self.assertNotIn("sale_price", detail)
        self.assertNotIn("sale_price_currency", detail)

    def test_service_answers_service_instead_of_stock(self):
        for message in ("stock de E2E FLETE", "¿Hay E2E FLETE?", "SRV-FLETE"):
            body = self.ask(message)
            self.assertEqual(body["status"], "ok", body)
            self.assertIn("es un servicio", body["message"], message)
            product = body["data"]["product"]
            self.assertEqual(product["availability"], "service")
            self.assertNotIn("current_stock", product)
        for message in ("productos agotados", "productos bajo stock"):
            items = self.ask(message)["data"].get("items", [])
            self.assertNotIn("SRV-FLETE", self.codes(items), message)
        self.assertIn("CEM-001", self.codes(self.ask("productos bajo stock")["data"]["items"]))


class ServicesOutOfStockAlerts(DefensaCase):
    def test_model_status(self):
        self.assertEqual(self.freight.stock_status, "service")
        self.assertFalse(self.freight.is_low_stock)
        self.assertEqual(self.cement.stock_status, "bajo_stock")
        self.assertEqual(self.freight.to_dict()["stock_status"], "service")

    def test_dashboard_inventory_and_shell(self):
        summary = self.clients["admin"].get("/api/dashboard/summary")
        self.assertEqual(summary.status_code, 200, summary.get_json())
        data = summary.get_json()
        self.assertNotIn(self.freight.id, {item["id"] for item in data["stock_alerts"]["items"]})
        self.assertIn(self.cement.id, {item["id"] for item in data["stock_alerts"]["items"]})
        self.assertEqual(data["kpis"]["active_alerts"]["value"], 1)  # solo CEM-001 bajo stock

        inventory = self.clients["inventario"].get("/api/inventory/summary-dashboard")
        self.assertEqual(inventory.status_code, 200, inventory.get_json())
        inv = inventory.get_json()
        self.assertEqual((inv["kpis"]["low_stock"]["value"], inv["kpis"]["out_of_stock"]["value"]), (1, 0))
        self.assertNotIn(self.freight.id, {item["id"] for item in inv["lowest_stock"]["items"]})
        self.assertNotIn(self.freight.id, {item["id"] for item in inv["stock_alerts"]["items"]})

        alerts = self.clients["inventario"].get("/api/shell/alerts").get_json()
        self.assertNotIn(self.freight.id, {item["id"] for item in alerts["items"]})
        if not alerts.get("disabled"):
            self.assertEqual((alerts["count"], alerts["out_of_stock"]), (1, 0))

        page = self.clients["admin"].get("/", follow_redirects=True)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("E2E FLETE", page.get_data(as_text=True))

    def test_low_stock_lists(self):
        for path in ("/api/inventory/low-stock", "/api/products/low-stock"):
            body = self.clients["inventario"].get(path).get_json()
            self.assertEqual(self.codes(body["items"]), {"CEM-001"}, path)
            self.assertEqual(body["count"], 1, path)
        report = self.clients["admin"].get("/api/reports/low-stock-products").get_json()
        self.assertEqual(self.codes(report["items"]), {"CEM-001"})
        dashboard = self.clients["admin"].get("/api/reports/dashboard-summary").get_json()
        self.assertEqual(dashboard["low_stock_products"], 1)

    def test_critical_products_skip_services(self):
        risk = critical_product_service.assess(0, 2, 3.0, True, is_service=True)
        self.assertEqual(risk.level, critical_product_service.RISK_LOW)
        self.assertFalse(risk.out_of_stock or risk.low_stock or risk.high_rotation)
        self.assertEqual(critical_product_service.assess(0, 2, None, False).level, critical_product_service.RISK_CRITICAL)
        from app.services import predictive_analysis_service
        analysis = predictive_analysis_service.analyze()
        items = {item.product.id: item for item in analysis.items}
        self.assertEqual(items[self.freight.id].risk.level, critical_product_service.RISK_LOW)
        self.assertFalse(items[self.freight.id].risk.out_of_stock)

    def test_no_stock_notifications_for_services(self):
        with self.app.test_request_context():  # el enlace de la notificación usa url_for
            notification_service.product_stock_changed(self.freight)
            notification_service.sync_stock_alerts()
            db.session.commit()
        self.assertEqual(Notification.query.filter_by(entity_type="product", entity_id=self.freight.id).count(), 0)
        if notification_service.is_available():
            self.assertGreater(Notification.query.filter_by(entity_type="product", entity_id=self.cement.id).count(), 0)


class ManualReplenishmentRequest(DefensaCase):
    def test_button_only_for_the_creating_role_and_without_services(self):
        html = self.clients["inventario"].get("/purchases/requests").get_data(as_text=True)
        self.assertIn('id="sr-new-open"', html)
        self.assertIn("ix_request_new.js", html)
        self.assertIn("Cemento gris Portland 42,5 kg (CEM-001)", html)
        self.assertNotIn("SRV-FLETE", html)
        for role in ("asistente", "admin"):
            page = self.clients[role].get("/purchases/requests")
            self.assertEqual(page.status_code, 200, role)
            self.assertNotIn('id="sr-new-open"', page.get_data(as_text=True), role)

    def test_inventory_creates_and_assistant_sees_it_open(self):
        body = {"items": [{"product_id": self.cement.id, "quantity": 10}, {"product_id": self.cable.id, "quantity": 2}],
                "notes": "Reposición manual para la defensa", "idempotency_key": "sr-defensa-0001"}
        created = self.clients["inventario"].post("/api/replenishment-requests", json=body)
        self.assertEqual(created.status_code, 201, created.get_json())
        row = created.get_json()
        self.assertEqual((row["status"], row["origin"]), ("open", "manual"))
        self.assertEqual({item["product_code"]: item["quantity"] for item in row["items"]}, {"CEM-001": 10, "ELE-012": 2})
        again = self.clients["inventario"].post("/api/replenishment-requests", json=body)
        self.assertEqual(again.get_json()["id"], row["id"])  # reintento con la misma clave: sin duplicado
        self.assertEqual(ReplenishmentRequest.query.count(), 1)

        seen = self.clients["asistente"].get(f"/api/replenishment-requests/{row['id']}").get_json()
        self.assertEqual(seen["status_label"], "Abierta")
        listing = self.clients["asistente"].get("/purchases/requests").get_data(as_text=True)
        self.assertIn(row["request_number"], listing)
        self.assertIn("Abierta", listing)

    def test_invalid_requests_are_rejected_without_records(self):
        client = self.clients["inventario"]
        for items in ([{"product_id": self.cement.id, "quantity": 0}], [{"product_id": self.cement.id, "quantity": 1.5}],
                      [{"product_id": self.freight.id, "quantity": 1}], []):
            response = client.post("/api/replenishment-requests", json={"items": items})
            self.assertEqual(response.status_code, 400, (items, response.get_json()))
            self.assertTrue(response.get_json().get("error"))
        denied = self.clients["asistente"].post("/api/replenishment-requests",
                                                json={"items": [{"product_id": self.cement.id, "quantity": 1}]})
        self.assertEqual(denied.status_code, 403, denied.get_json())
        self.assertEqual(ReplenishmentRequest.query.count(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
