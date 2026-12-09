"""Generic read-only file builders shared by movement and category exports.

CSV/XLSX reuse the hardened product builders (BOM, formula-safe literals,
numeric cells). The PDF is a plain readable report, not a copy of the web UI.
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from app.services.exceptions import ValidationError
from app.services.product_export_service import MIMES, CatalogPDF, csv_file, pdf_text, xlsx_file

MAX_EXPORT_ROWS = 10_000
FORMATS = tuple(MIMES)

__all__ = ['FORMATS', 'MAX_EXPORT_ROWS', 'MIMES', 'csv_file', 'xlsx_file', 'pdf_report', 'validate_format', 'build']


def validate_format(format_name):
    if not isinstance(format_name, str) or format_name not in MIMES:
        raise ValidationError('Formato inválido. Seleccione xlsx, csv o pdf.')
    return format_name


def _pdf_value(value):
    if isinstance(value, datetime):
        return value.strftime('%d/%m/%Y %H:%M')
    if isinstance(value, Decimal):
        return f'{value:,.2f}'
    return ' '.join(pdf_text(value).split())


def pdf_report(title, lines, rows, columns):
    """Landscape A4: letterhead (CatalogPDF), title, metadata lines, then one table of real rows."""
    pdf = CatalogPDF(orientation='L', format='A4')
    pdf.core_fonts_encoding = 'cp1252'
    pdf.set_margins(10, 10, 10)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 9, pdf_text(title), new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', 9)
    for line in lines:
        pdf.multi_cell(0, 5, pdf_text(line), new_x='LMARGIN', new_y='NEXT')
    pdf.ln(2)
    _fast_table(pdf, columns, rows)
    return BytesIO(bytes(pdf.output()))


def _measure(pdf):
    """Ancho en mm con la tabla de la fuente core (cp1252): igual a get_string_width, sin su costo por llamada."""
    widths, size = pdf.current_font.cw, pdf.font_size / 1000
    return lambda text: sum(widths.get(char, 500) for char in text) * size


def _wrap(pdf, text, width, measure=None):
    """Líneas que caben en ``width`` mm: corte por palabras y, si una palabra no cabe, por caracteres."""
    measure = measure or pdf.get_string_width
    lines, line = [], ''
    for word in text.split(' '):
        candidate = f'{line} {word}' if line else word
        if measure(candidate) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        while measure(word) > width and len(word) > 1:
            cut = len(word)
            while cut > 1 and measure(word[:cut]) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    lines.append(line)
    return lines


def _fast_table(pdf, columns, rows, line_height=4, padding=1):
    """Tabla con bordes y encabezado repetido en cada página.

    Reemplaza ``pdf.table`` de fpdf2, que mide cada celda dos veces: con 3 500 movimientos tardaba ~35 s;
    este trazado arma las líneas una sola vez con los anchos de la fuente."""
    total = sum(width for _, _, width in columns)
    usable = pdf.w - pdf.l_margin - pdf.r_margin
    widths = [usable * width / total for _, _, width in columns]
    labels = [pdf_text(label) for _, label, _ in columns]

    def draw(cells, bold):
        pdf.set_font('Helvetica', 'B' if bold else '', 8)
        measure = _measure(pdf)
        wrapped = [_wrap(pdf, text, width - 2 * padding, measure) for text, width in zip(cells, widths)]
        height = max(len(lines) for lines in wrapped) * line_height + 2 * padding
        if pdf.get_y() + height > pdf.page_break_trigger:
            pdf.add_page()
            if not bold:
                draw(labels, True)
                pdf.set_font('Helvetica', '', 8)
        x, y = pdf.l_margin, pdf.get_y()
        if bold:
            pdf.set_fill_color(234, 242, 255)
        for lines, width in zip(wrapped, widths):
            pdf.rect(x, y, width, height, style='DF' if bold else 'D')
            for number, text in enumerate(lines):
                pdf.text(x + padding, y + padding + (number + 1) * line_height - 1, text)
            x += width
        pdf.set_xy(pdf.l_margin, y + height)

    pdf.set_draw_color(160, 170, 190)
    draw(labels, True)
    for data in rows:
        draw([_pdf_value(data[key]) for key, _, _ in columns], False)


def build(format_name, rows, columns, now, *, sheet, title, lines, stem):
    """Returns (bytes buffer, mimetype, filename) for a validated format."""
    if format_name == 'csv':
        output = csv_file(rows, columns, now)
    elif format_name == 'xlsx':
        output = xlsx_file(rows, columns, now, title=sheet)
    else:
        output = pdf_report(title, lines, rows, columns)
    return output, MIMES[format_name], f'{stem}_{now:%Y-%m-%d}.{format_name}'
