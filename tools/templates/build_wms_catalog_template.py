'''
    Builds the template of the WMS catalog of products.

    It is generated **from the contract** and not by hand: `CATALOG_COLUMNS`
    in the WMS's `schemas/wms_inbound.py` is the single definition of which
    columns exist and in what order, and the words the client may write under
    the Sí/No columns come from the same module the reader uses. A template
    written apart diverges from the reader the day a column is added.

    One row per presentation, the product's data on its first row; a
    withdrawal is one row with the code and «No» under «Activo». The code
    columns are text, so Excel never turns a barcode into 7,77E+12.

        python -m tools.templates.build_wms_catalog_template
        python -m tools.templates.build_wms_catalog_template --out /ruta/plantilla.xlsx
'''
import argparse
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.worksheet.datavalidation import DataValidation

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
_GUIDE: dict[str, tuple[str, str, str]] = {
    'sku': ('Sí', 'Texto', 'El código del producto en tu sistema; se repite en cada presentación'),
    'description': ('Sí, en la primera fila del producto', 'Texto', 'El nombre del producto'),
    'category': ('No', 'Texto', 'Para agrupar en las pantallas'),
    'brand': ('No', 'Texto', 'Para agrupar en las pantallas'),
    'tracks_lot': ('Sí, en la primera fila del producto', 'Lista',
                   'Sí / No. Con Sí, cada ingreso exige el lote'),
    'tracks_expiry': ('Sí, en la primera fila del producto', 'Lista',
                      'Sí / No. Con Sí, cada lote nuevo exige su vencimiento'),
    'active': ('No', 'Lista', 'No da de baja el producto: basta el código. Vacío o Sí: activo'),
    'unit': ('Sí, una por fila', 'Texto', 'UNIDAD, PAQUETE, CAJA, SACO, PALET…'),
    'factor': ('Sí', 'Número', 'Cuántas unidades base contiene; la base lleva 1'),
    'barcode': ('No', 'Texto', 'El código de barras de esa presentación'),
    'length_cm': ('Sí', 'Número, en centímetros', 'Medida exterior de la presentación'),
    'width_cm': ('Sí', 'Número, en centímetros', 'Medida exterior de la presentación'),
    'height_cm': ('Sí', 'Número, en centímetros', 'Medida exterior de la presentación'),
    'weight_kg': ('Sí', 'Número, en kilogramos', 'Peso bruto de la presentación'),
}

# Plausible rows, so the format is understood at a glance: a product in two
# presentations, one in a single one, and a withdrawal.
_SAMPLE_ROWS: list[dict[str, object]] = [
    {'sku': 'NUT-GALL-40', 'description': 'Alimento balanceado gallinas ponedoras 40 kg',
     'category': 'Avícola', 'brand': 'PROANI', 'tracks_lot': 'Sí', 'tracks_expiry': 'Sí',
     'unit': 'SACO', 'factor': 1, 'barcode': '7771234500012', 'length_cm': 80,
     'width_cm': 50, 'height_cm': 15, 'weight_kg': 40.2},
    {'sku': 'NUT-GALL-40', 'unit': 'PALET', 'factor': 40, 'length_cm': 120, 'width_cm': 100,
     'height_cm': 165, 'weight_kg': 1630},
    {'sku': 'SAL-MIN-25', 'description': 'Sal mineralizada 25 kg', 'category': 'Suplementos',
     'tracks_lot': 'No', 'tracks_expiry': 'No', 'unit': 'BOLSA', 'factor': 1,
     'length_cm': 60, 'width_cm': 40, 'height_cm': 12, 'weight_kg': 25.1},
    {'sku': 'OMO01', 'active': 'No'},
]

_YES_NO = '"Sí,No"'
_LISTS = ('tracks_lot', 'tracks_expiry', 'active')
_TEXT = ('sku', 'barcode')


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
        if column.field in _LISTS:
            choice = DataValidation(type = 'list', formula1 = _YES_NO, allow_blank = True)
            data.add_data_validation(choice)
            choice.add(cells)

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
