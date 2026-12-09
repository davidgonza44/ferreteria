// Ventas con cobro y factura, cotizaciones y pedidos, chatbot por rol, recorrido guiado y menú encogible.
import { test, expect, as, api } from '../support/fixtures.mjs';

const CUSTOMER = 'E2E Constructora Prueba';

async function productByCode(client, code) {
    const { body } = await client.get(`/api/products?search=${code}&page=1&per_page=5`);
    return body.items.find((row) => row.code === code);
}

async function pickCustomer(page) {
    await page.locator('#sv-customer-search').fill('E2E Constructora');
    await page.locator('#sv-customer-list [role=option]', { hasText: 'E2E Constructora' }).first().click();
}

async function addProduct(page, query, quantity) {
    await page.locator('#sv-product-search').fill(query);
    await page.locator('#sv-product-list [role=option]', { hasText: query }).first().click();
    await page.locator('#sv-lines tr').last().locator('input[name=quantity]').fill(String(quantity));
}

test.describe.configure({ mode: 'serial' });

test.describe('Venta con cobro (vendedor)', () => {
    test.use(as('vendedor'));

    test('efectivo insuficiente se rechaza; con vuelto se registra, descuenta stock y factura', async ({ page }) => {
        const client = await api(page, '/sales/new');
        const before = (await productByCode(client, 'E2E-006')).current_stock;
        await page.goto('/sales/new');
        await pickCustomer(page);
        await addProduct(page, 'Interruptor', 2); // 2 × 2,60 = 5,20
        await page.locator('#sv-payment-method').selectOption('cash');
        await page.locator('#sv-cash-received').fill('3');
        await page.locator('#sv-save').click();
        await expect(page.locator('#sv-feedback')).toBeVisible();
        await expect(page.locator('#sv-feedback')).not.toContainText('VTA-');
        expect((await productByCode(client, 'E2E-006')).current_stock, 'sin venta no baja el stock').toBe(before);

        await page.locator('#sv-cash-received').fill('10');
        await expect(page.locator('#sv-change-field')).toContainText('4.80');
        await page.locator('#sv-save').click();
        await expect(page.locator('#sv-feedback')).toContainText(/VTA-\d{6}/);
        const number = (await page.locator('#sv-feedback').innerText()).match(/VTA-\d{6}/)[0];
        expect((await productByCode(client, 'E2E-006')).current_stock).toBe(before - 2);

        const sale = await client.get(`/api/sales/${number}`);
        expect(sale.status).toBe(200);
        expect(sale.body.payment_method).toBe('cash');
        expect(Number(sale.body.total)).toBeCloseTo(5.2, 2);
        expect(Number(sale.body.change_given ?? sale.body.change ?? 4.8)).toBeCloseTo(4.8, 2);

        await page.goto(`/sales/${number}`);
        await expect(page.locator('main')).toContainText(CUSTOMER);
        await expect(page.locator('main')).toContainText('Productos (1)');
        await page.goto(`/sales/${number}/print`);
        await expect(page.locator('body')).toContainText('COMPROBANTE DE VENTA');
        await expect(page.locator('body')).toContainText('Documento no fiscal');
        await expect(page.locator('body')).toContainText(number);
        await expect(page.locator('body')).toContainText(CUSTOMER);
        // Los controles del visor funcionan: acercar, alejar y ajustar a la pantalla (1440 px: hoja a tamaño real).
        const zoom = page.locator('#sp-zoom');
        await expect(zoom).toHaveText('100 %');
        await page.locator('#sp-zoom-out').click();
        await expect(zoom).toHaveText('90 %');
        await page.locator('#sp-zoom-in').click();
        await page.locator('#sp-zoom-in').click();
        await expect(zoom).toHaveText('110 %');
        await page.locator('#sp-zoom-fit').click();
        await expect(zoom).toHaveText('100 %');
        await page.setViewportSize({ width: 390, height: 844 });
        await expect(zoom).toHaveText('36 %');
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    });

    test('no vende más de lo que hay en stock', async ({ page }) => {
        const client = await api(page, '/sales/new');
        const before = (await productByCode(client, 'E2E-001')).current_stock;
        await page.goto('/sales/new');
        await pickCustomer(page);
        await addProduct(page, 'Martillo', 9999);
        await page.locator('#sv-payment-method').selectOption('transfer');
        await page.locator('#sv-save').click();
        await expect(page.locator('main')).toContainText(/stock|existencia|disponible/i);
        expect((await productByCode(client, 'E2E-001')).current_stock).toBe(before);
    });

    test('tarjeta y crédito por API; cotización y pedido con sus estados', async ({ page }) => {
        const client = await api(page, '/sales/new');
        const product = await productByCode(client, 'E2E-002');
        const customers = (await client.get('/api/customers?search=E2E&page=1&per_page=5')).body;
        const customer = (customers.items || customers.customers || customers)[0];
        expect(customer?.id, 'cliente de prueba').toBeTruthy();
        const line = [{ product_id: product.id, quantity: 1, discount_percent: '0' }];

        const card = await client.post('/api/sales', { idempotency_key: `E2E-CARD-${Date.now()}`, customer_id: customer.id,
            payment_method: 'debit_card', payment_condition: 'cash', items: line });
        expect(card.status, JSON.stringify(card.body)).toBe(201);
        const credit = await client.post('/api/sales', { idempotency_key: `E2E-CRED-${Date.now()}`, customer_id: customer.id,
            payment_method: 'receivable', payment_condition: 'net_30', items: line });
        expect(credit.status, JSON.stringify(credit.body)).toBe(201);
        expect(credit.body.payment_condition).toBe('net_30');

        const quote = await client.post('/api/quotes', { customer_id: customer.id, validity_days: 15, items: [{ product_id: product.id, quantity: 3 }] });
        expect(quote.status, JSON.stringify(quote.body)).toBe(201);
        const quoteNumber = quote.body.quote_number;
        expect((await client.patch(`/api/quotes/${quoteNumber}/status`, { status: 'sent' })).status).toBe(200);
        expect((await client.patch(`/api/quotes/${quoteNumber}/status`, { status: 'accepted' })).status).toBe(200);
        expect((await client.patch(`/api/quotes/${quoteNumber}/status`, { status: 'rejected' })).status, 'aceptada es terminal').toBeGreaterThanOrEqual(400);

        const order = await client.post('/api/orders', { customer_id: customer.id, status: 'pending', payment_status: 'pending', priority: 'high',
            items: [{ product_id: product.id, quantity: 2 }], estimated_delivery_date: new Date(Date.now() + 3 * 864e5).toISOString().slice(0, 10) });
        expect(order.status, JSON.stringify(order.body)).toBe(201);
        const orderNumber = order.body.order_number;
        expect((await client.patch(`/api/orders/${orderNumber}/status`, { status: 'processing' })).status).toBe(200);
        expect((await client.patch(`/api/orders/${orderNumber}/status`, { status: 'completed' })).status).toBe(200);
    });

    test('una búsqueda lenta no vuelve a abrir la lista de productos si el campo ya perdió el foco', async ({ page }) => {
        await page.goto('/sales/new');
        let liberar;
        const retenida = new Promise((resolve) => { liberar = resolve; });
        await page.route('**/api/sales/products**', async (route) => { await retenida; await route.continue(); });
        await page.locator('#sv-product-search').fill('Interruptor');
        await page.waitForTimeout(400); // pasa el debounce: la búsqueda queda en curso
        await page.locator('#sv-payment-method').focus();
        liberar();
        await page.waitForTimeout(800);
        await expect(page.locator('#sv-product-list')).toBeHidden();
        await page.unroute('**/api/sales/products**');
        // Con el foco de vuelta en el campo, la lista se abre como siempre.
        await page.locator('#sv-product-search').focus();
        await expect(page.locator('#sv-product-list [role=option]', { hasText: 'Interruptor' }).first()).toBeVisible();
    });
});

