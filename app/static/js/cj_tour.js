/* Recorrido guiado por módulo: resalta cada parte de la pantalla y explica para qué sirve.
   Sin dependencias ni internet. Se abre con el botón «?» (#cj-tour-open) o con ?tour=1 en la URL.
   La primera vez que alguien entra a un módulo se le ofrece (aviso discreto, no bloquea).
   Los pasos cuyo elemento no existe o no se ve (por rol o por tamaño de pantalla) se omiten. */
(function () {
    "use strict";
    if (document.documentElement.dataset.referenceMode === "1") return;

    const S = (sel, title, text) => ({ sel, title, text });
    const I = (title, text) => ({ sel: null, title, text });
    const SEARCH = S("#ix-search-input", "Búsqueda global", "Escriba un producto, cliente o número de venta y vaya directo a su ficha desde cualquier pantalla.");
    const BELL = S("#ix-bell", "Alertas", "Avisos que requieren atención: stock bajo, aprobaciones pendientes y procesos terminados.");
    const TABLE = (text) => S(["main table", "main [role=table]", "main .ix-card"], "Listado", text);

    const TOURS = [
        { match: /^\/dashboard\/?$/, name: "Inicio", steps: [
            I("Bienvenido a El Conejo", "Este recorrido le muestra en un minuto cómo está organizado el sistema. Puede repetirlo cuando quiera con el botón «?» de la parte superior de cada pantalla, junto a las alertas."),
            S("#ix-sidebar", "Menú principal", "Cada módulo está aquí: Inventario, Ventas, Compras, Chatbot, Reportes y análisis y Configuración. Solo ve lo que su rol puede usar."),
            S("#cj-tour-open", "Recorrido de cada pantalla", "Este botón «?» explica la pantalla en la que está. Úselo cuando tenga dudas."),
            S("#ix-nav-collapse", "Encoger el menú", "Deja solo los íconos para ganar espacio. El sistema recuerda su preferencia."),
            S("#ix-menu-toggle", "Menú en pantallas pequeñas", "En teléfonos y tabletas el menú se abre con este botón."),
            SEARCH, BELL,
            S("#kpi-row", "Indicadores del día", "Despachos, productos en stock, clientes atendidos y alertas, comparados con el día anterior."),
            S("#card-activity", "Movimientos recientes", "Las últimas entradas y salidas de inventario con su documento de origen."),
            S("#card-lowstock", "Bajo stock", "Productos por debajo de su mínimo: son candidatos a reposición."),
            S("#card-actions", "Acciones rápidas", "Atajos a las tareas más comunes de su rol."),
            I("Cada módulo tiene su recorrido", "Al entrar por primera vez a cada pantalla se le ofrecerá su propio recorrido. La «Guía de uso» del menú explica todo con más detalle."),
        ] },
        { match: /^\/products\/?$/, name: "Productos", steps: [
            I("Productos", "El catálogo maestro: código, nombre, categoría, precios, stock mínimo y proveedor de cada artículo. El stock no se edita aquí: cambia solo con movimientos."),
            S("#ix-prod-search", "Buscar", "Por código, nombre o categoría."),
            S("#ix-prod-filters", "Filtros", "Por categoría, estado de stock (disponible, bajo, agotado), proveedor y aprobación."),
            S(["#ix-new-product", "main [id*=new]", "main button.ix-btn-primary"], "Nuevo producto", "Un producto creado o modificado por inventario queda «pendiente» hasta que el administrador lo aprueba."),
            TABLE("Haga clic en un producto para ver su ficha, historial de movimientos, proveedores y pronóstico."),
        ] },
        { match: /^\/categories\/?$/, name: "Categorías", steps: [
            I("Categorías", "Agrupan los productos (construcción, electricidad, herramientas…) para filtrar, reportar y analizar la demanda por grupo."),
            S("#ix-cat-search", "Buscar", "Encuentre una categoría por nombre."),
            S("#ix-cat-filters", "Filtros y orden", "Activas o inactivas, estado de aprobación y orden por nombre o cantidad de productos."),
            TABLE("Cada tarjeta muestra cuántos productos tiene. Una categoría con productos no se puede eliminar, solo desactivar."),
        ] },
        { match: /^\/inventory\/?$/, name: "Movimientos", steps: [
            I("Movimientos de inventario", "Toda variación de stock queda registrada aquí con fecha, usuario, motivo y documento: entradas, salidas, ventas, notas de entrega, recepciones y ajustes. Es el kárdex del negocio."),
            S(["main [id^=mv-new]", "main button.ix-btn-primary"], "Registrar movimiento", "Entrada (llega mercancía), salida (sale sin venta) o ajuste. Una salida mayor al stock disponible se rechaza: el inventario nunca queda negativo."),
            S("#mv-adjustment-requests", "Solicitudes de ajuste", "Los ajustes por diferencias de conteo se solicitan y el administrador los aprueba."),
            TABLE("Filtre por tipo, producto o fechas. Cada fila indica el stock antes y después del movimiento."),
        ] },
        { match: /^\/reconciliation/, name: "Cortes y conciliaciones", steps: [
            I("Cortes y conciliaciones", "Compara el stock del sistema con un conteo físico y deja constancia de cada diferencia."),
            S("main section.po-card", "Programación de cortes", "Un corte es una fotografía del stock en una fecha. Puede programarse automático."),
            S("#rc-new", "Nueva conciliación", "Cargue el conteo físico (CSV o manual); el sistema calcula las diferencias y propone los ajustes."),
            S(["#rc-result", "main table"], "Historial", "Cada conciliación conserva su resultado: sin observaciones o con discrepancias."),
        ] },
        { match: /^\/catalog\/?$/, name: "Catálogo visual", steps: [
            I("Catálogo visual", "Vista de solo consulta con foto, precio y disponibilidad: útil para atender al cliente en mostrador."),
            S("section.catalog-filters", "Buscar y filtrar", "Por nombre, código, categoría o disponibilidad, y ordene por nombre o precio."),
            S(["main .catalog-grid", "main .catalog-page"], "Tarjetas", "Cada tarjeta indica si hay existencia, poca o ninguna."),
        ] },
        { match: /^\/sales\/?$/, name: "Ventas", steps: [
            I("Ventas", "Tablero del período: total vendido, cantidad de ventas, ticket promedio, métodos de pago y mejores clientes. El vendedor ve sus ventas; el administrador, todas."),
            S(["main .sa-kpis", "main [class*=kpi]"], "Indicadores", "Comparados con el período anterior."),
            S(["main a[href='/sales/new']", "main a[href^='/sales/new']"], "Nueva venta", "Desde aquí se registra una venta con su cobro."),
            S(["main canvas", "main .ix-card"], "Gráficas", "Evolución de las ventas y su reparto por forma de pago."),
        ] },
        { match: /^\/sales\/new\/?$/, name: "Nueva venta", steps: [
            I("Registrar una venta", "Cuatro pasos: cliente, productos, forma de pago y guardar. Al guardar se descuenta el stock y queda el comprobante listo para imprimir."),
            S("#sv-customer-search", "1 · Cliente", "Búsquelo por nombre, RIF o teléfono. Si no existe, créelo en Ventas › Clientes."),
            S(["#sv-product-search", "#sv-add-product"], "2 · Productos", "Busque y elija cada producto; ajuste cantidad y descuento. Si pide más de lo que hay en stock, el sistema lo rechaza."),
            S("#sv-payment-method", "3 · Forma de pago", "Efectivo, tarjeta de débito o crédito, transferencia o «por cobrar» (a crédito)."),
            S("#sv-payment-condition", "Condición", "Contado o crédito a 15, 30, 60 o 90 días."),
            S(["#sv-cash-field", "#sv-cash-received"], "Efectivo y vuelto", "En efectivo escriba cuánto entregó el cliente: el vuelto se calcula solo. No acepta un monto menor al total."),
            S("#sv-save", "4 · Guardar", "Registra la venta con número VTA-000001, VTA-000002… y muestra el enlace a su detalle y comprobante."),
        ] },
        { match: /^\/sales\/list\/?$/, name: "Listado de ventas", steps: [
            I("Listado de ventas", "Todas las ventas registradas con su número, cliente, total, forma de pago y estado."),
            TABLE("Filtre por fechas, cliente o forma de pago. Haga clic en una venta para ver su detalle e imprimir el comprobante."),
        ] },
        { match: /^\/sales\/VTA-/, name: "Detalle de venta", steps: [
            I("Detalle de la venta", "Cliente, vendedor, fecha, forma de pago, efectivo recibido, vuelto y cada producto vendido."),
            S(["main a[href$='/print']", "main [href*=print]"], "Imprimir comprobante", "Abre el comprobante (documento no fiscal) listo para imprimir o guardar como PDF."),
        ] },
        { match: /^\/sales\/customers\/?$/, name: "Clientes", steps: [
            I("Clientes", "Datos de contacto, RIF o cédula, compras y saldo de cada cliente."),
            S("#cu-search", "Buscar", "Por nombre, documento o teléfono."),
            S("#cu-new", "Nuevo cliente", "El RIF, el teléfono y el correo se validan al guardar."),
            TABLE("Haga clic en un cliente para ver su historial de compras y notas de entrega."),
        ] },
        { match: /^\/sales\/quotes\/?$/, name: "Cotizaciones", steps: [
            I("Cotizaciones", "Presupuestos para el cliente con vigencia de 7, 15 o 30 días. No mueven inventario."),
            TABLE("Estados: pendiente, enviada, aceptada o rechazada. Cambie el estado desde el detalle de cada cotización."),
        ] },
        { match: /^\/sales\/orders\/?$/, name: "Pedidos", steps: [
            I("Pedidos de clientes", "Encargos por despachar con prioridad, fecha estimada de entrega y estado de pago."),
            TABLE("Estados: pendiente, en proceso, completado o cancelado. Use los filtros para ver lo urgente primero."),
        ] },
        { match: /^\/delivery-notes\/?$/, name: "Notas de entrega", steps: [
            I("Notas de entrega", "Documentan cada despacho de mercancía al cliente y descuentan el stock. También alimentan el pronóstico de demanda."),
            S("#btn-new-note", "Nueva nota", "Cliente, productos y cantidades; el sistema muestra una revisión antes de confirmar la salida de inventario."),
            S(["#f-status", "#btn-clear-filters"], "Filtros", "Por estado (emitida o cancelada), cliente y fechas."),
            TABLE("Desde cada nota se descarga el PDF. Solo el administrador puede cancelarla, con motivo, y el stock se devuelve."),
        ] },
        { match: /^\/purchases\/requests/, name: "Solicitudes de reposición", steps: [
            I("Solicitudes de reposición", "Primer paso del ciclo de compras: inventario pide reponer productos, a mano o desde la recomendación del pronóstico."),
            S(["main a[href*='requests/new']", "main [id*=new]"], "Nueva solicitud", "Elija productos y cantidades; la cantidad sugerida viene del punto de reorden."),
            S(["#sr-status", "#sr-search"], "Filtros", "Abierta, en proceso, convertida en orden de compra o anulada."),
            TABLE("El asistente toma cada solicitud, cotiza con proveedores y prepara la orden de compra."),
        ] },
        { match: /^\/purchases\/?$/, name: "Órdenes de compra", steps: [
            I("Órdenes de compra", "Ciclo completo: solicitud → cotización → orden → aprobación del administrador → recepción. Cada paso lo hace un rol distinto (separación de funciones)."),
            S("#po-toggle-filters", "Filtros", "Por estado, proveedor y fechas."),
            S("#po-export", "Exportar", "Descarga el listado en CSV."),
            S("section.po-orders", "Órdenes", "Haga clic en una orden para ver sus productos, totales, aprobaciones y recepciones."),
        ] },
        { match: /^\/purchases\/approvals/, name: "Aprobaciones", steps: [
            I("Pendientes de aprobación", "Solo el administrador aprueba o rechaza órdenes de compra. Quien prepara la orden no puede aprobarla."),
            S("main section.po-card", "Decisiones pendientes", "Ordenadas de la más antigua a la más reciente. Al aprobar, la orden queda lista para recibir."),
        ] },
        { match: /^\/purchases\/receptions/, name: "Recepciones", steps: [
            I("Recepciones", "Cuando llega la mercancía, inventario registra lo recibido. Solo la recepción sube el stock, y admite entregas parciales."),
            TABLE("Cada recepción muestra la orden, el proveedor, lo recibido y la diferencia contra lo pedido."),
        ] },
        { match: /^\/suppliers/, name: "Proveedores", steps: [
            I("Proveedores", "Empresas que surten la ferretería, con RIF, contacto, tiempo de entrega y productos que ofrecen."),
            S(["main [id*=new]", "main button.ix-btn-primary"], "Nuevo proveedor", "El RIF se valida. El tiempo de entrega se usa para calcular el punto de reorden."),
            TABLE("Haga clic en un proveedor para ver sus productos, precios y órdenes."),
        ] },
        { match: /^\/chatbot\/?$/, name: "Chatbot", steps: [
            I("Asistente de inventario", "Responde preguntas en español sobre productos, stock, precios, ventas, cobros, compras, pronósticos y cómo usar el sistema. Funciona sin internet y solo muestra lo que su rol puede ver."),
            S("aside.chatbot-guide", "Consultas rápidas", "Un clic y la pregunta se envía sola. Buen punto de partida."),
            S("#chatbot-input", "Escriba su pregunta", "Por ejemplo: «stock del cemento», «ventas de este mes», «pronóstico de CON-001», «¿qué es el WAPE?»."),
            S("#chatbot-send", "Enviar", "También con la tecla Enter. Debajo de cada respuesta aparecen sugerencias para seguir preguntando."),
            S("section.chatbot-conversation", "Conversación", "El asistente solo consulta: nunca crea ni modifica datos."),
        ] },
        { match: /^\/reports\/sales/, name: "Reportes de ventas", steps: [
            I("Reportes de ventas", "Ventas por período, categoría, producto y cliente, con exportación a CSV o PDF."),
            S(["main [role=tablist]", "main .rs-tabs"], "Pestañas", "Cambie la vista del reporte."),
            S(["main [id^=rs-export]", "main button[id*=export]"], "Exportar", "Descarga el reporte en CSV o PDF."),
            S(["main canvas", "main .ix-card"], "Gráficas", "Pase el cursor sobre una gráfica para ver los valores."),
        ] },
        { match: /^\/inventory\/summary/, name: "Resumen de inventario", steps: [
            I("Resumen de inventario", "Valor del inventario, productos por estado de stock, rotación y categorías con más existencia."),
            S(["main canvas", "main .ix-card"], "Indicadores y gráficas", "La rotación usa las salidas registradas: ventas, notas de entrega y salidas manuales."),
        ] },
        { match: /^\/predictive\/demand/, name: "Pronóstico de demanda", steps: [
            I("Pronóstico de demanda", "Cuánto se espera vender de cada producto en 7, 30 o 90 días. Por producto compiten seis modelos (ingenuo, promedio, media móvil, tendencia, ARIMA y Random Forest) y gana el de menor error en el backtest."),
            S("#px-filters", "Filtros", "Por categoría, horizonte y modelo. «Automático» usa el mejor modelo de cada producto."),
            S("section.px-table-card", "Resultados", "Demanda esperada, margen ± y modelo elegido. Haga clic en un producto para ver su gráfica y su detalle."),
            I("¿Y si hay poca historia?", "Un producto necesita al menos 30 días con 8 de demanda (o 60 con 12). Si no los tiene, el sistema lo indica como «datos insuficientes» en lugar de inventar un pronóstico."),
        ] },
        { match: /^\/predictive\/replenishment/, name: "Reabastecimiento", steps: [
            I("Reabastecimiento", "Qué comprar y cuánto. Punto de reorden = demanda durante el tiempo de entrega + stock mínimo. Cantidad sugerida = punto de reorden − (stock + lo ya pedido)."),
            S("#px-filters", "Filtros", "Por categoría y prioridad."),
            S("section.px-table-card", "Recomendaciones", "Prioridad alta si el stock se agota antes de que llegue la reposición. Desde aquí se crea la solicitud de compra: el sistema sugiere, una persona decide."),
        ] },
        { match: /^\/predictive\/critical/, name: "Productos críticos", steps: [
            I("Productos críticos", "Los que están agotados o se agotarán pronto según el pronóstico."),
            S("section.px-table-card", "Listado", "Días de cobertura y riesgo de cada producto. Atiéndalos primero."),
        ] },
        { match: /^\/predictive\/trends/, name: "Tendencias", steps: [
            I("Tendencias", "Productos cuya demanda sube o baja comparada con el período anterior."),
            S("section.px-table-card", "Listado", "Úselo para ajustar mínimos y anticipar compras de temporada."),
        ] },
        { match: /^\/predictive\/accuracy/, name: "Precisión del modelo", steps: [
            I("Precisión del modelo", "Demuestra qué tan bueno es el pronóstico: compara lo pronosticado con la demanda registrada (ventas, notas de entrega e histórico) en días que el modelo no usó para aprender (backtest)."),
            S("section.px-metrics-card", "Métricas de error", "WAPE (principal): error total ÷ demanda total; 30 % = se equivoca en 30 de cada 100 unidades. MAE y RMSE en unidades y sesgo (si tiende a pasarse o quedarse corto)."),
            S("section.px-accuracy-chart-card", "Pronóstico vs. demanda registrada", "La línea del pronóstico contra la de la demanda registrada en el último período validado."),
            S("section.px-ape-card", "Distribución del error", "Cuántos días el error fue pequeño o grande."),
        ] },
        { match: /^\/historical-imports/, name: "Importación histórica", steps: [
            I("Importación histórica", "Carga las ventas de 2025 desde un archivo CSV para que el pronóstico tenga historia."),
            S("#btn-download-template", "Plantilla", "Descargue el formato esperado del archivo."),
            S("#btn-new-import", "Nueva importación", "Suba el archivo: primero se previsualiza y valida, luego se simula y por último se confirma."),
            S("#imports-view", "Importaciones", "Cada carga con su estado y sus errores por fila."),
        ] },
        { match: /^\/predictions\/?$/, name: "Diagnóstico de historial", steps: [
            I("Diagnóstico de historial", "Indica qué productos tienen datos suficientes para pronosticar y cuáles no, y por qué."),
            S(["#f-class", "#f-search"], "Filtros", "Sin historial, insuficiente, limitado o apto."),
        ] },
        { match: /^\/historical-2026/, name: "Histórico real 2026", steps: [
            I("Histórico real 2026", "Carga versionada de los datos reales del año en curso, con vista previa y motivo de cada versión."),
        ] },
        { match: /^\/settings/, name: "Configuración", steps: [
            I("Configuración", "Datos de la empresa, usuarios y roles, seguridad, notificaciones, integraciones y respaldos. Solo administrador y soporte técnico."),
            S(["main [role=tablist]", "main nav"], "Secciones", "General, usuarios, seguridad, notificaciones, integraciones y respaldos. Cada rol ve solo las que le corresponden."),
            S("#st-access-list", "Tiempos de acceso", "Cuánto duran el código de acceso sin contraseña, el enlace de recuperación, la sesión y el dispositivo de confianza. Solo el administrador los cambia."),
            S(".st-int-card[data-provider=email]", "Correo electrónico", "Datos del servidor de correo. Guardar los conserva (la contraseña, cifrada); Activar hace que el sistema envíe códigos, enlaces y avisos."),
            S(".st-int-card[data-provider=email] .st-int-test", "Probar", "Envía un correo de prueba y muestra si funciona o por qué falla."),
            S(".st-int-card[data-provider=whatsapp]", "Otros servicios", "WhatsApp, SMS, Google Drive e inicio con Google se configuran igual, cada uno en su formulario."),
            S("#st-save", "Guardar", "Los cambios se aplican al guardar; «Restablecer» vuelve a los valores anteriores."),
        ] },
        { match: /^\/profile/, name: "Mi perfil", steps: [
            I("Mi perfil", "Sus datos, su foto y su contraseña."),
            S("#profile-password", "Cambiar contraseña", "La nueva contraseña debe cumplir la política definida por el administrador en Configuración › Seguridad."),
            S("#profile-save", "Guardar", "Guarda nombre, correo, teléfono y cargo."),
        ] },
        { match: /^\/ayuda/, name: "Guía de uso", steps: [
            I("Guía de uso", "Explica cada módulo, sus reglas y las preguntas frecuentes."),
            S("#hp-filter", "Buscar en la guía", "Escriba una palabra para filtrar las secciones."),
            I("Recorridos guiados", "En cualquier pantalla, el botón «?» de la parte superior repite el recorrido de ese módulo."),
        ] },
    ];

    const tour = TOURS.find((t) => t.match.test(location.pathname));
    if (!tour) return;
    const KEY = `cj-tour:${tour.name}`;
    const store = {
        get(key) { try { return localStorage.getItem(key); } catch { return null; } },
        set(key, value) { try { localStorage.setItem(key, value); } catch { /* sin almacenamiento */ } },
    };

    const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
    const visible = (node) => {
        if (!node) return false;
        const r = node.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) return false;
        const s = getComputedStyle(node);
        return s.visibility !== "hidden" && s.display !== "none" && !node.closest("[hidden]");
    };
    const find = (sel) => {
        for (const q of [].concat(sel)) {
            for (const node of document.querySelectorAll(q)) if (visible(node)) return node;
        }
        return null;
    };

    // Botón flotante «?» para repetir el recorrido.
    const launcher = el("button", "cj-tour-launcher");
    launcher.type = "button";
    launcher.id = "cj-tour-open";
    launcher.setAttribute("aria-label", `Recorrido guiado: ${tour.name}`);
    launcher.title = `¿Cómo funciona? Recorrido de ${tour.name}`;
    launcher.innerHTML = '<i class="ti ti-help-circle" aria-hidden="true"></i><span>Recorrido</span>';
    // En la barra superior, junto a las alertas; flotante solo si la pantalla no tiene esa barra.
    const bell = document.querySelector("main .ix-bell-wrap");
    if (bell && visible(bell)) {
        launcher.classList.add("is-inline");
        bell.before(launcher);
    } else {
        document.body.append(launcher);
    }

    let state = null;

    function close(done) {
        if (!state) return;
        state.layer.remove();
        document.removeEventListener("keydown", state.onKey, true);
        window.removeEventListener("resize", state.onMove);
        window.removeEventListener("scroll", state.onMove, true);
        if (done) store.set(KEY, "visto");
        const back = state.opener;
        state = null;
        back?.focus?.({ preventScroll: true });
    }

    function place() {
        if (!state) return;
        const { box, card, target } = state;
        const vw = document.documentElement.clientWidth, vh = window.innerHeight, gap = 12;
        if (!target) {
            box.hidden = true;
            card.classList.add("is-center");
            card.style.top = card.style.left = "";
            return;
        }
        card.classList.remove("is-center");
        const r = target.getBoundingClientRect();
        const pad = 6;
        box.hidden = false;
        Object.assign(box.style, { top: `${r.top - pad}px`, left: `${r.left - pad}px`, width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px` });
        const cw = card.offsetWidth, ch = card.offsetHeight;
        if (vw < 600) { // teléfono: tarjeta fija abajo o arriba, lejos del elemento
            card.style.left = "12px";
            card.style.top = (r.top + r.height / 2 > vh / 2) ? "12px" : `${vh - ch - 12}px`;
            return;
        }
        let top = r.bottom + gap;
        if (top + ch > vh - 8) top = r.top - ch - gap;
        if (top < 8) top = Math.min(Math.max(8, r.top), vh - ch - 8);
        let left = r.left;
        if (r.width > vw * 0.6 || (top < r.bottom && top + ch > r.top)) left = r.right + gap + cw < vw ? r.right + gap : r.left - cw - gap;
        left = Math.min(Math.max(8, left), vw - cw - 8);
        card.style.top = `${top}px`;
        card.style.left = `${left}px`;
    }

    function show(index) {
        const steps = state.steps;
        state.index = index;
        const step = steps[index];
        state.target = step.sel ? find(step.sel) : null;
        if (state.target) state.target.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
        state.count.textContent = `Paso ${index + 1} de ${steps.length}`;
        state.title.textContent = step.title;
        state.text.textContent = step.text;
        state.prev.disabled = index === 0;
        state.next.textContent = index === steps.length - 1 ? "Terminar" : "Siguiente";
        state.dots.replaceChildren(...steps.map((_, i) => el("span", i === index ? "is-on" : "")));
        place();
        state.next.focus({ preventScroll: true });
    }

    function open(opener) {
        if (state) return;
        closeOffer();
        // Si el menú móvil está abierto, se cierra para no tapar la pantalla.
        document.getElementById("ix-shell")?.classList.remove("is-nav-open");
        const steps = tour.steps.filter((s) => !s.sel || find(s.sel));
        const layer = el("div", "cj-tour");
        const box = el("div", "cj-tour-box");
        const card = el("section", "cj-tour-card");
        card.setAttribute("role", "dialog");
        card.setAttribute("aria-modal", "true");
        card.setAttribute("aria-labelledby", "cj-tour-title");
        const count = el("p", "cj-tour-count");
        const title = el("h2", "cj-tour-title"); title.id = "cj-tour-title";
        const text = el("p", "cj-tour-text"); text.id = "cj-tour-text";
        card.setAttribute("aria-describedby", "cj-tour-text");
        const dots = el("div", "cj-tour-dots"); dots.setAttribute("aria-hidden", "true");
        const skip = el("button", "cj-tour-skip", "Saltar"); skip.type = "button";
        const prev = el("button", "cj-tour-btn", "Anterior"); prev.type = "button";
        const next = el("button", "cj-tour-btn is-primary", "Siguiente"); next.type = "button";
        const nav = el("div", "cj-tour-nav"); nav.append(skip, el("span", "cj-tour-gap"), prev, next);
        card.append(count, title, text, dots, nav);
        layer.append(box, card);
        document.body.append(layer);
        state = { steps, layer, box, card, count, title, text, dots, prev, next, opener, index: 0, target: null };
        skip.addEventListener("click", () => close(true));
        prev.addEventListener("click", () => state.index > 0 && show(state.index - 1));
        next.addEventListener("click", () => (state.index < steps.length - 1 ? show(state.index + 1) : close(true)));
        layer.addEventListener("click", (event) => { if (event.target === layer) close(true); });
        state.onKey = (event) => {
            if (event.key === "Escape") { event.preventDefault(); close(true); }
            else if (event.key === "ArrowRight") next.click();
            else if (event.key === "ArrowLeft") prev.click();
            else if (event.key === "Tab") { // el foco no sale de la tarjeta
                const items = [skip, prev, next].filter((b) => !b.disabled);
                const i = items.indexOf(document.activeElement);
                event.preventDefault();
                items[(i + (event.shiftKey ? items.length - 1 : 1)) % items.length].focus();
            }
        };
        state.onMove = () => place();
        document.addEventListener("keydown", state.onKey, true);
        window.addEventListener("resize", state.onMove);
        window.addEventListener("scroll", state.onMove, true);
        show(0);
    }

    launcher.addEventListener("click", () => open(launcher));

    // Aviso discreto la primera vez (no en navegadores automatizados ni si ya lo vio).
    let offer = null;
    function closeOffer() { offer?.remove(); offer = null; }
    const forced = new URLSearchParams(location.search).get("tour") === "1";
    if (forced) {
        window.addEventListener("load", () => setTimeout(() => open(launcher), 300));
    } else if (!store.get(KEY) && !navigator.webdriver && store.get("cj-tour:off") !== "1") {
        offer = el("aside", "cj-tour-offer");
        offer.setAttribute("aria-label", "Recorrido guiado disponible");
        const msg = el("p", "", "");
        msg.append(el("strong", "", `¿Primera vez en ${tour.name}?`), document.createTextNode(" Le mostramos cómo funciona en menos de un minuto."));
        const yes = el("button", "cj-tour-btn is-primary", "Ver recorrido"); yes.type = "button";
        const no = el("button", "cj-tour-btn", "Ahora no"); no.type = "button";
        const never = el("button", "cj-tour-skip", "No mostrar más avisos"); never.type = "button";
        const row = el("div", "cj-tour-nav"); row.append(never, el("span", "cj-tour-gap"), no, yes);
        offer.append(msg, row);
        yes.addEventListener("click", () => open(launcher));
        no.addEventListener("click", () => { store.set(KEY, "visto"); closeOffer(); });
        never.addEventListener("click", () => { store.set("cj-tour:off", "1"); closeOffer(); });
        window.addEventListener("load", () => setTimeout(() => offer && document.body.append(offer), 700));
    }
})();
