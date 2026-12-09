"""Membrete de los documentos generados: logo, nombre y RIF de la empresa.

Los datos salen de Configuración > General (nombre, RIF y logo subido); si no hay logo propio
se usa el logo oficial. El RIF solo aparece cuando está configurado: nunca se inventa.
PDF y Excel comparten este membrete; el CSV se conserva como dato puro para poder reimportarlo.
"""
from datetime import datetime
from io import BytesIO
from pathlib import Path

from flask import current_app
from PIL import Image

from app.services import company_logo_service, settings_service
from app.services.inventory_service import COMMERCIAL_ZONE

BLUE = (21, 112, 239)
INK = (16, 24, 50)
MUTED = (101, 113, 141)
RULE = (216, 226, 240)


def company() -> dict:
    """Nombre, RIF (puede ser vacío) y logo como imagen RGB lista para PDF/Excel (o None)."""
    return {"name": settings_service.get(settings_service.COMPANY_NAME),
            "tax_id": settings_service.get(settings_service.COMPANY_TAX_ID),
            "logo": _logo_image()}


def _logo_image():
    path = company_logo_service.get_company_logo_path()
    if path is None:
        path = Path(current_app.static_folder) / "img" / "logo_oficial_el_conejo.png"
    if not path.is_file():
        return None
    with Image.open(path) as source:
        image = source.convert("RGBA")
    # El PDF no admite transparencia en todas las variantes: se aplana sobre blanco.
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    flat.thumbnail((360, 360))
    return flat


def _text(value) -> str:
    return str(value or "").encode("cp1252", errors="replace").decode("cp1252")


def pdf_letterhead(pdf, brand: dict, *, subtitle: str = "Sistema de Inventario") -> None:
    """Membrete: logo en la esquina superior izquierda, debajo el nombre y el RIF; deja el cursor debajo."""
    top, left = pdf.t_margin, pdf.l_margin
    right = pdf.w - pdf.r_margin
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*MUTED)
    pdf.set_xy(right - 70, top)
    pdf.cell(70, 5, _text(f"Generado: {datetime.now(COMMERCIAL_ZONE):%d/%m/%Y %H:%M}"), align="R")
    y = top
    if brand["logo"] is not None:
        pdf.image(brand["logo"], x=left, y=top, h=14)
        y = top + 15
    pdf.set_xy(left, y)
    pdf.set_text_color(*INK)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(right - left, 5, _text(brand["name"]))
    pdf.set_xy(left, y + 5)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(right - left, 4.5, _text(f"RIF: {brand['tax_id']}" if brand["tax_id"] else subtitle))
    rule = y + 11
    pdf.set_draw_color(*BLUE)
    pdf.set_line_width(0.6)
    pdf.line(left, rule, right, rule)
    pdf.set_line_width(0.2)
    pdf.set_text_color(*INK)
    pdf.set_xy(left, rule + 4)


def xlsx_letterhead(sheet, brand: dict, title: str, width: int) -> int:
    """Bloque superior de la hoja: logo arriba a la izquierda; debajo empresa, RIF, título y fecha.

    Devuelve la fila del encabezado de la tabla."""
    from openpyxl.drawing.image import Image as SheetImage
    from openpyxl.styles import Font

    row = 1
    if brand["logo"] is not None:
        buffer = BytesIO()
        logo = brand["logo"].copy()
        logo.thumbnail((64, 64))
        logo.save(buffer, "PNG")
        buffer.seek(0)
        sheet.add_image(SheetImage(buffer), "A1")
        for number in (1, 2, 3):  # 3 filas de 18 pt (~72 px) dejan el logo completo antes del texto
            sheet.row_dimensions[number].height = 18
        row = 4
    lines = [(brand["name"], Font(bold=True, size=14, color="101832")),
             (f"RIF: {brand['tax_id']}" if brand["tax_id"] else "Sistema de Inventario", Font(size=10, color="65718D")),
             (title, Font(bold=True, size=12, color="1570EF")),
             (f"Generado: {datetime.now(COMMERCIAL_ZONE):%d/%m/%Y %H:%M}", Font(size=9, color="65718D"))]
    for offset, (value, font) in enumerate(lines):
        cell = sheet.cell(row + offset, 1, value)
        cell.font = font
        cell.data_type = "s"
    return row + len(lines) + 1
