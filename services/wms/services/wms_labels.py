'''
    The labels of the locations (Rafael, 10-nov-2026): each carries its code
    in large letters, the code as a Code 39 barcode and a QR with the
    location's label id, which never changes when the element is moved and
    recoded. Three ways to print them: one per thermal label, several on an
    A4 sheet, or one per A3 page for a sign maker. The PDF is stored through
    FILES and the caller downloads it from there: a file does not cross the
    gateway.

    Nothing on a label is wording of the WMS: the code, the aisle's name as
    the client wrote it, and a short note the portal sends (whether the
    warehouse is for sale, Rafael, 19-nov-2026: «texto simple»). The page
    and label sizes are those of the paper.
'''
import io
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final

import segno
from fpdf import FPDF
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import store_file
from schemas.wms_layout import LabelFormat, LabelsIn, LabelsOut, LayoutError, LayoutOut
from services.wms_layout import get_layout


@dataclass(frozen = True)
class Sheet:
    '''
        How one format lays its labels out, in millimetres: the page, the
        label and how many go across and down, the font sizes of the code and
        of the aisle's name, in points, and the barcode's height.
    '''
    page: tuple[float, float]
    label: tuple[float, float]
    grid: tuple[int, int]
    origin: tuple[float, float]
    margin: float
    sizes: tuple[int, int]
    bar_height: float


# The thermal roll of 100 × 50 mm; an A4 sheet of 2 × 7 labels of 99.1 ×
# 38.1 mm, the common self-adhesive sheet; an A3 page across, one sign each.
SHEETS: Final[dict[LabelFormat, Sheet]] = {
    LabelFormat.THERMAL: Sheet(page = (100, 50), label = (100, 50), grid = (1, 1),
                               origin = (0, 0), margin = 3, sizes = (26, 9),
                               bar_height = 14),
    LabelFormat.SHEET: Sheet(page = (210, 297), label = (99.1, 38.1), grid = (2, 7),
                             origin = (4.65, 15.15), margin = 2.5, sizes = (20, 7),
                             bar_height = 10),
    LabelFormat.SIGN: Sheet(page = (420, 297), label = (420, 297), grid = (1, 1),
                            origin = (0, 0), margin = 15, sizes = (150, 40),
                            bar_height = 60),
}
FONT: Final[str] = 'Helvetica'
# A point is 1/72 inch: what a font size takes on paper, in millimetres.
MM_PER_POINT: Final[float] = 25.4 / 72
# Code 39 draws each character as 16 narrow modules, its wide bar being three.
CODE39_MODULES: Final[int] = 16
QR_SCALE: Final[int] = 10
# What Code 39 can write; a separator outside it (the underscore) is left out
# of the barcode, and the code stays readable without it.
CODE39_CHARS: Final[frozenset[str]] = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-. $/+%')


@dataclass(frozen = True)
class Label:
    '''
        What one label shows: the location's code, its label id and the line
        under the code: the name of its aisle and the note, if any.
    '''
    code: str
    label_id: str
    caption: str | None


def latin1(text: str) -> str:
    '''
        The text in the PDF's core font, which covers Latin-1 only; a
        character without a Latin-1 form becomes '?'.

        Args:
            text (str): The text.
    '''
    return text.encode('latin-1', 'replace').decode('latin-1')


def labels_of(
    layout: LayoutOut,
    data: LabelsIn
) -> list[Label]:
    '''
        The locations to label, by code: of the elements asked for, of the
        aisle asked for, or every one.

        Args:
            layout (LayoutOut): The warehouse's inside.
            data (LabelsIn): Which ones.

        Raises:
            InvalidInputError: NOTHING_TO_LABEL, when none matches.
    '''
    names = {aisle.aisle_id: aisle.name for aisle in layout.aisles}
    wanted = [element for element in layout.elements
              if (data.element_ids is None or element.element_id in data.element_ids)
              and (data.aisle_id is None or element.aisle_id == data.aisle_id)]
    labels = sorted((Label(code = spot.code, label_id = spot.label_id,
                           caption = ' · '.join(part for part in (names.get(element.aisle_id),
                                                                 data.note) if part) or None)
                     for element in wanted for spot in element.locations),
                    key = lambda one: one.code)
    if not labels:
        raise InvalidInputError(detail = LayoutError.NOTHING_TO_LABEL.value)
    return labels


