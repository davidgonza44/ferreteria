"""Moneda de la venta en sales.currency, como en compras y notas de entrega.

La venta cobra el precio de venta del catálogo, que ya guarda su moneda; desde ahora la
venta registra esa moneda y no mezcla productos de monedas distintas. Las ventas
históricas toman la moneda solo cuando todos sus renglones apuntan a productos con una
misma moneda de venta registrada; si no, quedan en NULL («moneda no registrada»): no se
inventa ni se convierte nada.
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_sale_currency"
down_revision = "0014_product_service_flag"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("sales")}
    if "currency" not in columns:
        with op.batch_alter_table("sales") as batch:
            batch.add_column(sa.Column("currency", sa.String(8), nullable=True))
            batch.create_check_constraint(
                "ck_sales_currency", "currency IS NULL OR HEX(currency) IN ('555344','564553')")
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT sl.sale_id, MIN(p.sale_price_currency), MAX(p.sale_price_currency), "
        "SUM(CASE WHEN p.sale_price_currency IS NULL THEN 1 ELSE 0 END) "
        "FROM sale_lines sl JOIN products p ON p.id = sl.product_id "
        "JOIN sales s ON s.id = sl.sale_id WHERE s.currency IS NULL GROUP BY sl.sale_id")).all()
    for sale_id, low, high, missing in rows:
        if not missing and low == high and low in ("USD", "VES"):
            bind.execute(sa.text("UPDATE sales SET currency = :c WHERE id = :i"), {"c": low, "i": sale_id})


def downgrade():
    raise RuntimeError("La moneda registrada de las ventas se conserva; recupérela de un respaldo verificado.")
