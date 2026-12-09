"""Comprensión flexible del asistente.

Completa las reglas de chatbot_service y chatbot_topics_service para que una pregunta dicha a la ligera
también tenga respuesta:

- corrige palabras mal escritas contra el vocabulario del sistema y del catálogo («vendas» → «ventas»);
- responde preguntas abiertas: el catálogo, las categorías, un resumen del negocio con lo que conviene
  hacer, una demostración de lo que se puede preguntar y el pronóstico general de ventas;
- cuando no entiende, reconoce el producto nombrado o propone las consultas más parecidas
  («¿Quiso decir…?») en vez de un simple «no encontrado».

Todo es local: reglas, comparación de palabras y consultas de solo lectura a la base. Cada dato respeta
el permiso del rol que pregunta.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta
from difflib import SequenceMatcher, get_close_matches

from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Category, Customer, Order, Product, Quote, ReplenishmentRequest, Sale, SaleLine
from app.models.purchase import PurchaseOrder
from app.models.user import ROLE_SOPORTE_TI, ROLE_VENDEDOR
from app.utils.permissions import (CUSTOMERS_READ, INVENTORY_READ, PREDICTIONS_READ, PRODUCTS_VIEW_COST, PRODUCTS_VIEW_PRICE,
                                   PURCHASES_APPROVE, PURCHASES_READ, PURCHASES_RECEIVE, REPLENISHMENT_PROCESS,
                                   SALES_READ, SUPPLIERS_READ, role_has_permission)

log = logging.getLogger(__name__)

INTENT_CATALOG = "catalog"
INTENT_CATEGORIES = "categories"
INTENT_BRIEFING = "business_summary"
INTENT_EXAMPLES = "examples"
INTENT_SALES_FORECAST = "sales_forecast"
INTENT_SUGGESTION = "did_you_mean"
INTENT_PROFIT = "gross_margin"

# Palabras que no se corrigen ni cuentan para comparar: no dicen de qué trata la pregunta.
_STOP = set("""a al algo alguna alguno algunos ante aqui asi aun cada como con contra cual cuales cuando cuanta
cuantas cuanto cuantos de del desde donde dos el ella ellos en entre era es esa ese eso esta estan este esto
estos fue fueron ha han hasta hay la las le les lo los mas me mi mis muy no nos nuestra nuestro o os para pero
por porque puede pueden puedo que quien quienes se ser si sin sobre son su sus tambien te tengo tiene tienen
todo todos tu tus un una uno unos usted ustedes y ya yo dame da dime decir di quiero quisiera necesito saber
favor gracias hola buenas buen buenos dias tardes noches oye ok vale bueno mira ver veo dar hacer hago hace
tenemos tienes tiene tener hay haya habia estamos esta estoy va van vamos ir mostrar muestrame ensename
ensena listame lista listar listado cual cuales podrias puedes podria sera seria seran cuentame chiste
hora chistes cancion""".split())

# Vocabulario del sistema: lo que se compara al corregir. Las palabras comunes van para no «corregirlas».
_DOMAIN = set("""venta ventas vender vendido vendidos vendimos vende venden vendio factura facturas facturacion
cobro cobros cobrar cobranza credito deuda deben debe pago pagos pagar pagado pendiente pendientes efectivo
tarjeta transferencia cheque cliente clientes pedido pedidos cotizacion cotizaciones compra compras comprar
orden ordenes proveedor proveedores aprobar aprobacion aprobada aprobadas recibir recepcion solicitud
solicitudes reposicion reponer reabastecimiento producto productos articulo articulos catalogo categoria
categorias inventario existencia existencias stock minimo agotado agotados disponible disponibles precio
precios costo costos cuesta valor movimiento movimientos entrada entradas salida salidas ajuste ajustes
pronostico pronosticos prediccion predicciones demanda tendencia cobertura reorden sugerido sugerida modelo
modelos precision error arima random forest wape mape rmse sesgo formula formulas calculo calcula metrica
reporte reportes resumen negocio empresa ferreteria tienda semana mes meses ano anual hoy ayer manana
mensual semanal trimestre urgente urgentes alerta alertas recomendacion recomendaciones recomiendas sugerencia
sugerencias consejo consejos ayuda ejemplo ejemplos demostracion demo funciones respaldo respaldos usuario
usuarios rol roles permiso permisos contrasena correo integraciones configuracion nota notas entrega
despacho historico importar mejor mejores peor mas menos vende general total totales todos acabar agota
agotar quiebre riesgo critico criticos urgencia comprar""".split())
_COMMON = set("""tal estado estados como funciona funcionan explica significa quien gano mundial clima hora
fecha nombre codigo cuantos cuanta tienda mucho poco nuevo nueva nuevos registrar registro crear hacer hice
debo deberia tenga queda quedan quedo mostrar paso pasos sistema modulo modulos pantalla menu vendemos vendes
compro compramos compran pido pedimos repongo debemos deben debo cobro cobramos pagamos tengo tenemos acabando
acaba acabo falta faltan sobra queda negocio pasado pasada anterior proximo proxima ultimo ultima ultimos ultimas
siguiente actual actuales dias meses semanas enero febrero marzo abril mayo junio julio agosto septiembre octubre
noviembre diciembre lunes martes miercoles jueves viernes sabado domingo numero numeros cantidad cantidades cuantas
primero primera segundo nuevo nueva viejo grande pequeño bueno buena malo mala rapido ahora despues antes siempre
nunca solo sola nada cosa cosas gente persona personas empleado empleados trabajo dinero plata caja banco quiero
puedo saber informacion datos dato detalle detalles cual algun ningun ninguna otra otro otros otras mismo misma
porque entonces luego aqui alli todavia aunque mientras durante cerca lejos dentro fuera arriba abajo bien mal
mejorar ayudar ayudame explicame entro salio sale entra bajo sobre entiendo entender pregunta preguntas respuesta tienda local hoja""".split())

_GENERIC_PRODUCT_WORDS = {"para", "con", "rollo", "negro", "negra", "gris", "blanco", "kg", "und", "uds", "unidad"}


def _n(text: str) -> str:
    from app.services.chatbot_service import normalize_text
    return normalize_text(text)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9ñ]+(?:-[a-z0-9]+)?", text)


def _reply(intent: str, message: str, suggestions=None, status="ok", data=None) -> dict:
    return {"intent": intent, "status": status, "message": message, "data": data or {},
            "suggestions": list(dict.fromkeys(suggestions or []))[:6]}


def _active_products():
    return (Product.query.filter(Product.is_active.is_(True), Product.approval_status == "approved")
            .order_by(Product.name, Product.id).all())


def _product_words(product) -> set[str]:
    return {w for w in _words(_n(product.name)) if len(w) >= 4 and not w.isdigit() and w not in _GENERIC_PRODUCT_WORDS}


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("es") and word[-3] not in "aeiou":
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


# ---------------------------------------------------------------- corrección de palabras
def _vocabulary() -> set[str]:
    vocab = _DOMAIN | _COMMON | _STOP
    for product in _active_products():
        vocab |= _product_words(product)
    for (name,) in Category.query.with_entities(Category.name).filter(Category.is_active.is_(True)):
        vocab |= {w for w in _words(_n(name)) if len(w) >= 4}
    return vocab


def correct(message: str) -> tuple[str, list[tuple[str, str]]]:
    """Corrige palabras mal escritas. Devuelve el texto normalizado y los cambios hechos."""
    text = _n(message)
    vocab = _vocabulary()
    changes = []

    def fix(match):
        word = match.group(0)
        if len(word) < 4 or word in vocab or _singular(word) in vocab or any(c.isdigit() for c in word):
            return word
        # Primero las palabras del sistema y del catálogo; las comunes solo protegen, no son destino.
        close = get_close_matches(word, vocab - _COMMON - _STOP, n=1, cutoff=0.8)
        if not close:
            return word
        changes.append((word, close[0]))
        return close[0]

    corrected = re.sub(r"(?<![\w-])[a-zñ]+(?![\w-])", fix, text)
    return corrected, changes


def understood_note(changes) -> str:
    return "Entendí " + ", ".join(f"«{new}» (escribió «{old}»)" for old, new in changes) + "."


# ---------------------------------------------------------------- consultas abiertas
_EXAMPLES_RE = re.compile(r"\bdemostracion\b|\bdemo\b|\bejemplos?\b|\bque (?:puedo|se puede|le puedo|te puedo) "
                          r"(?:preguntar|consultar|hacer)|\bque sabes\b|\bque (?:mas )?puedes (?:hacer|responder)\b|"
                          r"\bmuestrame (?:lo que|que) (?:sabes|puedes)|\bque haces\b|\bfunciones\b|\bno se que preguntar")
_CATALOG_RE = re.compile(r"\bcatalogo\b|\b(?:lista|listado|todos)(?: de)? (?:los )?productos\b|"
                         r"\bque (?:productos|articulos|cosas) (?:tenemos|hay|tienen|venden|vendemos|manejan|manejamos|ofrecen)\b|"
                         r"\bque (?:vendemos|venden|manejamos|ofrecemos)\b|^productos$|\bmuestrame (?:los )?productos\b|"
                         r"\bque tenemos\b|\bque hay en (?:el )?inventario\b|\bproductos (?:que )?(?:tenemos|hay)\b")
_CATEGORIES_RE = re.compile(r"\bcategorias\b|\bque categoria(?:s)? (?:hay|tenemos|existen)\b|\btipos de productos?\b")
_BRIEFING_RE = re.compile(r"\bcomo (?:va|vamos|estamos|anda|andamos|esta)\b(?! (?:el|la) (?:pronostico|modelo))|"
                          r"\bresumen(?: general| del (?:negocio|dia|mes))?$|\bresumen (?:del negocio|general|de hoy|del dia)\b|"
                          r"\bque (?:hago|hacemos|debo hacer|deberia hacer|tengo que hacer|hay que hacer)\b|"
                          r"\b(?:algo|hay algo|que hay de) (?:urgente|importante|pendiente)|\burgente\b|\bnovedades\b|"
                          r"\bque me (?:recomiendas|sugieres|aconsejas)\b|\brecomendaciones\b|\bconsejos?\b|"
                          r"\balertas\b|"
                          r"\bpendientes(?: de hoy)?$|\bestado del negocio\b|\bpanorama\b|\bcomo mejorar\b")
_AT_RISK_RE = re.compile(r"\bse (?:esta|estan) (?:acabando|agotando)\b|\b(?:se|que se|cuales se) (?:van?|pueden) a (?:acabar|agotar)|\bpor (?:agotarse|acabarse)\b|"
                         r"\ben riesgo\b|\bproductos criticos\b|\bquiebre de stock\b|\bse estan acabando\b|"
                         r"\bque (?:productos )?(?:se )?(?:va|van) a (?:acabar|agotar)")
_TO_BUY_RE = re.compile(r"\bque (?:deberia|debo|tengo que|hay que|necesito|conviene) (?:comprar|reponer|pedir)\b|"
                        r"\bque (?:compro|pido|repongo)\b|\bque (?:me )?(?:recomiendas|sugieres) comprar\b|"
                        r"\bsugerencias? de compra\b|\bque falta (?:comprar|pedir)\b|\blista de compras?\b")
_PROFIT_RE = re.compile(r"\bganancias?\b|\butilidad(?:es)?\b|\bmargen(?:es)?\b|\brentabilidad\b|\brentables?\b|"
                        r"\bcuanto (?:gane|ganamos|ganan|hemos ganado|se gano)\b|\bbeneficios?\b")
_MODULE_RE = re.compile(r"\b(?:inventario|ventas?|compras?|cobros?|pedidos?|clientes?|proveedores?|stock|cotizaciones?)\b")
_SALES_FORECAST_RE = re.compile(r"\b(?:pronostico|prediccion|proyeccion)(?:es)? (?:de|del|de las|para las?|para el) (?:ventas?|demanda "
                                r"(?:total|general)|negocio|mes|ano|año|semana|todo)|\bcuanto (?:vamos|voy|se va|vas) a vender\b(?! (?:de|del) )|"
                                r"\bdemanda (?:total|general)\b|\bpronostico general\b|\bventas (?:esperadas|futuras|proyectadas)\b")


def special(text: str, role: str) -> dict | None:
    """Preguntas abiertas que no nombran un dato concreto."""
    if _EXAMPLES_RE.search(text):
        return _examples(role)
    if role == ROLE_SOPORTE_TI:
        return None
    if _SALES_FORECAST_RE.search(text):
        return _sales_forecast(text, role)
    if _PROFIT_RE.search(text):
        return _profit(text, role)
    if _AT_RISK_RE.search(text):
        return _to_buy(role, at_risk=True)
    if _TO_BUY_RE.search(text):
        return _to_buy(role, at_risk=False)
    if _BRIEFING_RE.search(text) and not _MODULE_RE.search(text):
        return _briefing(role)
    category = _category_mention(text)
    if category is not None:
        from app.services import chatbot_service as bot
        return bot._category_products_response(category, role)
    if _CATEGORIES_RE.search(text) and not re.search(r"\bproductos de la categoria\b|\bde la categoria\b", text):
        return _categories(role)
    if _CATALOG_RE.search(text):
        return _catalog(role)
    return None


def _category_mention(text: str) -> str | None:
    """«productos de construcción», «qué hay en plomería»: nombre de la categoría, aunque esté mal escrito."""
    match = re.search(r"^(?:los )?(?:productos|articulos|cosas|que hay|que tenemos|que tienen) (?:de|en|del area de) (?:la )?(.+)$",
                      text)
    if not match:
        return None
    wanted = match.group(1).strip()
    for (name,) in Category.query.with_entities(Category.name).filter(Category.is_active.is_(True)):
        normal = _n(name)
        if wanted == normal or _similar(wanted, normal):
            return name
    return None


def _first_product():
    products = [p for p in _active_products() if not p.is_service]
    return products[0] if products else None


def _examples(role: str) -> dict:
    product = _first_product()
    name = product.name if product else "cemento"
    groups = []
    if role == ROLE_SOPORTE_TI:
        groups.append(("Configuración", ["¿Cómo hago un respaldo?", "¿Cómo configuro el correo?", "¿Qué roles hay?",
                                          "¿Cómo cambio mi contraseña?"]))
    else:
        groups.append(("El negocio", ["¿Cómo va el negocio?", "¿Qué me recomiendas hacer hoy?",
                                      *(["¿Cuánto ganamos este mes?"] if role_has_permission(role, PRODUCTS_VIEW_COST)
                                        and role_has_permission(role, SALES_READ) else [])]))
        catalog = ["¿Qué productos tenemos?", f"¿Hay {name.split()[0].lower()}?"]
        if role_has_permission(role, PRODUCTS_VIEW_PRICE):
            catalog.append(f"¿Cuánto cuesta {name}?")
        groups.append(("Catálogo", catalog))
        if role_has_permission(role, INVENTORY_READ):
            groups.append(("Inventario", ["¿Qué productos están bajo el mínimo?", "Productos agotados",
                                          "Valor del inventario", "Movimientos de la semana"]))
        if role_has_permission(role, SALES_READ):
            groups.append(("Ventas y cobros", ["Ventas de este mes", "Ventas del mes pasado", "Productos más vendidos",
                                               "¿Quién nos debe?", "Pedidos pendientes", "Cotizaciones"]))
        if role_has_permission(role, PURCHASES_READ):
            groups.append(("Compras", ["Órdenes de compra pendientes", "¿Qué hay por recibir?",
                                       *(["Proveedores de " + name] if role_has_permission(role, SUPPLIERS_READ) else [])]))
        if role_has_permission(role, PREDICTIONS_READ):
            groups.append(("Pronósticos", [f"Pronóstico de {name}", "Pronóstico de ventas del mes",
                                           f"¿Cuándo se agota {name}?"]))
        groups.append(("Cómo se usa", ["¿Cómo registro una venta?", "¿Cómo funciona el flujo de compras?",
                                       "¿Qué es el WAPE?", "¿Cómo se calcula el punto de reorden?"]))
    lines = ["Puede preguntarme con sus palabras, aunque esté mal escrito. Algunas ideas:"]
    for title, items in groups:
        lines.append(f"• {title}: " + " · ".join(items))
    suggestions = [items[0] for _, items in groups]
    return _reply(INTENT_EXAMPLES, "\n".join(lines), suggestions=suggestions)


def _product_line(product, role: str) -> str:
    from app.services.chatbot_service import _format_price_message
    parts = [f"{product.name} ({product.code})"]
    if product.is_service:
        parts.append("servicio")
    elif role_has_permission(role, INVENTORY_READ):
        parts.append("agotado" if product.current_stock <= 0 else
                     f"{product.current_stock} en stock" + (" · bajo el mínimo" if product.is_low_stock else ""))
    else:
        parts.append("agotado" if product.current_stock <= 0 else "disponible")
    if role_has_permission(role, PRODUCTS_VIEW_PRICE):
        parts.append(_format_price_message(product.sale_price, product.sale_price_currency))
    return " · ".join(parts)


def _catalog(role: str) -> dict:
    products = _active_products()
    if not products:
        return _reply(INTENT_CATALOG, "Todavía no hay productos activos en el catálogo.", status="empty")
    by_category: dict[str, list] = {}
    for product in products:
        by_category.setdefault(product.category.name if product.category else "Sin categoría", []).append(product)
    lines = [f"El catálogo tiene {len(products)} productos activos en {len(by_category)} categorías:"]
    if len(products) <= 40:
        for category, items in sorted(by_category.items()):
            lines.append(f"{category}:")
            lines += [f"• {_product_line(p, role)}" for p in items]
    else:
        lines += [f"• {category}: {len(items)} productos" for category, items in sorted(by_category.items())]
        lines.append("Pida «productos de la categoría …» para ver el detalle.")
    out = sum(1 for p in products if not p.is_service and p.current_stock <= 0)
    if out:
        lines.append(f"Agotados: {out}.")
    first = products[0]
    suggestions = [f"Productos de la categoría {sorted(by_category)[0]}", f"Stock de {first.name}"
                   if role_has_permission(role, INVENTORY_READ) else f"¿Está disponible {first.name}?",
                   "Productos agotados"]
    if role_has_permission(role, PREDICTIONS_READ):
        suggestions.append(f"Pronóstico de {first.name}")
    return _reply(INTENT_CATALOG, "\n".join(lines), suggestions=suggestions)


def _categories(role: str) -> dict:
    rows = (db.session.query(Category.name, func.count(Product.id))
            .outerjoin(Product, (Product.category_id == Category.id) & Product.is_active.is_(True)
                       & (Product.approval_status == "approved"))
            .filter(Category.is_active.is_(True)).group_by(Category.name).order_by(Category.name).all())
    if not rows:
        return _reply(INTENT_CATEGORIES, "No hay categorías activas.", status="empty")
    lines = [f"Hay {len(rows)} categorías:"] + [f"• {name}: {count} productos" for name, count in rows]
    return _reply(INTENT_CATEGORIES, "\n".join(lines),
                  suggestions=[f"Productos de la categoría {name}" for name, _ in rows[:4]])


# ---------------------------------------------------------------- resumen del negocio
def _analysis(horizon: int):
    """Pronósticos de todos los productos; None si todavía se están calculando o fallan."""
    from app.services import forecast_service, predictive_analysis_service
    try:
        analysis = predictive_analysis_service.analyze(horizon, forecast_service.AUTO_MODEL, cache_predictions=True,
                                                       defer_predictions=True)
    except Exception:  # el chat no se cae por un cálculo; lo dice y sigue con lo demás
        log.exception("Resumen del asistente: no se pudo leer el pronóstico")
        return None
    if analysis.computation_status != "ready":
        return None
    active = {p.id for p in _active_products()}
    analysis.items = [i for i in analysis.items if i.product.id in active]
    return analysis


def _briefing(role: str) -> dict:
    from app.services import chatbot_topics_service as topics
    lines, actions, suggestions = [], [], []
    today = topics._today()

    if role_has_permission(role, SALES_READ):
        month_start = topics.utc_boundary(today.replace(day=1))
        end = topics.utc_boundary(today + timedelta(days=1))
        sales = topics._sales_query(role)
        month = sales.filter(Sale.sold_at >= month_start, Sale.sold_at < end)
        count, total = month.count(), month.with_entities(func.sum(Sale.total)).scalar() or 0
        prev_first = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        same_day = min(today.day, 28)
        prev = sales.filter(Sale.sold_at >= topics.utc_boundary(prev_first),
                            Sale.sold_at < topics.utc_boundary(prev_first.replace(day=same_day) + timedelta(days=1)))
        p_total = prev.with_entities(func.sum(Sale.total)).scalar() or 0
        who = "Sus ventas" if role == ROLE_VENDEDOR else "Ventas"
        if count:
            trend = ""
            if p_total:
                change = (float(total) - float(p_total)) / float(p_total) * 100
                trend = f" ({'+' if change >= 0 else ''}{change:.0f} % frente al mismo tramo del mes pasado)".replace(".", ",")
            lines.append(f"{who} del mes: {topics._pl(count, 'venta')} por {topics._money(total)}{trend}.")
        else:
            last = sales.order_by(Sale.sold_at.desc()).first()
            lines.append(f"{who} del mes: todavía ninguna" + (f"; la última fue el {topics._local_day(last.sold_at)}."
                                                               if last else "."))
        receivable = sales.filter(Sale.payment_method == "receivable")
        r_count = receivable.count()
        if r_count:
            r_total = receivable.with_entities(func.sum(Sale.total)).scalar() or 0
            lines.append(f"Por cobrar: {topics._pl(r_count, 'venta')} a crédito por {topics._money(r_total)}.")
            actions.append("Dar seguimiento a las ventas por cobrar")
            suggestions.append("Ventas por cobrar")
        orders = Order.query.filter(Order.status.in_(("pending", "processing")))
        quotes = Quote.query.filter(Quote.status.in_(("pending", "sent")), Quote.valid_until < today)
        if role == ROLE_VENDEDOR and current_user.is_authenticated:
            orders = orders.filter(Order.seller_id == current_user.id)
            quotes = quotes.filter(Quote.seller_id == current_user.id)
        if orders.count():
            lines.append(f"Pedidos de clientes abiertos: {orders.count()}.")
            suggestions.append("Pedidos pendientes")
        if quotes.count():
            actions.append(f"Contactar a los clientes de {topics._pl(quotes.count(), 'cotización vencida')} sin respuesta"
                           .replace("cotización vencidas", "cotizaciones vencidas"))

    if role_has_permission(role, INVENTORY_READ):
        goods = [p for p in _active_products() if not p.is_service]
        out = [p for p in goods if p.current_stock <= 0]
        low = [p for p in goods if p.current_stock > 0 and p.is_low_stock]
        lines.append(f"Inventario: {len(goods)} productos; agotados {len(out)}, bajo el mínimo {len(low)}.")
        if out:
            if not role_has_permission(role, PREDICTIONS_READ):
                actions.append("Reponer lo agotado: " + ", ".join(p.name for p in out[:4]))
            suggestions.append("Productos agotados")
        if low:
            suggestions.append("Productos bajo stock")

    if role_has_permission(role, PREDICTIONS_READ):
        analysis = _analysis(30)
        if analysis is None:
            lines.append("Pronósticos: se están calculando; vuelva a preguntar en unos minutos.")
        else:
            needed = sorted((i for i in analysis.items if i.recommendation and i.recommendation.needed),
                            key=lambda i: (i.risk.rank, i.recommendation.recommended_date))
            lines.append(f"Reabastecimiento: {topics._pl(len(needed), 'producto')} conviene pedir según el pronóstico.")
            for item in needed[:3]:
                rec = item.recommendation
                actions.append(f"Pedir {rec.suggested_quantity} de {item.product.name} {_by(rec.recommended_date, today)}")
            if needed:
                suggestions.append(f"Pronóstico de {needed[0].product.name}")

    if role_has_permission(role, PURCHASES_READ):
        waiting = PurchaseOrder.query.filter(PurchaseOrder.status == "pending_approval").count()
        to_receive = PurchaseOrder.query.filter(PurchaseOrder.status == "approved").count()
        requests = ReplenishmentRequest.query.filter(ReplenishmentRequest.status.in_(("open", "processing"))).count()
        lines.append(f"Compras: {waiting} por aprobar, {to_receive} por recibir.")
        if waiting and role_has_permission(role, PURCHASES_APPROVE):
            actions.append(f"Revisar y aprobar {topics._pl(waiting, 'orden')} de compra")
        if to_receive and role_has_permission(role, PURCHASES_RECEIVE):
            actions.append(f"Recibir {topics._pl(to_receive, 'orden')} de compra aprobada" + ("s" if to_receive > 1 else ""))
        if requests and role_has_permission(role, REPLENISHMENT_PROCESS):
            actions.append(f"Cotizar {topics._pl(requests, 'solicitud')} de reposición abierta"
                           .replace("solicituds", "solicitudes") + ("s" if requests > 1 else ""))
        suggestions.append("Órdenes de compra pendientes")

    if role_has_permission(role, CUSTOMERS_READ) and not role_has_permission(role, SALES_READ):
        lines.append(f"Clientes activos: {Customer.query.filter(Customer.is_active.is_(True)).count()}.")

    if not lines:
        return _examples(role)
    message = ["Resumen de hoy, " + f"{today:%d/%m/%Y}:"] + [f"• {line}" for line in lines]
    if actions:
        message.append("Lo que conviene hacer:")
        message += [f"{i}. {action}." for i, action in enumerate(actions, 1)]
    else:
        message.append("No hay nada urgente pendiente.")
    return _reply(INTENT_BRIEFING, "\n".join(message), suggestions=suggestions + ["¿Qué puedo preguntarte?"])


# ---------------------------------------------------------------- ganancia estimada
def _profit(text: str, role: str) -> dict:
    """Ganancia bruta estimada: lo vendido menos lo que costaron esos productos (costo actual de cada uno)."""
    from app.services import chatbot_topics_service as topics
    if not (role_has_permission(role, SALES_READ) and role_has_permission(role, PRODUCTS_VIEW_COST)):
        return topics._denied(INTENT_PROFIT, "ganancias (requiere ventas y costos)", "Administrador")
    start, end, label = topics._period(text)
    def rows(a, b):
        return (db.session.query(SaleLine.product_id, Product.name, func.sum(SaleLine.quantity),
                                 func.sum(SaleLine.line_total), Product.purchase_price)
                .join(Sale, SaleLine.sale_id == Sale.id).join(Product, SaleLine.product_id == Product.id)
                .filter(Sale.status == "completed", Sale.sold_at >= a, Sale.sold_at < b)
                .group_by(SaleLine.product_id, Product.name, Product.purchase_price).all())
    data = rows(start, end)
    note = ""
    if not data:
        today = topics._today()
        start, end = topics.utc_boundary(today - timedelta(days=29)), topics.utc_boundary(today + timedelta(days=1))
        note, label = f"En {label} todavía no hay ventas; le muestro los últimos 30 días.\n", "los últimos 30 días"
        data = rows(start, end)
    if not data:
        return _reply(INTENT_PROFIT, "No hay ventas en los últimos 30 días para calcular la ganancia.", status="empty")
    sold = sum(float(r[3] or 0) for r in data)
    cost = sum(float(r[2] or 0) * float(r[4] or 0) for r in data)
    margin = (sold - cost) / sold * 100 if sold else 0
    lines = [note + f"Ganancia bruta estimada en {label}: {topics._money(sold - cost)}",
             f"• Vendido: {topics._money(sold)}", f"• Costo de lo vendido: {topics._money(cost)}",
             f"• Margen: {margin:.1f} %".replace(".", ",")]
    best = sorted(data, key=lambda r: -(float(r[3] or 0) - float(r[2] or 0) * float(r[4] or 0)))[:3]
    lines.append("Los que más dejan:")
    lines += [f"• {r[1]}: {topics._money(float(r[3] or 0) - float(r[2] or 0) * float(r[4] or 0))}" for r in best]
    lines.append("Es una estimación con el costo actual de cada producto; no descuenta gastos del negocio "
                 "(alquiler, sueldos, servicios).")
    return _reply(INTENT_PROFIT, "\n".join(lines), suggestions=["Ventas de este mes", "Productos más vendidos",
                                                                "Valor del inventario"])


# ---------------------------------------------------------------- pronóstico general y qué comprar
def _product_forecasts():
    """Pronóstico de cada producto a 7, 30 y 90 días (el mismo de su ficha). None si aún se calcula."""
    from app.services import predictive_product_detail_service as detail
    rows = []
    for product in _active_products():
        try:
            view = detail.build(product.id, can_inventory=True, defer_predictions=True)
        except Exception:
            log.exception("Pronóstico general del asistente: falló %s", product.code)
            continue
        if view is None:
            continue
        if view["computation_status"] != "ready":
            return None
        periods = {p["days"]: p for p in view["periods"] if p.get("total") is not None}
        if periods:
            rows.append((product, periods))
    return rows


def _sales_forecast(text: str, role: str) -> dict:
    from app.services import chatbot_topics_service as topics
    if not role_has_permission(role, PREDICTIONS_READ):
        return topics._denied(INTENT_SALES_FORECAST, "pronósticos", "Administrador, Inventario y Asistente de compras")
    rows = _product_forecasts()
    if rows is None:
        return _reply(INTENT_SALES_FORECAST, "Los pronósticos se están calculando. Vuelva a preguntar en unos minutos.",
                      status="empty")
    if not rows:
        return _reply(INTENT_SALES_FORECAST, "Todavía no hay historia suficiente para pronosticar.", status="empty")
    focus = 7 if re.search(r"\bsemana|7 dias\b", text) else 90 if re.search(
        r"\b(?:ano|año|anual|trimestre|90 dias|tres meses|semestre)\b", text) else 30
    lines = []
    if re.search(r"\b(?:ano|año|anual|semestre)\b", text):
        lines.append("El sistema pronostica hasta 90 días: más lejos el error crece demasiado para decidir compras.")
    money = role_has_permission(role, PRODUCTS_VIEW_PRICE)
    lines.append(f"Demanda esperada de los {len(rows)} productos con pronóstico (ventas y notas de entrega):")
    for days in (7, 30, 90):
        units = sum(periods[days]["total"] for _, periods in rows if days in periods)
        value = sum(periods[days]["total"] * float(product.sale_price or 0) for product, periods in rows if days in periods)
        mark = " ◀" if days == focus else ""
        lines.append(f"• Próximos {days} días: {units:,.0f} unidades".replace(",", ".")
                     + (f", unos {topics._money(value)} a precio de venta actual" if money else "") + mark)
    top = sorted(rows, key=lambda r: -r[1].get(focus, {"total": 0})["total"])[:5]
    lines.append(f"Los de más demanda en {focus} días:")
    lines += [f"• {product.name}: {periods[focus]['total']:.0f} (modelo {periods[focus]['model']})"
              for product, periods in top if focus in periods]
    if money:
        lines.append("El monto es una estimación: no incluye descuentos ni productos nuevos.")
    lines.append("Cada producto usa el modelo que mejor acertó con su propia historia.")
    return _reply(INTENT_SALES_FORECAST, "\n".join(lines),
                  suggestions=[f"Pronóstico de {top[0][0].name}", "¿Qué debería comprar?", "¿Qué es el WAPE?"])


def _to_buy(role: str, at_risk: bool) -> dict:
    """Qué conviene comprar (recomendación) o qué se va a acabar (riesgo), según el pronóstico."""
    from app.services import critical_product_service as risk
    intent = "products_at_risk" if at_risk else "purchase_suggestions"
    if not role_has_permission(role, PREDICTIONS_READ):
        if role_has_permission(role, INVENTORY_READ):
            from app.services import chatbot_service as bot
            return bot._list_low_stock(role)
        from app.services import chatbot_topics_service as topics
        return topics._denied(intent, "pronósticos y reabastecimiento", "Administrador, Inventario y Asistente de compras")
    analysis = _analysis(30)
    if analysis is None:
        return _reply(intent, "Los pronósticos se están calculando. Vuelva a preguntar en unos minutos. Mientras tanto, "
                      "«productos bajo stock» muestra lo que ya está por debajo del mínimo.", status="empty",
                      suggestions=["Productos bajo stock", "Productos agotados"])
    if at_risk:
        items = sorted((i for i in analysis.items if i.risk.level in (risk.RISK_CRITICAL, risk.RISK_HIGH)),
                       key=lambda i: (i.risk.rank, i.risk.days_of_cover if i.risk.days_of_cover is not None else -1))
        if not items:
            return _reply(intent, "Ningún producto está en riesgo alto de agotarse según el pronóstico.",
                          suggestions=["Productos bajo stock", "Pronóstico de ventas del mes"])
        levels = {risk.RISK_CRITICAL: "crítico", risk.RISK_HIGH: "alto"}
        lines = ["Productos que se pueden agotar pronto (riesgo según el pronóstico y el plazo del proveedor):"]
        for item in items[:8]:
            cover = risk.cover_label(item.risk.days_of_cover, item.forecast is not None).lower()
            lines.append(f"• {item.product.name}: riesgo {levels[item.risk.level]}, stock {item.product.current_stock}, "
                         f"cobertura {cover}")
        lines.append("Detalle completo: Reportes y análisis › Productos críticos.")
        return _reply(intent, "\n".join(lines), suggestions=[f"Pronóstico de {items[0].product.name}",
                                                              "¿Qué debería comprar?"])
    items = sorted((i for i in analysis.items if i.recommendation and i.recommendation.needed),
                   key=lambda i: (i.risk.rank, i.recommendation.recommended_date))
    if not items:
        return _reply(intent, "Por ahora no hace falta comprar: lo que hay más lo pendiente por recibir cubre el punto "
                      "de reorden de cada producto.", suggestions=["Productos bajo stock", "Pronóstico de ventas del mes"])
    from app.services import chatbot_topics_service as topics
    today = topics._today()
    priority = {"high": "alta", "medium": "media", "low": "baja", "critical": "crítica", "urgent": "urgente"}
    lines = [f"Según el pronóstico conviene pedir {_pl_items(len(items))}:"]
    for item in items[:8]:
        rec = item.recommendation
        lines.append(f"• {item.product.name}: {rec.suggested_quantity} unidades, prioridad "
                     f"{priority.get(rec.priority, rec.priority)}, {_by(rec.recommended_date, today)}")
    lines.append("La cantidad cubre la demanda del plazo de entrega más el mínimo, descontando lo que hay y lo que "
                 "viene en camino. Se pide desde Reportes y análisis › Reabastecimiento.")
    return _reply(intent, "\n".join(lines), suggestions=[f"Pronóstico de {items[0].product.name}",
                                                          "¿Cómo se calcula el punto de reorden?",
                                                          "Órdenes de compra pendientes"])


def _by(day, today) -> str:
    return "hoy mismo" if day <= today else ("mañana" if day == today + timedelta(days=1) else f"antes del {day:%d/%m/%Y}")


def _pl_items(n: int) -> str:
    return "1 producto" if n == 1 else f"{n} productos"


# ---------------------------------------------------------------- cuando no se entiende
# Consultas que el asistente sabe responder, con formas de decirlas. El permiso decide a quién se proponen.
_CATALOG_OF_QUERIES = (
    ("Ventas de este mes", SALES_READ, "ventas del mes cuanto vendimos facturacion ingresos como van las ventas"),
    ("Ganancia del mes", PRODUCTS_VIEW_COST, "ganancia utilidad margen rentabilidad cuanto ganamos beneficio"),
    ("¿Cómo está el inventario?", INVENTORY_READ, "stock inventario existencias estado del inventario mercancia"),
    ("Ventas del mes pasado", SALES_READ, "ventas mes pasado anterior cuanto vendimos el mes pasado"),
    ("Productos más vendidos", INVENTORY_READ, "mas vendidos top productos estrella que se vende mas mayor salida rotacion"),
    ("Ventas por cobrar", SALES_READ, "por cobrar quien debe deudas credito cuentas pendientes de pago morosos"),
    ("Métodos de pago del mes", SALES_READ, "metodos formas de pago efectivo tarjeta transferencia como pagan"),
    ("Pedidos pendientes", SALES_READ, "pedidos de clientes encargos entregas pendientes"),
    ("Cotizaciones", SALES_READ, "cotizaciones presupuestos ofertas a clientes"),
    ("Clientes", CUSTOMERS_READ, "clientes mejores clientes quien compra mas compradores"),
    ("¿Qué productos tenemos?", None, "productos catalogo articulos mercancia que vendemos lista inventario"),
    ("Productos agotados", None, "agotados sin stock sin existencia se acabaron faltan"),
    ("Productos bajo stock", INVENTORY_READ, "bajo stock bajo minimo poco stock por acabarse reponer"),
    ("Valor del inventario", INVENTORY_READ, "valor inventario cuanto vale el inventario existencias totales"),
    ("Movimientos de la semana", INVENTORY_READ, "movimientos entradas salidas ajustes kardex que entro que salio"),
    ("Órdenes de compra pendientes", PURCHASES_READ, "ordenes de compra compras pendientes por aprobar pedidos a proveedores"),
    ("¿Qué hay por recibir?", PURCHASES_READ, "por recibir mercancia por llegar recepcion compras aprobadas"),
    ("Proveedores", SUPPLIERS_READ, "proveedores quien nos vende surtidores distribuidores"),
    ("Solicitudes de reposición", PURCHASES_READ, "solicitudes reposicion requisiciones pedir mercancia"),
    ("Pronóstico de ventas del mes", PREDICTIONS_READ, "pronostico prediccion demanda futura cuanto vamos a vender proyeccion"),
    ("¿Cómo va el negocio?", None, "resumen negocio como vamos estado general alertas urgente recomendaciones que hago"),
    ("¿Qué es el WAPE?", None, "wape error precision exactitud del modelo que tan bueno es el pronostico"),
    ("¿Cómo se calcula el punto de reorden?", None, "punto de reorden cuanto pedir cantidad sugerida formula reposicion"),
    ("¿Cómo funciona el flujo de compras?", None, "flujo de compras proceso de compra aprobar comprar como se compra"),
    ("¿Cómo registro una venta?", None, "registrar venta facturar vender hacer una venta nueva venta"),
    ("¿Qué roles hay?", None, "roles usuarios permisos quien puede hacer que"),
    ("¿Cómo hago un respaldo?", None, "respaldo backup copia de seguridad"),
    ("¿Cómo configuro el correo?", None, "correo email enviar correos smtp gmail whatsapp sms integraciones"),
    ("¿Qué puedo preguntarte?", None, "ayuda que sabes hacer ejemplos demostracion funciones"),
)


def _significant(text: str) -> list[str]:
    return [w for w in _words(text) if len(w) >= 3 and w not in _STOP]


def _similar(a: str, b: str) -> bool:
    a, b = _singular(a), _singular(b)
    return a == b or (min(len(a), len(b)) >= 5 and SequenceMatcher(None, a, b).ratio() >= 0.84)


def _closest_queries(text: str, role: str) -> list[tuple[float, str]]:
    words = _significant(text)
    if not words:
        return []
    scored = []
    for question, permission, phrases in _CATALOG_OF_QUERIES:
        if permission and not role_has_permission(role, permission):
            continue
        if role == ROLE_SOPORTE_TI and permission is None and question in ("¿Qué productos tenemos?", "Productos agotados",
                                                                             "¿Cómo va el negocio?"):
            continue
        known = set(_significant(_n(question) + " " + phrases))
        hits = sum(1 for w in words if any(_similar(w, k) for k in known))
        if hits:
            scored.append((hits / len(words), question))
    return sorted(scored, key=lambda s: -s[0])


def mentioned_products(text: str) -> list:
    """Productos cuyo nombre aparece en el texto, aunque sea en plural o mal escrito."""
    words = [w for w in _significant(text) if w not in _DOMAIN]
    if not words:
        return []
    best, score = [], 0
    for product in _active_products():
        names = _product_words(product)
        hits = sum(1 for w in words if any(_similar(w, n) for n in names))
        if hits > score:
            best, score = [product], hits
        elif hits and hits == score:
            best.append(product)
    return best


def _answer_canonical(question: str, role: str) -> dict:
    """Responde la consulta conocida más parecida, sin volver a caer aquí (una sola vuelta por pedido)."""
    from flask import g
    from app.services import chatbot_service as bot
    if g.get("_assist_canonical"):
        return {"status": bot.STATUS_UNKNOWN, "intent": bot.INTENT_UNKNOWN}
    g._assist_canonical = True
    try:
        return bot._answer(_n(question), role)
    finally:
        g._assist_canonical = False


def fallback(text: str, role: str) -> dict:
    """Respuesta cuando las reglas no encontraron qué contestar."""
    from app.services import chatbot_service as bot
    products = mentioned_products(text)
    if len(products) == 1:
        product = products[0]
        reply = bot.build_product_response(product, bot.INTENT_PRODUCT_BY_NAME, role)
        options = [f"Stock de {product.name}" if role_has_permission(role, INVENTORY_READ) else None,
                   f"Precio de {product.name}" if role_has_permission(role, PRODUCTS_VIEW_PRICE) else None,
                   f"Pronóstico de {product.name}" if role_has_permission(role, PREDICTIONS_READ) else None,
                   f"Proveedores de {product.name}" if role_has_permission(role, SUPPLIERS_READ) else None]
        reply["suggestions"] = [o for o in options if o]
        return reply
    if len(products) > 1:
        return bot._ambiguous_response(bot.INTENT_PRODUCT_BY_NAME, tuple(products[:5]))
    ranked = _closest_queries(text, role)
    if ranked and ranked[0][0] >= 0.6 and (len(ranked) == 1 or ranked[1][0] < ranked[0][0]):
        reply = _answer_canonical(ranked[0][1], role)
        if reply["status"] not in (bot.STATUS_UNKNOWN,) and reply["intent"] != INTENT_SUGGESTION:
            return {**reply, "message": f"Entendí que pregunta por «{ranked[0][1]}».\n" + reply["message"]}
    close = [q for score, q in ranked if score >= 0.34][:4]
    if close:
        return _reply(INTENT_SUGGESTION, "No estoy seguro de haber entendido. ¿Quiso decir alguna de estas consultas?\n"
                      + "\n".join(f"• {q}" for q in close), suggestions=close, status="needs_clarification")
    examples = _examples(role)
    return {**examples, "intent": bot.INTENT_UNKNOWN, "status": bot.STATUS_UNKNOWN,
            "message": "No tengo información sobre eso: respondo con los datos de la ferretería y sobre cómo se usa "
                       "el sistema.\n" + examples["message"]}
