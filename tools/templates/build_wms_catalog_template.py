'''
    Builds the template of the WMS catalog of products.

    It is generated **from the contract** and not by hand: `CATALOG_COLUMNS`
    in the WMS's `schemas/wms_inbound.py` is the single definition of which
    columns exist and in what order. A template written apart diverges from
    the reader the day a column is added.

    One row per product, the whole catalog every time: a product it no
    longer has is withdrawn. The code columns
    are text, so Excel never turns a barcode into 7,77E+12.

        python -m tools.templates.build_wms_catalog_template
        python -m tools.templates.build_wms_catalog_template --out /ruta/plantilla.xlsx
'''
import argparse
import sys
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[2]
WMS_PATH = ROOT / 'services' / 'wms'
sys.path.insert(0, str(WMS_PATH))

# pylint: disable=wrong-import-position
from schemas.wms_inbound import CATALOG_COLUMNS  # noqa: E402
# pylint: enable=wrong-import-position

# The portal offers it as a static file, like the financial analysis's.
DEFAULT_OUT = ROOT / 'portal' / 'wms' / 'plantillas' / 'plantilla_catalogo.xlsx'
# Rows that carry the drop-downs and the text format, below the header.
_FILLABLE_ROWS = 5000

# What each column asks for, in the client's words. Keyed by API field, so a
# column added to the contract without its explanation fails here, loudly.
_UNIT = 'Medida exterior de una unidad'
_PACK = 'Medida exterior del paquete; si se vende por unidad, la misma de la unidad'
_GUIDE: dict[str, tuple[str, str, str]] = {
    'vender_id': ('Sí', 'Número', 'El Id del producto en tu sistema'),
    'sku': ('Sí', 'Texto', 'El código del producto que llega en los ingresos y salidas'),
    'name': ('No', 'Texto', 'El nombre del producto, como lo verán las pantallas'),
    'supplier': ('Sí', 'Texto', 'El código del proveedor, ya enviado en la lista de proveedores'),
    'factor': ('Sí', 'Número entero', 'Cuántas unidades trae el paquete; 1 si se vende por unidad'),
    'barcode': ('No', 'Texto', 'El código de barras del producto'),
    'length_cm_uni': ('Sí', 'Número, en centímetros', _UNIT),
    'width_cm_uni': ('Sí', 'Número, en centímetros', _UNIT),
    'height_cm_uni': ('Sí', 'Número, en centímetros', _UNIT),
    'weight_kg_uni': ('Sí', 'Número, en kilogramos', 'Peso de una unidad; 0,3 son 300 g'),
    'length_cm_pack': ('Sí', 'Número, en centímetros', _PACK),
    'width_cm_pack': ('Sí', 'Número, en centímetros', _PACK),
    'height_cm_pack': ('Sí', 'Número, en centímetros', _PACK),
    'weight_kg_pack': ('Sí', 'Número, en kilogramos', 'Peso del paquete'),
    'stock_min_uni': ('No', 'Número, en unidades', 'El stock mínimo que debe haber'),
    'stock_max_uni': ('No', 'Número, en unidades', 'El stock máximo que debe haber'),
}

# Plausible rows, so the format is understood at a glance: a product sold in
# packages of 40 and one sold by the unit.
_SAMPLE_ROWS: list[dict[str, object]] = [
    {'vender_id': 1, 'sku': 'NUT-GALL-40', 'name': 'Galletas de avena 40 u.',
     'supplier': 'UNI01', 'factor': 40,
     'barcode': '7771234500012', 'length_cm_uni': 80, 'width_cm_uni': 50, 'height_cm_uni': 15,
     'weight_kg_uni': 40.2, 'length_cm_pack': 120, 'width_cm_pack': 100, 'height_cm_pack': 165,
     'weight_kg_pack': 1630, 'stock_min_uni': 100, 'stock_max_uni': 10000},
    {'vender_id': 2, 'sku': 'XYZ', 'supplier': 'NES01', 'factor': 1, 'length_cm_uni': 80,
     'width_cm_uni': 50, 'height_cm_uni': 15, 'weight_kg_uni': 40.2, 'length_cm_pack': 80,
     'width_cm_pack': 50, 'height_cm_pack': 15, 'weight_kg_pack': 40.2, 'stock_min_uni': 100,
     'stock_max_uni': 10000},
]

_TEXT = ('sku', 'name', 'supplier', 'barcode')


def build(path: Path) -> list[str]:
    '''
        Writes the template: the data sheet first, because that is the one
        the reader takes, and the instructions second.

        Args:
            path (Path): Where to write it.

        Returns:
            list[str]: The headers written, in order.
    '''
    workbook = Workbook()
    data = workbook.active
    data.title = 'Catálogo'
    headers = [column.header for column in CATALOG_COLUMNS]
    data.append(headers)
    for sample in _SAMPLE_ROWS:
        data.append([sample.get(column.field) for column in CATALOG_COLUMNS])

    for position, column in enumerate(CATALOG_COLUMNS, start = 1):
        letter = data.cell(row = 1, column = position).column_letter
        data.column_dimensions[letter].width = max(14, len(column.header) + 4)
        cells = f'{letter}2:{letter}{_FILLABLE_ROWS}'
        if column.field in _TEXT:
            for row in data[cells]:
                row[0].number_format = '@'

    guide = workbook.create_sheet('Instrucciones')
    guide.append(['Columna', 'Obligatoria', 'Formato', 'Qué va'])
    for column in CATALOG_COLUMNS:
        guide.append([column.header, *_GUIDE[column.field]])
    for letter, width in zip('ABCD', (22, 34, 24, 70)):
        guide.column_dimensions[letter].width = width

    path.parent.mkdir(parents = True, exist_ok = True)
    workbook.save(path)
    return headers


def main() -> int:
    '''
        Entry point.

        Returns:
            int: 0 on success.
    '''
    parser = argparse.ArgumentParser(
        description = 'Construye la plantilla del catálogo de productos del WMS.'
    )
    parser.add_argument('--out', type = Path, default = DEFAULT_OUT, help = 'Dónde escribirla.')
    args = parser.parse_args()
    headers = build(args.out)
    print(f'{len(headers)} columnas ({", ".join(headers)}) · '
          f'{args.out.stat().st_size:,} bytes → {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
