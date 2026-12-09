/* Solicitud manual de reposición: POST /api/replenishment-requests con sus mismas reglas. */
(() => {
  "use strict";
  const dialog = document.getElementById("sr-new-dialog");
  const opener = document.getElementById("sr-new-open");
  if (!dialog || !opener) return;
  const form = document.getElementById("sr-new-form");
  const product = document.getElementById("sr-new-product");
  const quantity = document.getElementById("sr-new-quantity");
  const notes = document.getElementById("sr-new-notes");
  const body = document.getElementById("sr-new-lines");
  const error = document.getElementById("sr-new-error");
  const submit = document.getElementById("sr-new-submit");
  const MAX_QUANTITY = 2147483647;
  let lines = new Map();
  let retryKey = "";
  let busy = false;

  function newKey() {
    const bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    return "sr-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function show(message) {
    error.textContent = message;
  }

  function render() {
    if (!body) return;
    body.replaceChildren();
    if (!lines.size) {
      const row = body.insertRow();
      row.dataset.empty = "";
      const cell = row.insertCell();
      cell.colSpan = 3;
      cell.textContent = "Aún no agregó productos.";
      return;
    }
    lines.forEach((line, id) => {
      const row = body.insertRow();
      row.insertCell().textContent = line.label;
      row.insertCell().textContent = String(line.quantity);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "po-btn";
      remove.textContent = "Quitar";
      remove.setAttribute("aria-label", `Quitar ${line.label}`);
      remove.addEventListener("click", () => {
        lines.delete(id);
        retryKey = newKey();
        render();
        product.focus();
      });
      row.insertCell().append(remove);
    });
  }

  // Entero positivo escrito tal cual: sin decimales, signos ni notación científica.
  function readQuantity() {
    const raw = quantity.value.trim();
    if (!/^\d+$/.test(raw)) return null;
    const value = Number(raw);
    return value >= 1 && value <= MAX_QUANTITY ? value : null;
  }

  function addLine() {
    if (!product.value) {
      show("Seleccione un producto.");
      product.focus();
      return false;
    }
    const value = readQuantity();
    if (value === null) {
      show("La cantidad debe ser un número entero mayor que 0.");
      quantity.focus();
      return false;
    }
    const label = product.selectedOptions[0].textContent.split(" · ")[0];
    // Un producto va una sola vez: agregarlo de nuevo reemplaza su cantidad.
    lines.set(product.value, { label, quantity: value });
    retryKey = newKey();
    product.value = "";
    quantity.value = "";
    show("");
    render();
    product.focus();
    return true;
  }

  function reset() {
    lines = new Map();
    retryKey = newKey();
    form.reset();
    show("");
    render();
  }

  async function send() {
    const items = Array.from(lines, ([id, line]) => ({ product_id: Number(id), quantity: line.quantity }));
    const payload = { items, idempotency_key: retryKey };
    const text = notes ? notes.value.trim() : "";
    if (text) payload.notes = text;
    const response = await fetch("/api/replenishment-requests", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRFToken": dialog.dataset.csrf },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) throw new Error("La sesión expiró. Inicie sesión y vuelva a intentarlo.");
    if (!response.ok) throw new Error(data.error || "No se pudo crear la solicitud. Intente de nuevo.");
    return data;
  }

  opener.addEventListener("click", () => {
    reset();
    dialog.showModal();
    if (product) product.focus();
  });
  dialog.querySelectorAll("[data-sr-close]").forEach((button) => {
    button.addEventListener("click", () => { if (!busy) dialog.close(); });
  });
  dialog.addEventListener("cancel", (event) => { if (busy) event.preventDefault(); });
  const add = document.getElementById("sr-new-add");
  if (add) add.addEventListener("click", addLine);
  if (quantity) {
    quantity.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        addLine();
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !product) return;
    // Lo elegido y aún sin agregar también se envía.
    if (product.value || quantity.value.trim()) {
      if (!addLine()) return;
    }
    if (!lines.size) {
      show("Agregue al menos un producto.");
      product.focus();
      return;
    }
    busy = true;
    submit.disabled = true;
    submit.textContent = "Creando…";
    form.setAttribute("aria-busy", "true");
    show("");
    try {
      const created = await send();
      const ref = dialog.dataset.ref ? "?ref=1" : "";
      window.location.assign(created.id ? `/purchases/requests/${created.id}${ref}` : window.location.href);
    } catch (err) {
      show(err.message);
      busy = false;
      submit.disabled = false;
      submit.textContent = "Crear solicitud";
      form.removeAttribute("aria-busy");
    }
  });
})();