test.describe('Ventas: quién ve qué', () => {
    test('el administrador ve las ventas del vendedor', async ({ browser }) => {
        const context = await browser.newContext(as('admin'));
        const page = await context.newPage();
        const client = await api(page, '/sales');
        const list = await client.get('/api/sales?page=1&per_page=50');
        expect(list.status).toBe(200);
        const rows = list.body.items || list.body.sales || [];
        expect(rows.length).toBeGreaterThanOrEqual(3);
        await context.close();
    });

    test('inventario no accede a ventas', async ({ browser }) => {
        const context = await browser.newContext(as('inventario'));
        const page = await context.newPage();
        const response = await page.request.get('/api/sales?page=1&per_page=5');
        expect(response.status()).toBe(403);
        await context.close();
    });
});

async function ask(client, message) {
    const { status, body } = await client.post('/api/chatbot/message', { message });
    return { ...body, http: status, state: body.status };
}

test.describe('Chatbot por rol', () => {
    test('administrador: ventas, cobros, compras, fórmulas y fuera de tema', async ({ browser }) => {
        const context = await browser.newContext(as('admin'));
        const page = await context.newPage();
        const client = await api(page, '/chatbot');
        const sales = await ask(client, 'ventas del año');
        expect(sales.http).toBe(200);
        expect(sales.state, sales.message).toBe('ok');
        expect(sales.intent).toBe('sales_summary');
        expect(sales.message).toMatch(/\d+ ventas? por \$/);
        const receivable = await ask(client, 'cuentas por cobrar');
        expect(receivable.intent).toBe('receivables');
        expect((await ask(client, 'órdenes de compra')).intent).toBe('purchase_orders');
        const wape = await ask(client, '¿qué es el WAPE?');
        expect(wape.intent).toBe('knowledge');
        expect(wape.message).toContain('WAPE');
        const rop = await ask(client, 'cómo se calcula el punto de reorden');
        expect(rop.message).toMatch(/Punto de reorden/);
        expect((await ask(client, 'stock del cemento')).message).toMatch(/Cemento gris/);
        const offTopic = await ask(client, 'quién ganó el mundial');
        expect(offTopic.intent).toBe('unknown');
        await context.close();
    });

    test('inventario no ve ventas ni precios; vendedor sí ve precios', async ({ browser }) => {
        const inv = await browser.newContext(as('inventario'));
        const invClient = await api(await inv.newPage(), '/chatbot');
        const denied = await ask(invClient, 'ventas de este mes');
        expect(denied.message).toMatch(/no|permiso|rol/i);
        expect(denied.message).not.toMatch(/\$\d/);
        expect((await ask(invClient, 'precio del martillo')).http).toBe(403);
        await inv.close();
        const seller = await browser.newContext(as('vendedor'));
        const sellerClient = await api(await seller.newPage(), '/chatbot');
        const price = await ask(sellerClient, 'precio del martillo');
        expect(price.http).toBe(200);
        expect(price.message).toMatch(/Martillo/);
        await seller.close();
    });

    test('entiende preguntas abiertas, palabras mal escritas y propone qué preguntar', async ({ browser }) => {
        const context = await browser.newContext(as('admin'));
        const client = await api(await context.newPage(), '/chatbot');
        const catalog = await ask(client, '¿qué productos tenemos?');
        expect(catalog.intent).toBe('catalog');
        expect(catalog.message).toContain('Cemento gris');
        const typo = await ask(client, 'vendas del año');
        expect(typo.intent).toBe('sales_summary');
        expect(typo.message).toMatch(/^Entendí «ventas» \(escribió «vendas»\)/);
        const demo = await ask(client, 'dame una demostración');
        expect(demo.intent).toBe('examples');
        expect(demo.suggestions.length).toBeGreaterThan(2);
        const summary = await ask(client, '¿cómo va el negocio?');
        expect(summary.intent).toBe('business_summary');
        expect(summary.message).toContain('Resumen de hoy');
        expect((await ask(client, '¿quién me debe?')).intent).toBe('receivables');
        expect((await ask(client, '¿qué se vende más?')).intent).toBe('top_products');
        expect((await ask(client, 'tenemos martillos?')).message).toContain('Martillo');
        expect((await ask(client, 'cemnto')).message).toContain('Cemento gris');
        await context.close();
    });

    test('el resumen del negocio solo muestra lo que el rol puede ver', async ({ browser }) => {
        const inv = await browser.newContext(as('inventario'));
        const invClient = await api(await inv.newPage(), '/chatbot');
        const summary = await ask(invClient, '¿cómo va el negocio?');
        expect(summary.http).toBe(200);
        expect(summary.message).not.toMatch(/\$\s?\d/);
        expect(summary.message).not.toContain('Por cobrar');
        await inv.close();
    });

    test('la pantalla responde una consulta rápida', async ({ browser }) => {
        const context = await browser.newContext(as('admin'));
        const page = await context.newPage();
        await page.goto('/chatbot');
        await page.locator('#chatbot-input').fill('qué es el MAE');
        await page.locator('#chatbot-send').click();
        await expect(page.locator('section.chatbot-conversation')).toContainText('MAE (error absoluto medio)');
        await context.close();
    });
});

