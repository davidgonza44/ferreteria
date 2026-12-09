// Configuración › Integraciones y tiempos de acceso: el Administrador configura el correo desde la pantalla, lo prueba,
// lo activa y entonces el inicio de sesión ofrece el código por correo, que llega al buzón de las pruebas.
// Al final se deja todo como estaba para no cambiar lo que comprueban las demás pruebas.
import { test, expect, as, api } from '../support/fixtures.mjs';
import { USERS } from '../support/users.mjs';

const SECRET = 'Token-Secreto-De-Prueba-2026';
// Un contexto nuevo hereda la sesión configurada en test.use: estos abren uno sin sesión.
const ANONYMOUS = { storageState: { cookies: [], origins: [] } };

async function mailbox(request) {
    const response = await request.get('/__e2e/correos');
    expect(response.ok()).toBeTruthy();
    return response.json();
}

test.describe.serial('Integraciones', () => {
    test.use(as('admin'));

    test.afterAll(async ({ browser }) => {
        const context = await browser.newContext(as('admin'));
        const page = await context.newPage();
        const client = await api(page, '/settings?tab=integrations');
        await client.put('/api/settings/integrations/email', { enabled: false, server: '', sender: '' });
        await client.del('/api/settings/integrations/whatsapp/secret');
        await client.put('/api/settings/integrations/whatsapp', { phone_number_id: '' });
        await client.put('/api/settings', { 'security.passwordless_minutes': null, 'security.trusted_device_days': null });
        const email = (await client.get('/api/settings/integrations')).body.items.find((i) => i.provider === 'email');
        expect(email.active).toBe(false);
        await context.close();
    });

    test('el correo se configura, se prueba y se activa desde la pantalla', async ({ page }) => {
        const { smtp_port: port } = await mailbox(page.request);
        await page.goto('/settings?tab=integrations');
        const card = page.locator('.st-int-card[data-provider="email"]');
        await expect(card.locator('[data-int-status]')).toHaveText('Sin activar');
        // Activar sin datos se rechaza y dice qué falta.
        await card.locator('input[name="enabled"]').check();
        await card.getByRole('button', { name: 'Guardar' }).click();
        await expect(card.locator('.st-dialog-error')).toContainText('Servidor');
        await card.locator('input[name="enabled"]').uncheck();

        await card.locator('input[name="server"]').fill('127.0.0.1');
        await card.locator('input[name="port"]').fill(String(port));
        await card.locator('select[name="security"]').selectOption('none');
        await card.locator('input[name="sender"]').fill('avisos@elconejo.local');
        await card.getByRole('button', { name: 'Guardar' }).click();
        await expect(page.locator('.st-toast')).toBeVisible();
        await expect(card.locator('[data-int-missing]')).toBeHidden();

        const before = (await mailbox(page.request)).items.length;
        await card.locator('.st-int-test input[name="to"]').fill('jurado@example.com');
        await card.locator('.st-int-test').getByRole('button', { name: 'Probar' }).click();
        await expect(card.locator('[data-int-result]')).toContainText('Funciona');
        // El resultado se lee: texto verde sobre el fondo de la tarjeta, no un bloque del mismo color.
        expect(await card.locator('[data-int-result]').evaluate((e) => getComputedStyle(e).backgroundColor)).toBe('rgba(0, 0, 0, 0)');
        const after = (await mailbox(page.request)).items;
        expect(after.length).toBe(before + 1);
        expect(after.at(-1).to).toEqual(['jurado@example.com']);

        await card.locator('input[name="enabled"]').check();
        await card.getByRole('button', { name: 'Guardar' }).click();
        await expect(card.locator('[data-int-status]')).toHaveText('Activo');
        // Activar no cambia los datos de conexión: la última prueba sigue a la vista.
        await expect(card.locator('[data-int-result]')).toContainText('Funciona');
        await page.reload();
        await expect(card.locator('[data-int-status]')).toHaveText('Activo');
        await expect(card.locator('input[name="server"]')).toHaveValue('127.0.0.1');
    });

    test('con el correo activo, el código de acceso llega por correo y permite entrar', async ({ browser }) => {
        const context = await browser.newContext(ANONYMOUS);
        const page = await context.newPage();
        const before = (await mailbox(page.request)).items.length;
        await page.goto('/login');
        await expect(page.getByText('acceso sin contraseña')).toBeVisible();
        await expect(page.locator('a[href="/forgot-password"]')).toHaveCount(1);
        await page.locator('#pwl-email').fill(USERS.inventario.email);
        await page.locator('#pwl-request').click();
        await expect(page.locator('#pwl-info')).toBeVisible();
        // En el servidor de las pruebas no hay modo desarrollo: el código no se muestra en pantalla, solo llega por correo.
        await expect(page.locator('#pwl-token-box')).toBeHidden();
        await expect.poll(async () => (await mailbox(page.request)).items.length).toBe(before + 1);
        const mail = (await mailbox(page.request)).items.at(-1);
        expect(mail.to).toEqual([USERS.inventario.email]);
        expect(mail.subject).toContain('Su código de acceso');
        const code = mail.text.split('\n').map((line) => line.trim()).find((line) => /^[\w-]{30,}$/.test(line));
        expect(code).toBeTruthy();
        await page.locator('#pwl-token').fill(code);
        await page.locator('#pwl-verify').click();
        await expect(page).toHaveURL(/\/dashboard$/);
        await context.close();
    });

    test('un destino inválido o un servidor que no responde se informan sin apagar el servicio', async ({ page }) => {
        const client = await api(page, '/settings?tab=integrations');
        const invalid = await client.post('/api/settings/integrations/email/test', { to: 'no-es-un-correo' });
        expect(invalid.status).toBe(400);
        expect(invalid.body.error).toContain('correo');
        // Puerto cerrado: la prueba falla, lo dice y el correo sigue activo con sus datos.
        const { smtp_port: port } = await mailbox(page.request);
        expect((await client.put('/api/settings/integrations/email', { port: 9 })).status).toBe(200);
        const failed = await client.post('/api/settings/integrations/email/test', { to: 'jurado@example.com' });
        expect(failed.status).toBe(502);
        expect(failed.body.result.ok).toBe(false);
        expect(failed.body.integration.last_test.ok).toBe(false);
        expect((await client.put('/api/settings/integrations/email', { port })).status).toBe(200);
        expect((await client.get('/api/settings/integrations')).body.items.find((i) => i.provider === 'email').active).toBe(true);
    });

    test('las claves se guardan pero nunca vuelven a la página ni a la API', async ({ page }) => {
        await page.goto('/settings?tab=integrations');
        const card = page.locator('.st-int-card[data-provider="whatsapp"]');
        await card.locator('input[name="phone_number_id"]').fill('123456789012345');
        await card.locator('input[name="access_token"]').fill(SECRET);
        await card.getByRole('button', { name: 'Guardar' }).click();
        await expect(card.locator('input[name="access_token"]')).toHaveAttribute('placeholder', /Guardada/);
        await expect(card.locator('input[name="access_token"]')).toHaveValue('');
        await page.reload();
        expect(await page.content()).not.toContain(SECRET);
        const listing = await page.request.get('/api/settings/integrations');
        expect(listing.ok()).toBeTruthy();
        const text = await listing.text();
        expect(text).not.toContain(SECRET);
        expect(JSON.parse(text).items.find((item) => item.provider === 'whatsapp').fields.access_token.saved).toBe(true);

        await card.getByRole('button', { name: 'Borrar clave guardada' }).click();
        await expect(card.locator('input[name="access_token"]')).toHaveAttribute('placeholder', 'Sin guardar');
    });

    test('el recorrido de la pestaña explica el correo y cómo probarlo', async ({ page }) => {
        await page.goto('/settings?tab=integrations&tour=1');
        const card = page.locator('.cj-tour-card');
        await expect(card).toBeVisible();
        const total = Number((await card.locator('.cj-tour-count').innerText()).match(/de (\d+)/)[1]);
        const seen = [await card.innerText()];
        for (let i = 1; i < total; i++) {
            await card.getByRole('button', { name: 'Siguiente' }).click();
            seen.push(await card.innerText());
        }
        expect(seen.join('\n')).toContain('Correo electrónico');
        expect(seen.join('\n')).toContain('Envía un correo de prueba');
        await card.getByRole('button', { name: 'Terminar' }).click();
    });

    test('los tiempos de acceso se cambian en Seguridad y se ven en el inicio de sesión', async ({ page, browser }) => {
        await page.goto('/settings?tab=security');
        await page.locator('#st-edit-access').click();
        const form = page.locator('#st-access-form');
        await form.locator('input[name="security.passwordless_minutes"]').fill('12');
        await form.locator('input[name="security.trusted_device_days"]').fill('7');
        await form.getByRole('button', { name: 'Guardar tiempos' }).click();
        await expect(page.locator('#st-access-dialog')).toBeHidden();
        await expect(page.locator('[data-access="security.passwordless_minutes"]')).toHaveText('12 minutos');
        // Fuera de rango se rechaza con un mensaje claro.
        await page.locator('#st-edit-access').click();
        await form.locator('input[name="security.passwordless_minutes"]').fill('500');
        await form.getByRole('button', { name: 'Guardar tiempos' }).click();
        await expect(page.locator('#st-access-dialog .st-dialog-error')).toBeVisible();
        await page.locator('#st-access-dialog [data-dialog-close]').click();

        const context = await browser.newContext(ANONYMOUS);
        const anonymous = await context.newPage();
        await anonymous.goto('/login');
        await expect(anonymous.getByText('válido por 12 minutos')).toBeVisible();
        await expect(anonymous.getByText('durante 7 días')).toBeAttached();
        await context.close();
    });
});

test.describe('Integraciones: acceso por rol', () => {
    for (const role of ['inventario', 'asistente', 'vendedor', 'soporte_ti']) {
        test.describe(role, () => {
            test.use(as(role));
            test(`${role} no ve la pestaña ni la API`, async ({ page }) => {
                expect((await page.request.get('/api/settings/integrations')).status()).toBe(403);
                const response = await page.goto('/settings?tab=integrations');
                expect([403, 302, 200]).toContain(response.status());
                await expect(page.locator('#st-integrations')).toHaveCount(0);
            });
        });
    }
});
