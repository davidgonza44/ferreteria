/* Monto con su moneda, en formato venezolano: «USD 75,00», «Bs. 1.234,50».
   Solo presentación: no convierte ni infiere monedas. El llamador indica la moneda. */
(function () {
    "use strict";
    const LABELS = { USD: "USD", VES: "Bs." };
    const amountFormat = new Intl.NumberFormat("es-VE", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });
    window.formatMoney = function (value, currency) {
        if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return "—";
        const label = LABELS[currency] || currency || "Moneda no registrada";
        return `${label} ${amountFormat.format(Number(value))}`;
    };
})();
