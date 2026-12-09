# Demo para la defensa

> Camino recomendado: el arranque con Docker (`iniciar_defensa.ps1` / `iniciar_defensa.sh`), descrito
> en el README principal. Esta demo es la alternativa sin Docker.

Levanta el sistema completo con **datos ficticios** en una base SQLite temporal. No lee `.env`
ni toca MySQL/MariaDB. Cada arranque crea la base de nuevo y la borra al cerrar.

## Arrancar

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python demo/servidor_demo.py
```

Tarda unos **15 minutos**: unos 3 minutos crean los datos y el resto calcula
los pronósticos (también el detalle de cada producto) (ARIMA, Random Forest y métodos base con backtest). Cuando la consola dice
`Demo lista en http://127.0.0.1:5000`, abra esa dirección. Arránquela antes de la defensa y
deje la ventana abierta. Para cerrar: `Ctrl + C`.

## Usuarios

La consola los imprime al final con sus contraseñas.

| Rol | Usuario | Para mostrar |
|---|---|---|
| Administrador | `arivas` | Aprobaciones, configuración, todo el sistema |
| Inventario | `lmendoza` | Movimientos, pronóstico, reabastecimiento, recepción |
| Asistente | `cperez` | Propuestas, cotización y orden de compra |
| Vendedor | `jherrera` | Ventas con cobro y factura, cotizaciones, pedidos, notas de entrega y clientes |
| Soporte técnico | `psalas` | Seguridad y respaldos |

## Qué trae

- 15 productos en 4 categorías, con imagen ilustrativa, 3 proveedores y 4 clientes.
- Histórico 2025 importado por el flujo real (lote confirmado en Importación histórica).
- Notas de entrega diarias de enero a ayer de 2026 y entradas de reposición.
- Compras en todos sus estados: una recibida, una aprobada esperando mercancía, un borrador
  pendiente de aprobación y una solicitud abierta.
- Pronósticos ya calculados al abrir: productos en riesgo, sugerencias de reposición y precisión.

Todo es ficticio. Las cifras de la evaluación de la tesis (Capítulo IV) vienen de su propio
cierre experimental, no de esta demo.
