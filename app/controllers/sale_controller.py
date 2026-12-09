"""Controlador de ventas: traduce HTTP <-> servicio y adapta la lista/detalle vivos a la
geometría de referencia (misma forma que los fixtures de sales_reference)."""
from decimal import Decimal

from flask import jsonify, request, url_for

from app.controllers.dashboard_controller import _page_items, _sale_stamp
from app.models.sale import PAYMENT_METHODS
from app.services import sale_service
from app.services.exceptions import ValidationError

LIST_PER_PAGE = 10
_STATUS_TONE = {"completed": "green"}


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        raise ValidationError("El cuerpo de la petición debe ser un JSON válido.")
    return data


def create_sale():
    sale, created = sale_service.create_sale(_json_body())
    payload = sale_service.get_sale(sale.sale_number).to_dict()
    payload["message"] = f"Venta {sale.sale_number} registrada correctamente."
    return jsonify(payload), 201 if created else 200


def list_sales():
    return jsonify(sale_service.list_sales(request.args.to_dict()))


def get_sale(sale_number: str):
    return jsonify(sale_service.get_sale(sale_number).to_dict())


def sale_products():
    return jsonify(sale_service.sale_products(request.args.to_dict()))


def sale_options():
    return jsonify(sale_service.sale_options())


_SYMBOLS = {"USD": "$", "VES": "Bs."}


def _cur(value, currency) -> str:
    """Monto con el símbolo de la moneda registrada en la venta; sin moneda, solo el número."""
    symbol = _SYMBOLS.get(currency)
    amount = f"{Decimal(value):,.2f}"
    return f"{symbol} {amount}" if symbol else amount


def _badge(sale: dict) -> tuple:
    return sale["status_label"], _STATUS_TONE.get(sale["status"], "gray")


def _pagination(data: dict, noun: str) -> dict:
    first = (data["page"] - 1) * data["per_page"] + 1 if data["total"] else 0
    last = min(data["page"] * data["per_page"], data["total"])
    return {"summary": f"Mostrando {first} a {last} de {data['total']} {noun}" if data["total"] else f"Sin {noun} registradas",
            "page": data["page"], "pages": data["pages"], "items": _page_items(data["page"], data["pages"])}


def sales_list_view(params: dict) -> dict:
    """Lista real de ventas (GET /api/sales) con filtros del servidor: búsqueda, fechas, método."""
    query = {k: params.get(k, "") for k in ("search", "date_from", "date_to", "payment_method")}
    data = sale_service.list_sales({**{k: v for k, v in query.items() if v}, "page": params.get("page", 1), "per_page": LIST_PER_PAGE})
    return {
        "filters": {**query, "methods": list(PAYMENT_METHODS.items())},
        "columns": ["Venta", "Fecha", "Cliente", "Productos", "Método de pago", "Total", "Estado", "Acciones"],
        "rows": [{
            "number": s["sale_number"], "href": url_for("pages.sale_detail", sale_number=s["sale_number"]),
            "date": _sale_stamp(s["sold_at"]), "customer": s["customer"]["name"] if s["customer"] else "—",
            "units": s["units"], "method": s["payment_method_label"], "total": _cur(s["total"], s["currency"]), "status": _badge(s),
        } for s in data["items"]],
        "pagination": _pagination(data, "ventas"),
        "total": data["total"],
    }