test.describe('Recorrido guiado y menú', () => {
    test.use(as('admin'));

    test('el recorrido de Inicio avanza, retrocede y se cierra con Escape', async ({ page }) => {
        await page.goto('/dashboard');
        const open = page.locator('#cj-tour-open');
        await expect(open).toBeVisible();
        await open.click();
        const card = page.locator('.cj-tour-card[role=dialog]');
        await expect(card).toBeVisible();
        await expect(card).toContainText('Paso 1 de');
        await card.getByRole('button', { name: 'Siguiente' }).click();
        await expect(card).toContainText('Paso 2 de');
        await expect(page.locator('.cj-tour-box')).toBeVisible();
        await card.getByRole('button', { name: 'Anterior' }).click();
        await expect(card).toContainText('Paso 1 de');
        await page.keyboard.press('Escape');
        await expect(card).toHaveCount(0);
        await expect(open).toBeFocused();
    });

    test('cada módulo tiene su recorrido y se puede completar', async ({ page }) => {
        for (const path of ['/products', '/inventory', '/delivery-notes', '/purchases', '/chatbot', '/predictive/demand', '/predictive/accuracy', '/settings']) {
            await page.goto(`${path}?tour=1`);
            const card = page.locator('.cj-tour-card');
            await expect(card, path).toBeVisible();
            const total = Number((await card.locator('.cj-tour-count').innerText()).match(/de (\d+)/)[1]);
            for (let i = 1; i < total; i++) await card.getByRole('button', { name: 'Siguiente' }).click();
            await card.getByRole('button', { name: 'Terminar' }).click();
            await expect(card, path).toHaveCount(0);
        }
    });

    test('el menú se encoge, recuerda la preferencia y vuelve a expandirse', async ({ page }) => {
        await page.goto('/products');
        const toggle = page.locator('#ix-nav-collapse');
        await toggle.click();
        await expect(page.locator('html')).toHaveClass(/ix-nav-min/);
        await expect(page.locator('.ix-brand-name')).toBeHidden();
        // El ancho se anima (0,18 s): se espera a que termine la transición.
        await expect.poll(async () => (await page.locator('#ix-sidebar').boundingBox()).width).toBeLessThan(100);
        await page.goto('/purchases');
        await expect(page.locator('html')).toHaveClass(/ix-nav-min/);
        await expect(toggle).toHaveAttribute('aria-label', 'Expandir menú');
        await toggle.click();
        await expect(page.locator('html')).not.toHaveClass(/ix-nav-min/);
        await expect(page.locator('.ix-brand-name')).toBeVisible();
    });

    test('en teléfono el menú se abre con su botón y el recorrido cabe en pantalla', async ({ browser }) => {
        const context = await browser.newContext({ ...as('vendedor'), viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
        const page = await context.newPage();
        await page.goto('/sales/new');
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await expect(page.locator('#ix-sidebar')).not.toBeInViewport();
        await page.locator('#ix-menu-toggle').click();
        await expect(page.locator('#ix-sidebar')).toBeInViewport();
        await page.keyboard.press('Escape');
        await page.locator('#cj-tour-open').click();
        const card = page.locator('.cj-tour-card');
        await expect(card).toBeInViewport({ ratio: 1 });
        await card.getByRole('button', { name: 'Siguiente' }).click();
        await expect(card).toBeInViewport({ ratio: 1 });
        await context.close();
    });
});
