"""Consultas del asistente sobre todos los módulos, además de productos.

Mismo enfoque que chatbot_service: reglas en español sobre el texto normalizado y consultas de
solo lectura a la base. Sin servicios externos. Cada consulta respeta el permiso del rol que la
hace; si el rol no lo tiene, lo dice y no muestra el dato.

answer(message, role) devuelve la respuesta o None para que siga la búsqueda de productos.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import (Customer, DeliveryNote, DeliveryNoteItem, Order, Product, Quote, ReplenishmentRequest, Sale,
                        SaleLine, StockMovement)
from app.models.purchase import STATUS_LABELS as PO_LABELS, ProductSupplier, PurchaseOrder, Supplier
from app.models.sale import PAYMENT_METHODS
from app.models.user import ROLE_VENDEDOR
from app.services.sales_common import utc_boundary
from app.utils.permissions import (CUSTOMERS_READ, INVENTORY_READ, PREDICTIONS_READ, PRODUCTS_VIEW_COST,
                                   PURCHASES_READ, REPORTS_READ, SALES_READ, SUPPLIERS_READ, role_has_permission)

INTENT_SALES = "sales_summary"
INTENT_TOP = "top_products"
INTENT_RECEIVABLE = "receivables"
INTENT_PAYMENTS = "payment_methods"
INTENT_ORDERS = "customer_orders"
INTENT_QUOTES = "customer_quotes"
INTENT_PURCHASES = "purchase_orders"
INTENT_REPLENISHMENT = "replenishment_requests"
INTENT_SUPPLIERS = "suppliers"
INTENT_CUSTOMERS = "customers"
INTENT_FORECAST = "product_forecast"
INTENT_INVENTORY = "inventory_summary"
INTENT_MOVEMENTS = "inventory_movements"
INTENT_KNOWLEDGE = "knowledge"

ROLE_NAMES = {"admin": "Administrador", "inventario": "Inventario", "asistente": "Asistente de compras",
              "vendedor": "Vendedor", "soporte_ti": "Soporte técnico"}


def _n(text: str) -> str:
    from app.services.chatbot_service import normalize_text
    return normalize_text(text)


def _money(value) -> str:
    value = Decimal(value or 0).quantize(Decimal("0.01"))
    entero, decimales = f"{value:,.2f}".split(".")
    return f"${entero.replace(',', '.')},{decimales}"


def _pl(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _reply(intent: str, message: str, suggestions=None, status="ok", data=None) -> dict:
    return {"intent": intent, "status": status, "message": message, "data": data or {},
            "suggestions": suggestions or []}


def _denied(intent: str, area: str, who: str) -> dict:
    return _reply(intent, f"La información de {area} no está disponible para su rol. La consultan: {who}.",
                  status="empty")


# ---------------------------------------------------------------- períodos
def _today() -> date:
    from app.services.inventory_snapshot_service import commercial_today
    return commercial_today()


def _period(text: str) -> tuple[datetime, datetime, str]:
    today = _today()
    if re.search(r"\bayer\b", text):
        start, label = today - timedelta(days=1), "ayer"
        return utc_boundary(start), utc_boundary(today), label
    if re.search(r"\bhoy\b|\bdel dia\b", text):
        start, label = today, "hoy"
    elif re.search(r"\bsemana\b|7 dias|siete dias", text):
        start, label = today - timedelta(days=6), "los últimos 7 días"
    elif re.search(r"\b(ano|año|anual|2026)\b", text):
        start, label = date(today.year, 1, 1), f"lo que va de {today.year}"
    elif re.search(r"mes pasado|mes anterior", text):
        first = today.replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        return utc_boundary(prev), utc_boundary(first), "el mes pasado"
    elif re.search(r"30 dias|treinta dias|ultimo mes", text):
        start, label = today - timedelta(days=29), "los últimos 30 días"
    else:
        start, label = today.replace(day=1), "este mes"
    # Los días son de Caracas; la base guarda UTC: los límites se convierten para no perder la noche.
    return utc_boundary(start), utc_boundary(today + timedelta(days=1)), label


def _local_day(moment: datetime) -> str:
    """Fecha de Caracas de un instante guardado en UTC («31/10/2026»)."""
    from datetime import timezone
    from app.services.inventory_service import COMMERCIAL_ZONE
    return f"{moment.replace(tzinfo=timezone.utc).astimezone(COMMERCIAL_ZONE):%d/%m/%Y}"


def _sales_query(role: str):
    query = Sale.query.filter(Sale.status == "completed")
    if role == ROLE_VENDEDOR and current_user.is_authenticated:
        query = query.filter(Sale.seller_id == current_user.id)  # el vendedor ve sus propias ventas
    return query


def _sees_money(role: str) -> bool:
    return role_has_permission(role, SALES_READ)


def _sees_sales(role: str) -> bool:
    return role_has_permission(role, SALES_READ) or role_has_permission(role, REPORTS_READ)


# ---------------------------------------------------------------- ventas y cobros
def _sales(text: str, role: str) -> dict:
    if not _sees_sales(role):
        return _denied(INTENT_SALES, "ventas", "Administrador, Vendedor, Inventario y Asistente (reportes)")
    start, end, label = _period(text)
    if not _sees_money(role):  # reportes sin precios: solo unidades
        units = (db.session.query(func.coalesce(func.sum(SaleLine.quantity), 0)).join(Sale)
                 .filter(Sale.status == "completed", Sale.sold_at >= start, Sale.sold_at < end).scalar())
        count = Sale.query.filter(Sale.status == "completed", Sale.sold_at >= start, Sale.sold_at < end).count()
        if not count:
            last = (Sale.query.filter(Sale.status == "completed", Sale.sold_at < start)
                    .order_by(Sale.sold_at.desc()).first())
            return _reply(INTENT_SALES, f"No hay ventas registradas en {label}."
                          + (f" La última fue el {_local_day(last.sold_at)}." if last else ""), status="empty",
                          suggestions=["Ventas del mes pasado", "Productos más vendidos"])
        return _reply(INTENT_SALES, f"Ventas ({label}): {_pl(count, 'venta')} con {int(units)} unidades vendidas. "
                                    "Los importes no están disponibles para su rol.")
    rows = _sales_query(role).filter(Sale.sold_at >= start, Sale.sold_at < end)
    count = rows.count()
    if not count:
        return _no_sales(role, label, start)
    total = rows.with_entities(func.sum(Sale.total)).scalar()
    who = "Sus ventas" if role == ROLE_VENDEDOR else "Ventas"
    lines = [f"{who} ({label}): {_pl(count, 'venta')} por {_money(total)} (ticket promedio {_money(total / count)})."]
    for method, n, amount in (rows.with_entities(Sale.payment_method, func.count(), func.sum(Sale.total))
                              .group_by(Sale.payment_method).order_by(func.sum(Sale.total).desc())):
        lines.append(f"• {PAYMENT_METHODS.get(method, method)}: {_pl(n, 'venta')}, {_money(amount)}")
    return _reply(INTENT_SALES, "\n".join(lines), suggestions=["Productos más vendidos", "Ventas por cobrar",
                                                               "Ventas de hoy", "Ventas del mes pasado"])


def _no_sales(role: str, label: str, start: datetime) -> dict:
    """Sin ventas en el período: dice cuándo fue la última y cómo cerró el período anterior."""
    lines = [f"No hay ventas registradas en {label}."]
    last = _sales_query(role).filter(Sale.sold_at < start).order_by(Sale.sold_at.desc()).first()
    if last is None:
        lines.append("Todavía no se ha registrado ninguna venta.")
        return _reply(INTENT_SALES, " ".join(lines), status="empty", suggestions=["¿Cómo registro una venta?"])
    lines.append(f"La última fue el {_local_day(last.sold_at)}: {last.sale_number or 'venta'} por {_money(last.total)}.")
    suggestions = ["Ventas del mes pasado", "Ventas del año", "Productos más vendidos"]
    if label == "este mes":
        first = _today().replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        rows = _sales_query(role).filter(Sale.sold_at >= utc_boundary(prev), Sale.sold_at < utc_boundary(first))
        n = rows.count()
        if n:
            lines.append(f"El mes pasado cerró con {_pl(n, 'venta')} por "
                         f"{_money(rows.with_entities(func.sum(Sale.total)).scalar())}.")
        if first == _today():
            lines.append("Hoy es el primer día del mes: las ventas de hoy aparecerán aquí en cuanto se registren.")
    return _reply(INTENT_SALES, "\n".join(lines), status="empty", suggestions=suggestions)


def _top(text: str, role: str) -> dict:
    if not (_sees_sales(role) or role_has_permission(role, INVENTORY_READ)):
        return _denied(INTENT_TOP, "ventas", "Administrador, Inventario y Asistente")
    start, end, label = _period(text if re.search(r"hoy|ayer|semana|mes|ano|dias", text) else "30 dias")
    totals: dict[int, int] = {}
    for pid, qty in (db.session.query(SaleLine.product_id, func.sum(SaleLine.quantity)).join(Sale)
                     .filter(Sale.status == "completed", Sale.sold_at >= start, Sale.sold_at < end)
                     .group_by(SaleLine.product_id)):
        totals[pid] = totals.get(pid, 0) + int(qty)
    for pid, qty in (db.session.query(DeliveryNoteItem.product_id, func.sum(DeliveryNoteItem.quantity))
                     .join(DeliveryNote, DeliveryNoteItem.delivery_note_id == DeliveryNote.id)
                     .filter(DeliveryNote.status == "issued", DeliveryNote.created_at >= start,
                             DeliveryNote.created_at < end).group_by(DeliveryNoteItem.product_id)):
        totals[pid] = totals.get(pid, 0) + int(qty)
    if not totals:
        return _reply(INTENT_TOP, f"No hubo salidas por ventas ni notas de entrega en {label}.", status="empty")
    best = sorted(totals.items(), key=lambda kv: -kv[1])[:5]
    names = {p.id: p for p in Product.query.filter(Product.id.in_([pid for pid, _ in best]))}
    lines = [f"Productos con más salida en {label} (ventas + notas de entrega):"]
    lines += [f"{i}. {names[pid].name} ({names[pid].code}): {qty} unidades"
              for i, (pid, qty) in enumerate(best, 1)]
    return _reply(INTENT_TOP, "\n".join(lines), suggestions=[f"Pronóstico de {names[best[0][0]].name}"])


def _receivables(text: str, role: str) -> dict:
    if not _sees_money(role):
        return _denied(INTENT_RECEIVABLE, "cobros", "Administrador y Vendedor")
    sales = _sales_query(role).filter(Sale.payment_method == "receivable")
    count, total = sales.count(), sales.with_entities(func.sum(Sale.total)).scalar() or 0
    orders = Order.query.filter(Order.payment_status == "pending", Order.status != "cancelled")
    if role == ROLE_VENDEDOR and current_user.is_authenticated:
        orders = orders.filter(Order.seller_id == current_user.id)
    o_count, o_total = orders.count(), orders.with_entities(func.sum(Order.total)).scalar() or 0
    lines = [f"Ventas registradas «por cobrar» (a crédito): {count}, por {_money(total)}.",
             f"Pedidos de clientes con pago pendiente: {o_count}, por {_money(o_total)}."]
    top = (sales.join(Customer).with_entities(Customer.name, func.count(), func.sum(Sale.total))
           .group_by(Customer.name).order_by(func.sum(Sale.total).desc()).limit(3).all())
    if top:
        lines.append("Clientes con más saldo a crédito:")
        lines += [f"• {name}: {n} ventas, {_money(amount)}" for name, n, amount in top]
    lines.append("Nota: el cobro posterior de esas cuentas lo lleva el sistema comercial de la empresa; "
                 "aquí queda registrada la condición de pago de cada venta.")
    return _reply(INTENT_RECEIVABLE, "\n".join(lines), suggestions=["Métodos de pago del mes", "Pedidos pendientes"])


def _payments(text: str, role: str) -> dict:
    reply = _sales(text, role)
    reply["intent"] = INTENT_PAYMENTS
    return reply


def _orders(text: str, role: str) -> dict:
    if not role_has_permission(role, SALES_READ):
        return _denied(INTENT_ORDERS, "pedidos de clientes", "Administrador y Vendedor")
    query = Order.query
    if role == ROLE_VENDEDOR and current_user.is_authenticated:
        query = query.filter(Order.seller_id == current_user.id)
    rows = query.with_entities(Order.status, func.count(), func.sum(Order.total)).group_by(Order.status).all()
    if not rows:
        return _reply(INTENT_ORDERS, "No hay pedidos de clientes registrados.", status="empty")
    from app.models.order import STATUS_LABELS
    lines = ["Pedidos de clientes por estado:"]
    lines += [f"• {STATUS_LABELS.get(s, s)}: {n} ({_money(t)})" for s, n, t in rows]
    pending = query.filter(Order.status.in_(("pending", "processing"))).order_by(Order.estimated_delivery_date).first()
    if pending:
        lines.append(f"Próxima entrega: {pending.order_number} para {pending.customer.name}, el "
                     f"{pending.estimated_delivery_date:%d/%m/%Y}.")
    return _reply(INTENT_ORDERS, "\n".join(lines), suggestions=["Cotizaciones", "Ventas por cobrar"])


def _quotes(text: str, role: str) -> dict:
    if not role_has_permission(role, SALES_READ):
        return _denied(INTENT_QUOTES, "cotizaciones a clientes", "Administrador y Vendedor")
    query = Quote.query
    if role == ROLE_VENDEDOR and current_user.is_authenticated:
        query = query.filter(Quote.seller_id == current_user.id)
    rows = query.with_entities(Quote.status, func.count(), func.sum(Quote.total)).group_by(Quote.status).all()
    if not rows:
        return _reply(INTENT_QUOTES, "No hay cotizaciones registradas.", status="empty")
    from app.models.quote import STATUS_LABELS
    expired = query.filter(Quote.status.in_(("pending", "sent")), Quote.valid_until < _today()).count()
    lines = ["Cotizaciones a clientes por estado:"]
    lines += [f"• {STATUS_LABELS.get(s, s)}: {n} ({_money(t)})" for s, n, t in rows]
    lines.append(f"Vencidas sin respuesta: {expired}. Una cotización no mueve stock; cuando el cliente la acepta, el vendedor registra la venta en Ventas › Nueva venta.")
    return _reply(INTENT_QUOTES, "\n".join(lines), suggestions=["Pedidos de clientes", "Ventas de este mes"])


# ---------------------------------------------------------------- compras
def _purchases(text: str, role: str) -> dict:
    if not role_has_permission(role, PURCHASES_READ):
        return _denied(INTENT_PURCHASES, "compras", "Administrador, Asistente de compras e Inventario")
    rows = dict(db.session.query(PurchaseOrder.status, func.count()).group_by(PurchaseOrder.status).all())
    if not rows:
        return _reply(INTENT_PURCHASES, "No hay órdenes de compra registradas.", status="empty")
    lines = [f"Órdenes de compra: {sum(rows.values())} en total."]
    lines += [f"• {PO_LABELS.get(s, s)}: {n}" for s, n in sorted(rows.items(), key=lambda kv: -kv[1])]
    waiting = (PurchaseOrder.query.filter(PurchaseOrder.status == "pending_approval")
               .order_by(PurchaseOrder.created_at).limit(3).all())
    if waiting:
        lines.append("Esperan aprobación del administrador: " + ", ".join(
            f"{o.order_number} ({_money(o.total)})" if role_has_permission(role, PRODUCTS_VIEW_COST) else o.order_number
            for o in waiting) + ".")
    receive = PurchaseOrder.query.filter(PurchaseOrder.status == "approved").order_by(PurchaseOrder.estimated_delivery_date).first()
    if receive:
        lines.append(f"Próxima recepción: {receive.order_number}"
                     + (f", prevista el {receive.estimated_delivery_date:%d/%m/%Y}." if receive.estimated_delivery_date else "."))
    return _reply(INTENT_PURCHASES, "\n".join(lines),
                  suggestions=["Solicitudes de reposición", "¿Cómo funciona el flujo de compras?", "Proveedores"])


def _replenishment(text: str, role: str) -> dict:
    if not role_has_permission(role, "replenishment:read"):
        return _denied(INTENT_REPLENISHMENT, "reposición", "Administrador, Inventario y Asistente de compras")
    rows = dict(db.session.query(ReplenishmentRequest.status, func.count()).group_by(ReplenishmentRequest.status).all())
    from app.models.replenishment_request import STATUS_LABELS as labels
    if not rows:
        return _reply(INTENT_REPLENISHMENT, "No hay solicitudes de reposición.", status="empty")
    lines = ["Solicitudes de reposición:"] + [f"• {labels.get(s, s)}: {n}" for s, n in rows.items()]
    return _reply(INTENT_REPLENISHMENT, "\n".join(lines), suggestions=["Productos bajo stock", "Órdenes de compra"])


def _suppliers(text: str, role: str) -> dict:
    if not role_has_permission(role, SUPPLIERS_READ):
        return _denied(INTENT_SUPPLIERS, "proveedores", "Administrador y Asistente de compras")
    entity = _entity(text, r"proveedor(?:es)?|quien(?:es)? (?:vende|venden|surte|surten|provee|proveen)|surte|provee")
    product = _product(entity) if entity else None
    if product is not None:
        links = (ProductSupplier.query.join(Supplier, ProductSupplier.supplier_id == Supplier.id)
                 .filter(ProductSupplier.product_id == product.id, ProductSupplier.is_active.is_(True),
                         Supplier.is_active.is_(True)).order_by(ProductSupplier.is_preferred.desc()).all())
        if not links:
            return _reply(INTENT_SUPPLIERS, f"{product.name} no tiene proveedores vinculados.", status="empty")
        lines = [f"Proveedores de {product.name}:"]
        for link in links:
            cost = f", costo {_money(link.purchase_price)}" if role_has_permission(role, PRODUCTS_VIEW_COST) else ""
            pref = " (preferido)" if link.is_preferred else ""
            plazo = f"entrega en {link.lead_time_days} días" if link.lead_time_days else "plazo de entrega sin definir"
            lines.append(f"• {link.supplier.name}{pref}: {plazo}{cost}")
        return _reply(INTENT_SUPPLIERS, "\n".join(lines))
    rows = Supplier.query.filter(Supplier.is_active.is_(True)).order_by(Supplier.name).all()
    if not rows:
        return _reply(INTENT_SUPPLIERS, "No hay proveedores activos.", status="empty")
    lines = [f"Hay {len(rows)} proveedores activos:"] + [
        f"• {s.name}" + (f" · {s.phone}" if s.phone else "") for s in rows[:10]]
    return _reply(INTENT_SUPPLIERS, "\n".join(lines), suggestions=[f"Proveedores de {p.name}"
                                                                   for p in Product.query.filter_by(is_active=True).limit(1)])


def _customers(text: str, role: str) -> dict:
    if not role_has_permission(role, CUSTOMERS_READ):
        return _denied(INTENT_CUSTOMERS, "clientes", "Administrador y Vendedor")
    total = Customer.query.filter(Customer.is_active.is_(True)).count()
    start, end, label = _period(text)
    lines = [f"Hay {total} clientes activos."]
    if _sees_money(role):
        top = (_sales_query(role).filter(Sale.sold_at >= start, Sale.sold_at < end).join(Customer)
               .with_entities(Customer.name, func.count(), func.sum(Sale.total))
               .group_by(Customer.name).order_by(func.sum(Sale.total).desc()).limit(5).all())
        if top:
            lines.append(f"Clientes que más compraron en {label}:")
            lines += [f"{i}. {name}: {n} compras, {_money(t)}" for i, (name, n, t) in enumerate(top, 1)]
    return _reply(INTENT_CUSTOMERS, "\n".join(lines), suggestions=["Ventas por cobrar", "Pedidos de clientes"])


# ---------------------------------------------------------------- inventario y pronóstico
def _inventory(text: str, role: str) -> dict:
    if not role_has_permission(role, INVENTORY_READ):
        return _denied(INTENT_INVENTORY, "existencias", "Administrador, Inventario y Asistente")
    active = Product.query.filter(Product.is_active.is_(True), Product.approval_status == "approved")
    goods = active.filter(Product.is_service.is_(False))
    count, units = goods.count(), goods.with_entities(func.sum(Product.current_stock)).scalar() or 0
    low = goods.filter(Product.current_stock <= Product.minimum_stock, Product.current_stock > 0).count()
    out = goods.filter(Product.current_stock <= 0).count()
    lines = [f"Inventario: {count} productos físicos activos con {int(units)} unidades en existencia.",
             f"• Bajo el mínimo: {low}", f"• Agotados: {out}"]
    services = active.filter(Product.is_service.is_(True)).count()
    if services:
        lines.append(f"• Servicios (no llevan stock): {services}")
    if role_has_permission(role, PRODUCTS_VIEW_COST):
        value = goods.with_entities(func.sum(Product.current_stock * Product.purchase_price)).scalar() or 0
        lines.append(f"Valor del inventario a costo: {_money(value)}.")
    return _reply(INTENT_INVENTORY, "\n".join(lines), suggestions=["Productos bajo stock", "Productos agotados",
                                                                   "Movimientos de hoy"])


def _movements(text: str, role: str) -> dict:
    if not role_has_permission(role, INVENTORY_READ):
        return _denied(INTENT_MOVEMENTS, "movimientos de inventario", "Administrador, Inventario y Asistente")
    start, end, label = _period(text if re.search(r"hoy|ayer|semana|mes|ano|dias", text) else "hoy")
    rows = (db.session.query(StockMovement.movement_type, func.count(), func.sum(StockMovement.quantity))
            .filter(StockMovement.created_at >= start, StockMovement.created_at < end)
            .group_by(StockMovement.movement_type).all())
    if not rows:
        last = StockMovement.query.filter(StockMovement.created_at < start).order_by(StockMovement.created_at.desc()).first()
        extra = f" El último fue el {_local_day(last.created_at)}." if last else ""
        return _reply(INTENT_MOVEMENTS, f"No hay movimientos de inventario en {label}.{extra}", status="empty",
                      suggestions=["Movimientos de la semana", "Movimientos del mes"])
    names = {"entrada": "Entradas", "salida": "Salidas", "ajuste": "Ajustes"}
    lines = [f"Movimientos de inventario de {label}:"] + [
        f"• {names.get(t, t.capitalize())}: {n} movimientos, {int(q or 0)} unidades" for t, n, q in rows]
    return _reply(INTENT_MOVEMENTS, "\n".join(lines))


def _forecast(text: str, role: str) -> dict:
    if not role_has_permission(role, PREDICTIONS_READ):
        return _denied(INTENT_FORECAST, "pronósticos", "Administrador, Inventario y Asistente de compras")
    entity = _entity(text, r"pronosticos?|prediccion(?:es)?|demanda(?: esperada| futura)?|cuanto (?:debo |hay que |"
                           r"se debe |necesito )?(?:pedir|comprar|reponer)|cuando (?:debo |hay que )?(?:pedir|comprar|"
                           r"reponer)|cuando se (?:agota|acaba)|se (?:agota|acaba)|cobertura|punto de reorden|rop|"
                           r"cuanto se (?:va a )?vender(?:a)?|cuanto (?:vamos|voy) a vender|recomendacion")
    from app.services import chatbot_assist_service as assist
    if entity and re.search(r"\b(?:ventas?|general|total|todo|todos|negocio|mes|ano|semana|productos)\b", entity) \
            and not assist.mentioned_products(entity):
        return assist._sales_forecast(text, role)
    product = _product(entity) if entity else None
    if product is None and entity:
        found = assist.mentioned_products(entity)
        product = found[0] if len(found) == 1 else None
    if product is None and entity:
        close = ", ".join(p.name for p in assist.mentioned_products(entity)[:3])
        return _reply(INTENT_FORECAST, f"No encontré un producto activo para «{entity}»."
                      + (f" ¿Quiso decir {close}?" if close else " Indique el nombre o el código, o pida "
                         "«pronóstico de ventas del mes» para el total."),
                      status="not_found", suggestions=["Pronóstico de ventas del mes", "¿Qué productos tenemos?"])
    if product is None:
        return _reply(INTENT_FORECAST, "Indique el producto, por ejemplo: «pronóstico de cemento» o "
                                       "«cuánto pedir de CON-001». Para ver todos: menú Reportes y análisis › Reabastecimiento.",
                      status="needs_clarification")
    from app.services import predictive_product_detail_service
    view = predictive_product_detail_service.build(product.id, can_inventory=True, defer_predictions=True)
    if view is None:
        return _reply(INTENT_FORECAST, "No encontré ese producto.", status="not_found")
    if view["computation_status"] != "ready":
        return _reply(INTENT_FORECAST, f"El pronóstico de {product.name} se está calculando. Pregunte de nuevo en "
                                       "unos segundos.", status="empty")
    unit = "unidades" if (product.unit or "unidad").lower() in ("unidad", "und", "uds.", "unid") else product.unit
    lines = [f"{product.name} ({product.code}) · stock {product.current_stock}, mínimo {product.minimum_stock}."]
    ready = [p for p in view["periods"] if p["total"] is not None]
    if not ready:
        lines.append(f"Sin pronóstico: {view['eligibility'] or 'historia insuficiente'}. Se necesitan al menos 30 días "
                     "con 8 de ellos con demanda (o 60 con 12).")
    for p in ready:
        lines.append(f"• Próximos {p['days']} días: {p['total']:.0f} {unit} esperadas "
                     f"(±{p['interval']:.0f}, modelo {p['model']})" if p.get("interval") is not None else
                     f"• Próximos {p['days']} días: {p['total']:.0f} {unit} esperadas (modelo {p['model']})")
    rec = view.get("recommendation")
    if rec:
        lines.append(f"Punto de reorden: {rec['reorder_point']:.0f} = demanda en {rec['lead_time_days']} días de entrega "
                     f"({rec['lead_time_demand']:.0f}) + mínimo ({rec['safety_stock']}).")
        lines.append(f"Posición: {rec['inventory_position']:.0f} = stock + {rec['pending_supply']} por recibir.")
        if rec["suggested_quantity"] > 0:
            prioridad = {"high": "alta", "medium": "media", "low": "baja", "critical": "crítica",
                         "urgent": "urgente"}.get(rec["priority"], rec["priority"])
            lines.append(f"Sugerido: pedir {rec['suggested_quantity']} {unit} (prioridad {prioridad}), "
                         f"a más tardar el {date.fromisoformat(rec['recommended_date']):%d/%m/%Y}.")
        else:
            lines.append("No hace falta pedir por ahora: la posición cubre el punto de reorden.")
    risk = view.get("risk") or {}
    if risk.get("cover_label"):
        lines.append(f"Cobertura: {risk['cover_label']}.")
    if view.get("wape") is not None:
        wape = view["wape"] * 100 if view["wape"] <= 1.5 else view["wape"]
        lines.append(f"Error histórico del modelo (WAPE): {wape:.1f} %.".replace(".", ",", 1)
                     + " Cuanto más bajo, más acertado.")
    return _reply(INTENT_FORECAST, "\n".join(lines), suggestions=[f"Proveedores de {product.name}", "¿Qué es el WAPE?",
                                                                  "¿Cómo se calcula el punto de reorden?"])


# ---------------------------------------------------------------- conocimiento (cómo y qué es)
_KNOWLEDGE = (
    (("punto de reorden", "rop", "reorden", "cuanto pedir", "cantidad sugerida", "sugerido", "posicion"),
     "Punto de reorden (ROP) = demanda esperada durante el plazo de entrega del proveedor + stock mínimo.\n"
     "Posición de inventario = stock actual + mercancía pendiente por recibir.\n"
     "Cantidad sugerida = máx(0, redondeo hacia arriba(ROP − posición)).\n"
     "Si la posición cae por debajo del ROP, el producto aparece en Reabastecimiento con su cantidad sugerida."),
    (("wape",),
     "WAPE (error porcentual absoluto ponderado) = Σ|pronóstico − demanda registrada| ÷ Σ demanda registrada × 100.\n"
     "La demanda registrada es lo que de verdad salió cada día (ventas, notas de entrega e histórico). "
     "Mide cuánto se equivocó el modelo respecto a esa demanda: 20 % significa que el error suma una quinta parte "
     "de la demanda. Se calcula con validación sobre el pasado (backtesting) y se ve en Reportes y análisis › Precisión del modelo."),
    (("mae", "error absoluto medio"),
     "MAE (error absoluto medio) = promedio de |pronóstico − demanda registrada|, en unidades del producto. "
     "Ejemplo: MAE 2 = en promedio el pronóstico se aleja 2 unidades por día."),
    (("rmse", "raiz del error"),
     "RMSE = raíz del promedio de (pronóstico − demanda registrada)². Igual que el MAE pero castiga más los errores grandes."),
    (("mape",),
     "El MAPE divide cada error entre la demanda del día, y con días de demanda cero no se puede dividir. Por eso el "
     "sistema no lo usa: mide el error con WAPE, MAE, RMSE y sesgo."),
    (("sesgo", "bias"),
     "Sesgo = promedio de (pronóstico − demanda registrada). Positivo: el modelo tiende a sobreestimar; negativo: a subestimar."),
    (("arima",),
     "ARIMA es un modelo estadístico de series de tiempo: pronostica la demanda a partir de sus propios valores "
     "pasados (autorregresión), sus diferencias (tendencia) y errores recientes (media móvil). Funciona bien con "
     "demanda regular."),
    (("random forest", "bosque aleatorio", "bosques aleatorios"),
     "Random Forest es un modelo de aprendizaje automático: 50 árboles de decisión (profundidad 6, semilla 42) que "
     "aprenden de la demanda de 1, 7, 14 y 28 días antes, la media reciente, el día de la semana y el mes. "
     "El pronóstico es el promedio de los árboles."),
    (("modelo", "modelos", "pronostico", "pronosticos", "como pronostica", "como predice", "como calcula el pronostico", "metodo base",
      "metodos base", "promedio movil", "naive"),
     "Para cada producto el sistema prueba ARIMA, Random Forest y métodos base (último valor, media histórica, "
     "media móvil, tendencia lineal), los evalúa sobre el pasado (backtesting) y usa el de menor WAPE; sin "
     "historia suficiente para evaluar usa la media móvil. Horizontes: 7, 30 y 90 días."),
    (("elegible", "elegibilidad", "suficiente", "insuficiente", "datos minimos", "cuantos datos", "sin pronostico"),
     "Un producto recibe pronóstico si tiene al menos 30 días de historia con 8 días con demanda, "
     "o 60 días con 12. Si no, aparece como «datos insuficientes» y el sistema no inventa un número."),
    (("cobertura", "dias de cobertura"),
     "Cobertura = stock actual ÷ demanda diaria esperada: cuántos días alcanza la existencia si se vende como se "
     "pronostica. En Productos críticos el riesgo es crítico con 3 días o menos (o sin stock), alto si no alcanza el "
     "plazo de entrega o 7 días, y medio hasta 14 días. En Reabastecimiento la cobertura suma también lo pendiente por recibir."),
    (("flujo de compra", "flujo de compras", "proceso de compras", "compras", "compra", "aprobar compras",
      "proceso de compra", "como compro", "como se compra", "como hago una compra",
      "orden de compra", "como se aprueba", "aprobar compra", "compras funciona"),
     "Flujo de compras (separación de funciones):\n"
     "1. Inventario crea la solicitud de reposición (desde Reabastecimiento o Solicitudes).\n"
     "2. El Asistente de compras pide cotización al proveedor y arma el borrador de orden.\n"
     "3. El Administrador revisa y aprueba (o rechaza con motivo).\n"
     "4. Inventario recibe la mercancía; es el único paso que sube el stock. Puede ser parcial.\n"
     "Así nadie puede pedir, aprobar y recibir a la vez."),
    (("recibir", "recibe", "recibo", "recepcion", "recepciones"),
     "Recepción: Inventario abre Compras › la orden aprobada › Recibir, anota lo que llegó por línea "
     "(puede ser parcial) y confirma. Ahí sube el stock y queda el movimiento de entrada con la orden como respaldo."),
    (("registrar una venta", "registro una venta", "hacer una venta", "como vendo", "nueva venta", "facturar",
      "como se factura", "factura"),
     "Venta (rol Vendedor): menú Ventas › Nueva venta → elegir cliente → agregar productos → forma de pago "
     "(efectivo, tarjeta, transferencia, cheque o por cobrar) → Guardar. El sistema numera la venta (VTA-000001), "
     "descuenta el stock, calcula el vuelto en efectivo y permite imprimir su comprobante, que es un documento no "
     "fiscal: la factura fiscal se emite por un medio autorizado por el SENIAT. No deja vender más de lo que hay."),
    (("cobro", "cobros", "cobrar", "cobra", "vuelto", "forma de pago", "metodo de pago", "credito"),
     "Cobro: se registra en la misma venta. En efectivo se indica lo recibido y el sistema calcula el vuelto "
     "(no acepta menos que el total). «Por cobrar» deja la venta a crédito (15 a 90 días). Los pedidos de clientes "
     "tienen estado de pago Pendiente/Pagado."),
    (("cotizacion", "cotizaciones"),
     "Cotización a cliente (Vendedor): Ventas › Cotizaciones › Nueva. Tiene vigencia en días, puede pasar a Enviada, "
     "Aceptada o Rechazada y no mueve stock."),
    (("pedido", "pedidos"),
     "Pedido de cliente (Vendedor): Ventas › Pedidos. Estados: Pendiente → En proceso → Completado (o Cancelado); "
     "tiene prioridad, fecha de entrega y estado de pago. No mueve stock por sí solo."),
    (("nota de entrega", "notas de entrega", "despacho"),
     "Nota de entrega (Vendedor): registra mercancía que sale al cliente sin factura en este sistema. Descuenta el "
     "stock y alimenta la demanda del pronóstico. Si se anula (Administrador, con motivo) el stock vuelve."),
    (("entrada", "entradas", "ingreso de mercancia", "ajuste", "ajustes", "conciliacion", "conteo"),
     "Entradas y ajustes: Inventario registra entradas en Movimientos. Un ajuste (diferencia de conteo) lo pide "
     "Inventario y lo aprueba el Administrador. La conciliación compara el conteo físico con el sistema."),
    (("importar", "importo", "importa", "historico", "csv", "carga masiva"),
     "Histórico: el Administrador sube el CSV de ventas pasadas en Reportes y análisis › Importación histórica; el sistema valida cada fila "
     "(producto existente, fecha, cantidad > 0, sin duplicados), muestra los errores y solo con la confirmación lo "
     "suma a la demanda. Se puede revertir."),
    (("producto nuevo", "crear producto", "registrar producto", "aprobar producto"),
     "Producto nuevo: el Asistente lo propone (código, nombre, categoría, costo, precio, mínimo) y el Administrador "
     "lo aprueba o rechaza. Hasta aprobarse no se puede vender ni comprar."),
    (("roles", "rol", "quien puede", "permisos", "que puede hacer", "usuarios"),
     "Roles:\n• Administrador: aprueba compras, productos, ajustes; usuarios y reportes. No vende ni recibe.\n"
     "• Inventario: movimientos, recepción de compras, solicitudes de reposición, conciliación.\n"
     "• Asistente de compras: productos y proveedores (propone), cotizaciones y borradores de orden.\n"
     "• Vendedor: ventas, cotizaciones, pedidos, notas de entrega y clientes.\n"
     "• Soporte técnico: configuración, seguridad y respaldos.\nLas cuentas las crea el Administrador."),
    (("respaldo", "respaldos", "backup", "copia de seguridad"),
     "Respaldos: Soporte técnico o el Administrador en Configuración › Respaldos: crear, verificar, descargar y "
     "programar copias de la base de datos."),
    (("contrasena", "contraseña", "clave", "password"),
     "Contraseña: se cambia en Mi perfil. Si se olvidó, el Administrador la restablece en Configuración › "
     "Usuarios y roles. Si la empresa activó el envío de correos, también puede usar «¿Olvidaste tu contraseña?» "
     "o el acceso sin contraseña (código por correo) en el inicio de sesión."),
    (("correo", "correos", "email", "smtp", "gmail", "whatsapp", "sms", "integracion", "integraciones",
      "configurar el correo", "enviar correos", "envio de correos"),
     "Correo, WhatsApp, SMS y Google: el Administrador los configura en Configuración › Integraciones. Para el "
     "correo se escriben el servidor, el puerto, la seguridad, el usuario, la contraseña y el remitente (con Gmail: "
     "smtp.gmail.com, 587, STARTTLS y una «contraseña de aplicación»); luego Guardar, Probar con un correo de destino "
     "y marcar Activar. Desde ese momento llegan los avisos, el código de acceso sin contraseña y el enlace de "
     "«¿Olvidaste tu contraseña?». Las claves se guardan cifradas y no se vuelven a mostrar."),
    (("que es el sistema", "que hace el sistema", "para que sirve", "de que trata", "que modulos", "modulos"),
     "El sistema gestiona el inventario de la ferretería y pronostica la demanda: catálogo, existencias y "
     "movimientos, compras con aprobación, reabastecimiento sugerido, ventas con su cobro, notas de entrega, "
     "reportes, pronósticos (ARIMA, Random Forest) y este asistente de consultas."),
    (("chatbot", "asistente", "como funcionas", "eres una ia", "inteligencia artificial", "que puedes"),
     "Soy un asistente propio del sistema: entiendo preguntas en español con reglas y consulto la base de datos en "
     "el momento. No uso internet ni servicios externos. Entiendo palabras mal escritas y, si no estoy seguro, le "
     "propongo las consultas más parecidas. Puedo responder sobre productos, stock, precios, ventas, cobros, pedidos, "
     "compras, proveedores, clientes y pronósticos, darle un resumen del negocio con recomendaciones y explicarle cómo "
     "se usa cada módulo."),
)

_KNOWLEDGE_TRIGGER = re.compile(r"^(?:como|que es|que son|que significa|que significan|para que|explica|explicame|"
                                r"define|cual es la formula|formula|quien puede|quien|que hace|cuales son|"
                                r"de que trata|que modulos|en que consiste|que puedes|cuantos datos|cuanta historia|que roles|cuales roles|"
                                r"eres)\b|\bformula\b|\bse calcula\b|"
                                r"\bsignifica\b")


def _knowledge(text: str) -> dict | None:
    best, score = None, 0
    for keys, answer in _KNOWLEDGE:
        hits = sum(len(k) for k in keys if re.search(r"\b" + re.escape(k) + r"\b", text))
        if hits > score:
            best, score = answer, hits
    if best is None:
        return None
    return _reply(INTENT_KNOWLEDGE, best, suggestions=["¿Qué es el WAPE?", "¿Cómo funciona el flujo de compras?",
                                                       "¿Cómo registro una venta?", "¿Qué roles hay?"])


# ---------------------------------------------------------------- utilidades
def _entity(text: str, trigger: str) -> str | None:
    from app.services.chatbot_service import _clean_entity
    match = re.search(r"(?:" + trigger + r")\b\s*(?:del|de|para|el|la|los|las|al|con)?\b\s*(.*)$", text)
    rest = match.group(1) if match else ""
    rest = re.sub(r"\b(?:producto|articulo|hoy|semana|mes|dias|proximos|siguientes)\b|(?<![-\w])\d+\b", " ", rest)
    return _clean_entity(re.sub(r"\s+", " ", rest))


def _product(entity: str | None):
    from app.services.chatbot_service import find_product, _extract_code
    if not entity:
        return None
    code = _extract_code(entity.upper())
    lookup = find_product(code, by_code=True) if code else find_product(entity)
    if lookup.product is None and code is None:
        lookup = find_product(entity)
    return lookup.product or (lookup.candidates[0] if lookup.candidates else None)


_RULES = (
    (re.compile(r"\bquien(?:es)? (?:me|nos|le) deben?\b|\bclientes? que (?:nos |me )?deben\b|\bque (?:nos |me )?deben\b|\bnos deben\b|\bpor cobrar\b|\bcuentas? por cobrar\b|\ba credito\b|\bcobros? pendientes?\b|\bnos deben\b|"
                r"\bdeudas?\b|\bsaldo pendiente\b|\bpago pendiente\b"), _receivables),
    (re.compile(r"\bmetodos? de pago\b|\bformas? de (?:pago|cobro)\b|\bcomo (?:pagan|pagaron)\b|\bcobros?\b(?!.*\bcomo\b)"),
     _payments),
    (re.compile(r"\bse vende mas\b|\bvende mas\b|\bmas vendid|\bmas se vend|\btop\b|\bmayor (?:salida|demanda|rotacion)\b|\bmas salida\b|\bmas demandad"),
     _top),
    (re.compile(r"\bpronostic|\bprediccion|\bdemanda (?:esperada|futura|de|del)\b|\bcuanto (?:debo |hay que |se debe |"
                r"necesito )?(?:pedir|comprar|reponer)\b|\bcuando (?:debo |hay que )?(?:pedir|comprar|reponer)\b|"
                r"\bse (?:agota|acaba)\b|\bpunto de reorden (?:de|del)\b|\bcuanto se (?:va a )?vender|"
                r"\bcuanto (?:vamos|voy) a vender|\brecomendacion (?:de|del|para)\b|\bcobertura (?:de|del)\b"), _forecast),
    (re.compile(r"\bsolicitud(?:es)? de reposicion\b|\bsolicitudes? (?:abiertas|pendientes)\b"), _replenishment),
    (re.compile(r"\bordenes? de compra\b|\bcompras? (?:pendientes?|por aprobar|abiertas|del mes)\b|"
                r"\bpendientes? de aprobacion\b|\bpor aprobar\b|\bpor recibir\b|^compras\b|\bestado de (?:las )?compras\b"),
     _purchases),
    (re.compile(r"\bproveedor|\bquien(?:es)? (?:vende|venden|surte|surten|provee|proveen)\b"), _suppliers),
    (re.compile(r"\bpedidos?\b(?! de compra)"), _orders),
    (re.compile(r"\bcotizacion(?:es)?\b(?! de proveedor)"), _quotes),
    (re.compile(r"\bventas?\b|\bvendi(?:mos|do|ste)?\b|\bfactura(?:cion|do|mos)\b|\bingresos\b|\bcuanto se vendio\b|"
                r"\bcuanto vendi"), _sales),
    (re.compile(r"\bclientes?\b"), _customers),
    (re.compile(r"\bvalor del inventario\b|\bresumen (?:del )?inventario\b|\bestado del inventario\b|"
                r"\bcuantos productos (?:hay|tiene|tenemos|registr)|\btotal de productos\b|\binventario general\b|"
                r"^inventario$|\bcomo (?:esta|estamos|anda|va|vamos) (?:de |con (?:el )?|el )?inventario\b"), _inventory),
    (re.compile(r"\bmovimientos?\b|\bentradas? (?:de|del) (?:hoy|ayer|semana|mes)\b|\bsalidas? (?:de|del) "
                r"(?:hoy|ayer|semana|mes)\b|\bque (?:entro|salio)\b"), _movements),
)


def answer(message: str, role: str) -> dict | None:
    text = _n(message).strip(" ¿?¡!.,;:")
    if _KNOWLEDGE_TRIGGER.search(text):
        reply = _knowledge(text)
        if reply is not None:
            return reply
    if role == "soporte_ti":
        return None
    for pattern, handler in _RULES:
        if pattern.search(text):
            return handler(text, role)
    # Sin pregunta explícita («roles», «respaldo», «flujo de compras»): se intenta la guía, salvo que sea
    # una consulta de producto (stock, precio, categoría, disponibilidad), que sigue su camino normal.
    if not re.search(r"\b(?:stock|precio|categoria|disponible|existencia|cuesta|vale|hay)\b", text):
        return _knowledge(text)
    return None
