/* Paginación en el navegador para tablas cuyo contenido llega completo (historiales de respaldos y restauraciones).
   Uso: <table data-paginate="10">. Se recalcula sola cuando la tabla cambia (MutationObserver). */
(() => {
    "use strict";
    function setup(table) {
        const per = Number(table.dataset.paginate) || 10;
        const body = table.tBodies[0];
        if (!body) return;
        const pager = document.createElement("div");
        pager.className = "cj-pager";
        pager.innerHTML = '<button type="button" data-step="-1">‹ Anterior</button><span aria-live="polite"></span><button type="button" data-step="1">Siguiente ›</button>';
        (table.closest("[data-paginate-after]") || table.parentElement).after(pager);
        let page = 1;
        let busy = false;
        function paint() {
            busy = true;
            const rows = [...body.rows];
            const pages = Math.max(1, Math.ceil(rows.length / per));
            page = Math.min(Math.max(1, page), pages);
            rows.forEach((row, index) => { row.hidden = Math.floor(index / per) + 1 !== page; });
            pager.hidden = pages <= 1;
            pager.querySelector("span").textContent = `Página ${page} de ${pages} · ${rows.length} registros`;
            pager.querySelector('[data-step="-1"]').disabled = page <= 1;
            pager.querySelector('[data-step="1"]').disabled = page >= pages;
            queueMicrotask(() => { busy = false; });
        }
        pager.addEventListener("click", (event) => {
            const step = Number(event.target.closest("button")?.dataset.step);
            if (step) { page += step; paint(); }
        });
        new MutationObserver(() => { if (!busy) { page = 1; paint(); } }).observe(body, { childList: true });
        paint();
    }
    document.querySelectorAll("table[data-paginate]").forEach(setup);
})();
