"""Validaciones de entrada para la defensa (F0-1, F0-2, F0-7), en SQLite desechable.

Productos: nombre y montos que exceden las columnas responden 400 y no 500; los montos
con más de dos decimales se rechazan y no se redondean. Proveedores, clientes y perfil
comparten el mismo validador de RIF, teléfono y correo.
"""
import unittest

from approval_test_support import IsolatedCase

from app.extensions import db
from app.models import Product
from app.models.purchase import Supplier
from app.utils import validators


class ProductLimits(IsolatedCase):
    def body(self, code, **extra):
        return {"code": code, "name": "Producto " + code, "category_id": self.product.category_id, "unit": "unidad",
                "minimum_stock": 0, "purchase_price": "1.00", "sale_price": "5.00",
                "purchase_price_currency": "USD", "sale_price_currency": "USD", **extra}

    def create(self, code, **extra):
        return self.clients["asistente"].post("/api/products", json=self.body(code, **extra))

    def assert_rejected(self, response, fragment):
        self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
        self.assertIn(fragment, response.json["error"])

    def test_huge_price_is_rejected_on_create_and_update(self):
        before = Product.query.count()
        self.assert_rejected(self.create("BIG-1", sale_price=99999999999999), "9.999.999.999,99")
        self.assert_rejected(self.create("BIG-2", purchase_price="99999999999999"), "9.999.999.999,99")
        self.assertEqual(Product.query.count(), before)
        update = self.clients["asistente"].put(f"/api/products/{self.product.id}", json={
            "sale_price": "99999999999999", "sale_price_currency": "USD"})
        self.assertEqual(update.status_code, 400, update.json)

    def test_max_price_is_accepted(self):
        created = self.create("MAX-1", sale_price="9999999999.99")
        self.assertEqual(created.status_code, 201, created.json)

    def test_long_name_and_code_are_rejected(self):
        self.assert_rejected(self.create("LONG-1", name="x" * 300), "150 caracteres")
        self.assert_rejected(self.create("C" * 51), "50 caracteres")
        self.assert_rejected(self.create("UNIT-1", unit="u" * 31), "30 caracteres")
        self.assertEqual(self.create("LONG-2", name="x" * 150).status_code, 201)

    def test_more_than_two_decimals_is_rejected_not_rounded(self):
        self.assert_rejected(self.create("DEC-1", sale_price="1.999"), "como máximo 2 decimales")
        self.assert_rejected(self.create("DEC-2", purchase_price="0.005"), "como máximo 2 decimales")
        update = self.clients["asistente"].put(f"/api/products/{self.product.id}", json={
            "sale_price": "1.999", "sale_price_currency": "USD"})
        self.assert_rejected(update, "como máximo 2 decimales")

    def test_two_decimals_are_kept(self):
        created = self.create("DEC-OK", sale_price="1.99")
        self.assertEqual(created.status_code, 201, created.json)
        db.session.expire_all()
        self.assertEqual(str(db.session.get(Product, created.json["id"]).sale_price), "1.99")


class SupplierContact(IsolatedCase):
    def body(self, **extra):
        return {"name": "Ferremax C.A.", "tax_id": "J-41000001-1", "contact_name": "Ana Pérez",
                "phone": "0241-8123344", "email": "compras@ferremax.example", "category": "Ferretería",
                "is_active": True, **extra}

    def post(self, **extra):
        return self.clients["asistente"].post("/api/suppliers", json=self.body(**extra))

    def test_invalid_rif_is_rejected(self):
        for tax_id in ("12345", "J-1", "X-12345678-9"):
            response = self.post(tax_id=tax_id)
            self.assertEqual(response.status_code, 400, (tax_id, response.json))
            self.assertEqual(response.json["error"], validators.RIF_MESSAGE)

    def test_invalid_phone_is_rejected(self):
        for phone in ("no tiene", "0212"):
            response = self.post(phone=phone)
            self.assertEqual(response.status_code, 400, (phone, response.json))
            self.assertEqual(response.json["error"], validators.PHONE_MESSAGE)

    def test_invalid_email_is_rejected(self):
        response = self.post(email="abc")
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(response.json["error"], validators.EMAIL_MESSAGE)

    def test_valid_rif_and_phone_are_saved(self):
        response = self.post()
        self.assertEqual(response.status_code, 201, response.json)
        supplier = db.session.get(Supplier, response.json["id"])
        self.assertEqual((supplier.tax_id, supplier.phone), ("J-41000001-1", "0241-8123344"))
        other = self.post(name="Otro C.A.", tax_id="v-15123456", phone="0414-4123456")
        self.assertEqual(other.status_code, 201, other.json)
        self.assertEqual(db.session.get(Supplier, other.json["id"]).tax_id, "V-15123456")


class SameMessageEverywhere(IsolatedCase):
    def test_customer_rejects_with_the_same_messages(self):
        client = self.clients["admin"]
        rif = client.post("/api/customers", json={"name": "Cliente", "tax_id": "12345"})
        self.assertEqual((rif.status_code, rif.json["error"]), (400, validators.RIF_MESSAGE))
        phone = client.post("/api/customers", json={"name": "Cliente", "phone": "no tiene"})
        self.assertEqual((phone.status_code, phone.json["error"]), (400, validators.PHONE_MESSAGE))
        ok = client.post("/api/customers", json={"name": "Cliente", "tax_id": "j 41000001 1", "phone": "0414-4123456"})
        self.assertEqual(ok.status_code, 201, ok.json)
        self.assertEqual(ok.json["tax_id"], "J-41000001-1")

    def test_profile_rejects_with_the_same_messages(self):
        client = self.clients["vendedor"]
        phone = client.patch("/api/auth/me/profile", json={"phone": "abc"})
        if phone.status_code == 503:
            self.skipTest("Columnas extendidas del perfil no disponibles en este esquema.")
        self.assertEqual((phone.status_code, phone.json["error"]), (400, validators.PHONE_MESSAGE))
        email = client.patch("/api/auth/me/profile", json={"email": "abc"})
        self.assertEqual((email.status_code, email.json["error"]), (400, validators.EMAIL_MESSAGE))
        ok = client.patch("/api/auth/me/profile", json={"phone": "0414-4123456"})
        self.assertEqual(ok.status_code, 200, ok.json)

    def test_user_creation_rejects_with_the_same_email_message(self):
        response = self.clients["admin"].post("/api/users", json={
            "name": "Nuevo", "email": "abc", "username": "nuevo", "password": "Clave-Segura-2026", "role": "vendedor"})
        self.assertEqual((response.status_code, response.json["error"]), (400, validators.EMAIL_MESSAGE))


if __name__ == "__main__":
    unittest.main()
