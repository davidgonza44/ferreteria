"""Datos de demostración para la defensa: 100 % ficticios, en una SQLite temporal.

Todo pasa por los servicios del sistema y con el rol que corresponde, igual que en uso real:
el asistente propone y el administrador aprueba el catálogo; el administrador importa el
histórico 2025; el vendedor emite notas de entrega; inventario registra entradas y pide
reposición; el asistente cotiza y prepara la orden; el administrador la aprueba; inventario
recibe. Las notas y entradas de 2026 se fechan día por día para que el análisis de demanda
tenga historia; la mitad de esa demanda se registra como ventas facturadas con su forma de cobro.
"""
import csv
import io
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask_login import login_user
from werkzeug.datastructures import FileStorage

from app.extensions import db
from app.models import (Customer, DeliveryNote, Product, ProductChange, ProductSupplier, PurchaseOrder, StockMovement,
                        Supplier)
from PIL import Image, ImageDraw, ImageFont

from app.services import (delivery_note_service, historical_import_service, inventory_service,
                          product_image_service, product_service, product_supplier_service, purchase_service,
                          order_service, quote_service, replenishment_request_service, sale_service)

import demo_seed  # catálogo, proveedores y clientes de los videos (videos/captura/demo_seed.py)

RNG = random.Random(20261031)
# Día de Caracas, no el del equipo: de 8 p. m. a medianoche el reloj UTC ya va en el día siguiente.
HOY = datetime.now(ZoneInfo("America/Caracas")).date()
INICIO_2026 = date(2026, 1, 2)
# Demanda diaria media por código; los de media baja salen intermitentes a propósito.
DEMANDA = {"HER-001": 1.6, "HER-002": 2.4, "HER-003": 0.35, "HER-004": 0.9, "CON-001": 7.5,
           "CON-002": 11.0, "CON-003": 55.0, "CON-004": 0.6, "ELE-001": 0.8, "ELE-002": 4.2,
           "ELE-003": 3.1, "ELE-004": 6.0, "PLO-001": 3.4, "PLO-002": 0.9, "PLO-003": 2.2}
# Productos que se dejan sin reponer al final para que aparezcan bajo mínimo y en reabastecimiento.
SIN_REPONER_AL_FINAL = {"CON-001", "ELE-003", "PLO-001", "HER-004", "CON-003"}


def _cantidad(media, dia):
    """Demanda del día: semana con más salida a mitad de semana y leve crecimiento en el año."""
    factor = (0.8, 1.1, 1.2, 1.15, 1.0, 0.75)[dia.weekday()] * (1 + 0.15 * dia.timetuple().tm_yday / 365)
    esperado = media * factor
    if esperado < 1:
        return 1 if RNG.random() < esperado else 0
    return max(0, round(RNG.gauss(esperado, esperado * 0.35)))


def _dias_habiles(desde, hasta):
    dia = desde
    while dia <= hasta:
        if dia.weekday() < 6:
            yield dia
        dia += timedelta(days=1)


def _fechar(movimientos, cuando):
    for movimiento in movimientos:
        movimiento.created_at = cuando


COLORES = {"HER": ((29, 78, 216), (96, 165, 250)), "CON": ((194, 65, 12), (251, 146, 60)),
           "ELE": ((13, 148, 136), (94, 234, 212)), "PLO": ((109, 40, 217), (167, 139, 250))}
FUENTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _ilustracion(producto):
    """Imagen ilustrativa (no es una foto): color de la categoría, nombre y código del producto."""
    oscuro, claro = COLORES[producto.code[:3]]
    imagen = Image.new("RGB", (640, 640))
    pinta = ImageDraw.Draw(imagen)
    for y in range(640):
        t = y / 639
        pinta.line([(0, y), (640, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(claro, oscuro)))
    pinta.rounded_rectangle((70, 150, 570, 490), radius=36, fill=(255, 255, 255))
    try:
        grande, chica = ImageFont.truetype(FUENTE, 40), ImageFont.truetype(FUENTE, 30)
    except OSError:  # imagen Docker sin DejaVu: la fuente incluida en Pillow
        grande, chica = ImageFont.load_default(40), ImageFont.load_default(30)
    palabras, lineas = producto.name.split(), [""]
    for palabra in palabras:
        if pinta.textlength(f"{lineas[-1]} {palabra}".strip(), font=grande) > 440:
            lineas.append(palabra)
        else:
            lineas[-1] = f"{lineas[-1]} {palabra}".strip()
    y = 320 - 26 * len(lineas)
    for linea in lineas:
        pinta.text((320, y), linea, font=grande, fill=oscuro, anchor="mt")
        y += 52
    pinta.text((320, 440), producto.code, font=chica, fill=(100, 116, 139), anchor="mm")
    salida = io.BytesIO()
    imagen.save(salida, "PNG")
    salida.seek(0)
    return FileStorage(salida, filename=f"{producto.code}.png", content_type="image/png")


def _imagenes(users, productos):
    for producto in productos.values():
        login_user(users["asistente"])
        product_image_service.set_image(producto.id, _ilustracion(producto))
        if producto.approval_status != "approved":
            continue  # alta pendiente a propósito: la imagen viaja con su propuesta de alta
        propuesta = ProductChange.query.filter_by(product_id=producto.id, status="pending").one()
        login_user(users["admin"])
        product_service.decide_product(producto.id, approve=True, proposal_id=propuesta.id)


def _historico_2025(admin, productos):
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["event_date", "product_code", "product_name", "quantity", "record_type",
                       "record_status", "document_number", "source_record_id", "source_line_id", "unit_price"])
    linea = 0
    for dia in _dias_habiles(date(2025, 1, 2), date(2025, 12, 30)):
        for codigo, media in DEMANDA.items():
            cantidad = _cantidad(media * 0.9, dia)
            if cantidad:
                linea += 1
                escritor.writerow([dia.isoformat(), codigo, productos[codigo].name, cantidad, "sale", "issued",
                                   f"F-{linea:06d}", f"F-{linea:06d}", "1", str(productos[codigo].sale_price)])
    archivo = FileStorage(io.BytesIO(salida.getvalue().encode("utf-8-sig")), filename="ventas_2025.csv",
                          content_type="text/csv")
    login_user(admin)
    lote = historical_import_service.upload_import(archivo, source_system="sistema_comercial",
                                                   document_type="factura", actor_user_id=admin.id)
    historical_import_service.preview_import(lote.public_id, {}, actor_user_id=admin.id)
    _, token, _ = historical_import_service.dry_run_import(lote.public_id, actor_user_id=admin.id)
    historical_import_service.confirm_import(lote.public_id, confirmation_token=token, actor_user_id=admin.id)
    return linea


# Formas de cobro de la demo: (método, condición). «Por cobrar» queda a crédito a 30 días.
COBROS = (("cash", "cash"), ("debit_card", "cash"), ("transfer", "cash"), ("cash", "cash"),
          ("credit_card", "cash"), ("receivable", "net_30"))


def _venta(productos, cliente, grupo, cuando):
    """Venta facturada (VTA-######) por el vendedor; descuenta stock igual que una nota de entrega."""
    metodo, condicion = COBROS[RNG.randrange(len(COBROS))]
    datos = {"idempotency_key": f"DEFENSA-VTA-{cuando:%Y%m%d%H%M}-{RNG.randrange(10**8):08d}",
             "customer_id": cliente.id, "payment_method": metodo, "payment_condition": condicion,
             "items": [{"product_id": productos[c].id, "quantity": q,
                        "discount_percent": "5" if RNG.random() < 0.1 else "0"} for c, q in grupo]}
    if metodo == "cash":  # el cliente paga redondeado hacia arriba: el sistema calcula el vuelto
        total = sum(productos[c].sale_price * q for c, q in grupo)
        datos["cash_received"] = str(int(total) + 1 + RNG.choice((0, 0, 4, 9)))
    venta, _ = sale_service.create_sale(datos)
    venta.sold_at = venta.created_at = venta.updated_at = cuando
    for linea in venta.lines:
        linea.created_at = cuando
        _fechar([linea.stock_movement], cuando)