def sale_detail_view(sale_number: str) -> dict:
    """Detalle real de una venta con la forma del fixture SALE_DETAIL (solo lectura)."""
    sale = sale_service.get_sale(sale_number).to_dict()
    customer = sale["customer"] or {}
    _c = lambda value: _cur(value, sale["currency"])
    cash_rows = []
    if sale["payment_method"] == "cash":
        cash_rows = [(label, _c(sale[field]) if sale[field] is not None else "No registrado (venta histórica)", None, None)
                     for label, field in (("Efectivo recibido", "cash_received"), ("Vuelto", "change_due"))]
    return {
        "number": sale["sale_number"], "title": f"Venta #{sale['sale_number']}", "status": _badge(sale),
        "subtitle": "Información detallada de la venta.",
        "info": {"title": "Información general", "rows": [
            ("Fecha y hora", _sale_stamp(sale["sold_at"]), None, None),
            ("Cliente", customer.get("name", "—"), None, f"RIF: {customer['tax_id']}" if customer.get("tax_id") else None),
            ("Vendedor", sale["seller"]["name"] or "—", None, None),
            ("Método de pago", sale["payment_method_label"], None, None),
            ("Condición de pago", sale["payment_condition_label"], None, None),
            ("Moneda", sale["currency_label"], None, None),
            ("Estado", _badge(sale), "badge", None),
        ] + cash_rows},
        "totals": {"title": "Totales", "rows": [("Subtotal", _c(sale["subtotal"])), ("Descuento", _c(sale["discount_total"]))],
                   "total": ("Total", _c(sale["total"]))},
        "tabs": [f"Productos ({len(sale['items'])})"],
        "print_url": url_for("pages.sale_print", sale_number=sale["sale_number"]),
        "columns": ["#", "Producto", "Código", "Precio Unit.", "Cantidad", "Descuento", "Total"],
        "rows": [({"name": i["product_name"], "src": i["image_url"]}, i["product_code"], _c(i["unit_price"]), str(i["quantity"]),
                  f"{float(i['discount_percent']):g}%", _c(i["line_total"])) for i in sale["items"]],
        "pagination": {"summary": f"Mostrando {len(sale['items'])} renglones", "pages": [], "per_page": None},
    }


def sale_print_view(sale_number: str) -> dict:
    """Factura imprimible de una venta real, con la misma forma que el fixture SALE_PRINT."""
    from app.services import settings_service
    row = sale_service.get_sale(sale_number)
    sale = row.to_dict()
    customer = row.customer
    _c = lambda value: _cur(value, row.currency)
    company = settings_service.get(settings_service.COMPANY_NAME)
    tax_id = settings_service.get(settings_service.COMPANY_TAX_ID)
    from app.models.sale import PAYMENT_CONDITIONS
    meta = [("Fecha:", _sale_stamp(sale["sold_at"]), None),
            ("Vendedor:", row.seller.name if row.seller else "—", None),
            ("Método de pago:", PAYMENT_METHODS.get(row.payment_method, row.payment_method), None),
            ("Condición de pago:", PAYMENT_CONDITIONS.get(row.payment_condition, row.payment_condition), None),
            ("Moneda:", sale["currency_label"], None),
            ("Estado:", sale["status_label"], "green")]
    if row.payment_method == "cash" and row.cash_received is not None:
        meta += [("Efectivo recibido:", _c(row.cash_received), None), ("Vuelto:", _c(row.change_due), None)]
    totals = [("Subtotal:", _c(row.subtotal))]
    if row.discount_total:
        totals.append(("Descuento:", "- " + _c(row.discount_total)))
    return {
        "file": f"comprobante_{row.sale_number}.pdf", "page": "1 / 1", "zoom": "100%",
        "brand": (company, "Sistema de Inventario"), "doc_title": "COMPROBANTE DE VENTA", "number": f"#{row.sale_number}",
        "company": [company] + ([f"RIF: {tax_id}"] if tax_id else []),
        "customer": ["Cliente:", customer.name] + ([f"RIF/CI: {customer.tax_id}"] if customer.tax_id else [])
                    + ([f"Tel: {customer.phone}"] if customer.phone else []),
        "meta": meta,
        "columns": ["#", "Producto", "Código", "Cantidad", "P. Unitario", "Subtotal"],
        "rows": [(line.product_name, line.product_code, line.quantity, _c(line.unit_price), _c(line.line_total))
                 for line in row.lines],
        "totals": totals,
        "total": ("TOTAL:", _c(row.total)),
    }