def _qr_png(label_id: str) -> io.BytesIO:
    '''
        The QR of a label id, as a PNG.

        Args:
            label_id (str): The location's label id.
    '''
    picture = io.BytesIO()
    segno.make(label_id, error = 'm').save(picture, kind = 'png', scale = QR_SCALE, border = 0)
    picture.seek(0)
    return picture


def _draw(
    pdf: FPDF,
    sheet: Sheet,
    corner: tuple[float, float],
    label: Label
) -> None:
    '''
        One label with its top-left corner there: the code across the top,
        the aisle's name and the note under it, the QR at the left and the barcode beside
        it.

        Args:
            pdf (FPDF): The document.
            sheet (Sheet): The format.
            corner (tuple[float, float]): Where the label starts.
            label (Label): What it shows.
    '''
    left, top = corner[0] + sheet.margin, corner[1] + sheet.margin
    width = sheet.label[0] - 2 * sheet.margin
    code_size, name_size = sheet.sizes
    code_height = code_size * MM_PER_POINT
    pdf.set_font(FONT, 'B', code_size)
    pdf.set_xy(left, top)
    pdf.cell(width, code_height, latin1(label.code), align = 'C')
    below = top + code_height
    if label.caption:
        pdf.set_font(FONT, '', name_size)
        pdf.set_xy(left, below)
        pdf.cell(width, name_size * MM_PER_POINT, latin1(label.caption), align = 'C')
    below += name_size * MM_PER_POINT + sheet.margin / 2
    side = corner[1] + sheet.label[1] - sheet.margin - below
    pdf.image(_qr_png(label.label_id), x = left, y = below, w = side, h = side)
    bars_left = left + side + sheet.margin
    bars_width = left + width - bars_left
    text = '*' + ''.join(char for char in label.code.upper() if char in CODE39_CHARS) + '*'
    pdf.code39(text, x = bars_left, y = below + (side - sheet.bar_height) / 2,
               w = bars_width * 3 / (CODE39_MODULES * len(text)), h = sheet.bar_height)


def labels_pdf(
    labels: list[Label],
    label_format: LabelFormat
) -> bytes:
    '''
        The PDF of the labels in a format, filling each page across and down.

        Args:
            labels (list[Label]): What each label shows.
            label_format (LabelFormat): How they are printed.

        Returns:
            bytes: The PDF.
    '''
    sheet = SHEETS[label_format]
    pdf = FPDF(orientation = 'L' if sheet.page[0] > sheet.page[1] else 'P', unit = 'mm',
               format = (min(sheet.page), max(sheet.page)))
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0)
    per_page = sheet.grid[0] * sheet.grid[1]
    for index, label in enumerate(labels):
        place = index % per_page
        if place == 0:
            pdf.add_page()
        column, row = place % sheet.grid[0], place // sheet.grid[0]
        _draw(pdf, sheet, (sheet.origin[0] + column * sheet.label[0],
                           sheet.origin[1] + row * sheet.label[1]), label)
    return bytes(pdf.output())


def print_labels(
    db: Session,
    client: str,
    target: tuple[int, LabelsIn],
    auth_token: str
) -> LabelsOut:
    '''
        The labels of a warehouse's locations, stored through FILES.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            target (tuple[int, LabelsIn]): The warehouse and which locations.
            auth_token (str): The caller's Authorization header, for FILES.

        Returns:
            LabelsOut: The stored PDF and how many labels it holds.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND.
            InvalidInputError: NOTHING_TO_LABEL.
    '''
    warehouse_id, data = target
    layout = get_layout(db, client, warehouse_id)
    labels = labels_of(layout, data)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    file_key = store_file(f'wms/labels/{layout.code}_{data.label_format.value.lower()}_{stamp}.pdf',
                          labels_pdf(labels, data.label_format), auth_token)
    message = (f'Printed {len(labels)} label(s) of warehouse {layout.code} '
               f'({data.label_format.value}).')
    logger.info(message)
    return LabelsOut(file_key = file_key, labels = len(labels))