def _operacion_2026(users, productos, clientes):
    """Ventas y notas de entrega diarias y entradas de reposición, fechadas desde enero hasta ayer."""
    notas = entradas = ventas = 0
    ultimo_mes = HOY - timedelta(days=21)
    for dia in _dias_habiles(INICIO_2026, HOY - timedelta(days=1)):
        cuando = datetime(dia.year, dia.month, dia.day, 14, RNG.randint(0, 59))
        lineas = [(codigo, _cantidad(media, dia)) for codigo, media in DEMANDA.items()]
        lineas = [(codigo, cantidad) for codigo, cantidad in lineas if cantidad]
        login_user(users["inventario"])
        for codigo, cantidad in lineas:
            producto = productos[codigo]
            if producto.current_stock < cantidad * 3 and not (dia >= ultimo_mes and codigo in SIN_REPONER_AL_FINAL):
                lote = max(round(DEMANDA[codigo] * 30), cantidad * 4)
                inventory_service.register_entry({"product_id": producto.id, "quantity": lote,
                                                  "reason": "Reposición de proveedor"})
                _fechar(StockMovement.query.filter_by(product_id=producto.id)
                        .order_by(StockMovement.id.desc()).limit(1), cuando - timedelta(hours=3))
                entradas += 1
        lineas = [(codigo, min(cantidad, productos[codigo].current_stock)) for codigo, cantidad in lineas]
        lineas = [(codigo, cantidad) for codigo, cantidad in lineas if cantidad > 0]
        for inicio in range(0, len(lineas), 4):
            grupo = lineas[inicio:inicio + 4]
            cliente = clientes[RNG.randrange(len(clientes))]
            login_user(users["vendedor"])
            if (inicio // 4 + dia.toordinal()) % 2 == 0:  # la mitad de la demanda se factura como venta
                _venta(productos, cliente, grupo, cuando)
                ventas += 1
                continue
            nota = delivery_note_service.create_note({
                "customer_id": cliente.id,
                "customer_name": cliente.name, "customer_document": cliente.tax_id,
                "items": [{"product_id": productos[c].id, "quantity": q,
                           "expected_unit_price": str(productos[c].sale_price)} for c, q in grupo]})
            nota = db.session.get(DeliveryNote, nota.id)
            nota.created_at = cuando
            for item in nota.items:
                item.created_at = cuando
                _fechar([db.session.get(StockMovement, item.issue_stock_movement_id)], cuando)
            notas += 1
        db.session.commit()
    return notas, entradas, ventas


def _compras(users, productos, proveedores):
    """Ciclo real de compras en sus distintos estados, con fecha de hoy."""
    def solicitud(lineas, nota):
        login_user(users["inventario"])
        return replenishment_request_service.create(
            {"items": [{"product_id": productos[c].id, "quantity": q} for c, q in lineas], "notes": nota})

    def preparar(fila, proveedor):
        login_user(users["asistente"])
        replenishment_request_service.start(fila.id)
        cotizacion = replenishment_request_service.create_quote(fila.id, {
            "supplier_id": proveedor.id, "currency": "USD", "issued_on": HOY.isoformat(),
            "valid_until": (HOY + timedelta(days=15)).isoformat(),
            "items": [{"product_id": l.product_id, "unit_price": str(db.session.get(Product, l.product_id)
                                                                     .purchase_price)} for l in fila.lines]})
        replenishment_request_service.prepare_order(fila.id, {"supplier_quote_id": cotizacion.id})
        return replenishment_request_service.get_request(fila.id).purchase_order_id

    def aprobar(orden_id):
        login_user(users["admin"])
        purchase_service.decide_order(orden_id, {}, approve=True)

    # 1) Recibida completa.
    orden = preparar(solicitud([("ELE-002", 60), ("ELE-004", 80)], "Reposición mensual de electricidad"),
                     proveedores[2])
    aprobar(orden)
    login_user(users["inventario"])
    recibida = db.session.get(PurchaseOrder, orden)
    purchase_service.receive_order(orden, {"received_at": HOY.isoformat(), "notes": "Llegó completo.",
                                           "items": [{"line_id": l.id, "quantity": l.quantity_ordered}
                                                     for l in recibida.lines]})
    # 2) Aprobada, esperando mercancía (cuenta como suministro pendiente).
    aprobar(preparar(solicitud([("CON-002", 200)], "Cabillas para obra de cliente"), proveedores[1]))
    # 3) Borrador pendiente de aprobación del administrador.
    preparar(solicitud([("HER-001", 24), ("HER-002", 40)], "Reposición de herramientas"), proveedores[0])
    # 4) Solicitud abierta, todavía sin procesar.
    solicitud([("PLO-002", 12)], "Pedido de llaves de paso")
    db.session.commit()


def _distribuidor_general(asistente, productos, proveedores):
    """El primer proveedor también surte todo el catálogo (más caro): así cualquier selección de
    reabastecimiento tiene un proveedor común, porque cada solicitud genera una sola orden."""
    login_user(asistente)
    general = proveedores[0]
    for producto in productos.values():
        if producto.approval_status != "approved":
            continue
        if ProductSupplier.query.filter_by(product_id=producto.id, supplier_id=general.id).first():
            continue
        product_supplier_service.create_link(producto.id, {
            "supplier_id": general.id, "purchase_price": str((producto.purchase_price * 105 / 100).quantize(producto.purchase_price)),
            "purchase_price_currency": "USD", "lead_time_days": 7})


def _cotizaciones_y_pedidos(vendedor, productos, clientes):
    """Cotizaciones y pedidos de clientes en sus distintos estados (sin efecto en stock)."""
    login_user(vendedor)
    codigos = [c for c, p in productos.items() if p.is_active and p.approval_status == "approved" and not p.is_service]
    def lineas(n):
        return [{"product_id": productos[c].id, "quantity": RNG.randint(1, 12)} for c in RNG.sample(codigos, n)]
    clientes = [c for c in clientes if c.name] or clientes
    for i, estado in enumerate(("pending", "sent", "sent", "accepted", "accepted", "rejected", "pending", "sent")):
        quote_service.create_quote({"customer_id": clientes[i % len(clientes)].id, "status": estado,
                                    "validity_days": (7, 15, 30)[i % 3],
                                    "discount_percent": "5" if i % 3 == 0 else "0", "items": lineas(2 + i % 3),
                                    "notes": "Cotización solicitada en mostrador"})
    for i, (estado, cobro, prioridad) in enumerate((("pending", "pending", "high"), ("processing", "paid", "medium"),
                                                    ("processing", "pending", "urgent"), ("pending", "paid", "low"),
                                                    ("completed", "paid", "medium"), ("cancelled", "pending", "low"))):
        pedido = order_service.create_order({"customer_id": clientes[(i + 3) % len(clientes)].id,
                                             "status": "processing" if estado in ("completed", "processing") else "pending",
                                             "payment_status": cobro, "priority": prioridad, "items": lineas(2 + i % 2),
                                             "estimated_delivery_date": (HOY + timedelta(days=3 + i)).isoformat(),
                                             "delivery_address": "Entrega en obra, zona industrial",
                                             "notes": "Pedido de cliente para despacho"})
        if estado in ("completed", "cancelled"):
            order_service.change_status(pedido.order_number, {"status": estado})


def pendientes_de_revision(users):
    """Varias solicitudes de ajuste y varios cierres comerciales esperando al Administrador, para que esas
    bandejas no se presenten vacías ni con un solo caso. Idempotente: solo completa lo que falta."""
    from app.models.inventory_adjustment import InventoryAdjustmentRequest
    from app.models.purchase_closure import PurchaseClosureRequest
    from app.services import inventory_adjustment_service

    creados = {"ajustes": 0, "cierres": 0}
    productos = {p.code: p for p in Product.query.all()}
    if not InventoryAdjustmentRequest.query.count():  # solo si nunca hubo: lo que se decida en la defensa no se repone
        login_user(users["inventario"])
        for codigo, delta, motivo, referencia in (
                ("CON-004", -1, "Conteo físico: un saco de arena se rompió en el patio.", "CONTEO-0311"),
                ("HER-002", -2, "Dos destornilladores dañados en exhibición.", "MERMA-0412"),
                ("ELE-001", 1, "Rollo encontrado en el depósito que no estaba registrado.", "CONTEO-0311"),
                ("PLO-002", -1, "Llave de paso devuelta por defecto de fábrica.", "DEV-0087")):
            producto = productos.get(codigo)
            if producto is None or not producto.is_active or producto.current_stock + delta < 0:
                continue
            inventory_adjustment_service.create_request({"product_id": producto.id,
                                                         "new_stock": producto.current_stock + delta,
                                                         "reason": motivo, "external_reference": referencia})
            creados["ajustes"] += 1
    if not PurchaseClosureRequest.query.count():
        proveedores = Supplier.query.filter_by(approval_status="approved", is_active=True).order_by(Supplier.id).all()
        for (codigo, cantidad, nota), (tipo, motivo) in zip(
                ((("ELE-003", 40, "Cinta aislante para la temporada")),
                 (("PLO-001", 30, "Tubos para proyecto de urbanización")),
                 (("HER-003", 10, "Niveles para cuadrilla de obra"))),
                (("price_change", "El proveedor subió el precio un 12 % después de aprobada la orden."),
                 ("unavailable", "El proveedor informó que no tiene el producto hasta el próximo mes."),
                 ("unavailable", "Mercancía agotada en el proveedor; se comprará a otro."))):
            producto = productos.get(codigo)
            if producto is None or not proveedores:
                continue
            login_user(users["inventario"])
            fila = replenishment_request_service.create({"items": [{"product_id": producto.id, "quantity": cantidad}],
                                                         "notes": nota})
            login_user(users["asistente"])
            replenishment_request_service.start(fila.id)
            enlace = ProductSupplier.query.filter_by(product_id=producto.id, is_active=True).order_by(ProductSupplier.id).first()
            proveedor = db.session.get(Supplier, enlace.supplier_id) if enlace else proveedores[0]
            cotizacion = replenishment_request_service.create_quote(fila.id, {
                "supplier_id": proveedor.id, "currency": "USD", "issued_on": HOY.isoformat(),
                "valid_until": (HOY + timedelta(days=15)).isoformat(),
                "items": [{"product_id": producto.id, "unit_price": str(producto.purchase_price)}]})
            replenishment_request_service.prepare_order(fila.id, {"supplier_quote_id": cotizacion.id})
            orden_id = replenishment_request_service.get_request(fila.id).purchase_order_id
            login_user(users["admin"])
            purchase_service.decide_order(orden_id, {}, approve=True)
            login_user(users["asistente"])
            purchase_service.request_closure(orden_id, {"kind": tipo, "reason": motivo})
            creados["cierres"] += 1
    db.session.commit()
    return creados


def seed(users):
    resumen = demo_seed.seed(users)
    productos = {p.code: p for p in Product.query.all()}
    inicio = datetime(2025, 12, 31, 12, 0)
    for fila in StockMovement.query.all():
        fila.created_at = inicio
    for nota in DeliveryNote.query.all():
        nota.created_at = inicio
        for item in nota.items:
            item.created_at = inicio
    db.session.commit()
    clientes = Customer.query.all()
    proveedores = Supplier.query.order_by(Supplier.id).all()
    _imagenes(users, productos)
    resumen["historico_2025_lineas"] = _historico_2025(users["admin"], productos)
    resumen["notas_2026"], resumen["entradas_2026"], resumen["ventas_2026"] = _operacion_2026(users, productos, clientes)
    _distribuidor_general(users["asistente"], productos, proveedores)
    _compras(users, productos, proveedores)
    _cotizaciones_y_pedidos(users["vendedor"], productos, clientes)
    resumen["pendientes_de_revision"] = pendientes_de_revision(users)
    return resumen
