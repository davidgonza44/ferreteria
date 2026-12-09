/* Configuración › Integraciones: guardar, probar y borrar claves de cada proveedor. La página nunca recibe secretos. */
(() => {
    "use strict";
    const root = document.getElementById("st-integrations");
    if (!root) return;
    const toastEl = document.querySelector(".st-toast");
    let toastTimer;
    function toast(message, isError = false) {
        toastEl.textContent = message;
        toastEl.classList.toggle("is-error", isError);
        toastEl.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { toastEl.hidden = true; }, isError ? 6000 : 3500);
    }
    async function api(url, method, body) {
        const response = await fetch(url, {
            method, credentials: "same-origin",
            headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRFToken": root.dataset.csrf },
            body: body ? JSON.stringify(body) : undefined
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok && !data.result) {
            throw new Error(data.error || { 401: "Sesión expirada. Inicie sesión nuevamente.", 403: "No tiene permiso para esta acción." }[response.status] || `Error ${response.status}`);
        }
        return data;
    }

    function paint(card, item) {
        const status = card.querySelector("[data-int-status]");
        status.textContent = item.active ? "Activo" : (item.missing.length && (item.enabled || !item.has_switch) ? "Incompleto" : "Sin activar");
        status.classList.toggle("is-inactive", !item.active);
        const missing = card.querySelector("[data-int-missing]");
        missing.hidden = !item.missing.length;
        missing.querySelector("span").textContent = item.missing.join(", ");
        const form = card.querySelector(".st-int-form");
        Object.entries(item.fields).forEach(([name, field]) => {
            const input = form.elements[name];
            if (!input) return;
            if (input.type === "checkbox") input.checked = Boolean(field.value);
            else if (field.secret) { input.value = ""; input.placeholder = field.saved ? "Guardada: deje vacío para conservarla" : "Sin guardar"; }
            else input.value = field.value ?? "";
        });
        const result = card.querySelector("[data-int-result]");
        if (result) {
            result.textContent = item.last_test ? `${item.last_test.ok ? "Funciona" : "Falló"}: ${item.last_test.detail}` : "";
            result.classList.toggle("st-int-ok", Boolean(item.last_test && item.last_test.ok));
            result.classList.toggle("st-int-failed", Boolean(item.last_test && !item.last_test.ok));
        }
    }

    function payload(form) {
        const data = {};
        [...form.elements].forEach((input) => {
            if (!input.name) return;
            if (input.type === "checkbox") data[input.name] = input.checked;
            else if (input.type === "number") data[input.name] = input.value === "" ? "" : Number(input.value);
            else data[input.name] = input.value;
        });
        return data;
    }

    function showError(form, message) {
        const box = form.querySelector(".st-dialog-error");
        box.textContent = message || "";
        box.hidden = !message;
    }

    root.querySelectorAll(".st-int-card").forEach((card) => {
        const provider = card.dataset.provider;
        const form = card.querySelector(".st-int-form");
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            showError(form, "");
            const button = form.querySelector("[type=submit]");
            button.disabled = true;
            try {
                const data = await api(`/api/settings/integrations/${provider}`, "PUT", payload(form));
                paint(card, data.integration);
                toast(data.message);
            } catch (error) { showError(form, error.message); toast(error.message, true); }
            finally { button.disabled = false; }
        });
        card.querySelector("[data-int-clear]")?.addEventListener("click", async () => {
            showError(form, "");
            try {
                const data = await api(`/api/settings/integrations/${provider}/secret`, "DELETE");
                paint(card, data.integration);
                toast(data.message);
            } catch (error) { showError(form, error.message); toast(error.message, true); }
        });
        card.querySelector("[data-int-sandbox]")?.addEventListener("click", () => {
            // Buzón de prueba local (Mailpit) que levanta iniciar_defensa con --correo-prueba.
            Object.entries({ server: "correo-prueba", port: 1025, security: "none", username: "", sender: "avisos@elconejo.local",
                sender_name: "Ferretería El Conejo" }).forEach(([name, value]) => { form.elements[name].value = value; });
            toast("Datos del buzón de prueba listos: pulse Guardar. Los correos se ven en http://localhost:8025.");
        });
        const test = card.querySelector(".st-int-test");
        test?.addEventListener("submit", async (event) => {
            event.preventDefault();
            const button = test.querySelector("[type=submit]");
            const result = test.querySelector("[data-int-result]");
            button.disabled = true;
            result.textContent = "Enviando…";
            result.classList.remove("st-int-ok", "st-int-failed");
            try {
                const data = await api(`/api/settings/integrations/${provider}/test`, "POST", { to: test.elements.to.value });
                paint(card, data.integration);
                toast(data.result.ok ? "Prueba enviada." : "La prueba falló.", !data.result.ok);
            } catch (error) {
                result.textContent = error.message;
                result.classList.add("st-int-failed");
            } finally { button.disabled = false; }
        });
    });
})();
