'''
    The labels of the locations.

    What they protect: a warehouse's labels are those of every location, of
    some elements or of an aisle, by code, each with its aisle's name; a
    choice that matches nothing is refused; each format fills its pages (one
    thermal label or one sign per page, fourteen on an A4 sheet); the PDF is
    stored through FILES with the caller's token.
'''
import re

import pytest

from core.exceptions import InvalidInputError
from schemas.wms_layout import LabelFormat, LabelsIn, LayoutError
from services import wms_labels, wms_layout
from tests.layout_fixtures import CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_placement import _warehouse


def _pages(pdf: bytes) -> int:
    return len(re.findall(rb'/Type\s*/Page\b', pdf))


def test_the_labels_are_chosen_by_element_or_aisle(db):
    '''Six levels of two racks; one rack gives three; an aisle, with its note; another, nothing.'''
    warehouse_id, elements = _warehouse(db)
    layout = wms_layout.get_layout(db, CLIENT, warehouse_id)
    every = wms_labels.labels_of(layout, LabelsIn(label_format = LabelFormat.SHEET))
    assert [one.code for one in every] == sorted(spot.code for element in elements
                                                 for spot in element.locations)
    assert len(every) == 6 and every[0].label_id == elements[0].locations[0].label_id
    one_rack = wms_labels.labels_of(layout, LabelsIn(label_format = LabelFormat.THERMAL,
                                                     element_ids = [elements[1].element_id]))
    assert [one.code for one in one_rack] == [spot.code for spot in elements[1].locations]
    aisle = wms_labels.labels_of(layout, LabelsIn(label_format = LabelFormat.SIGN,
                                                  aisle_id = elements[0].aisle_id,
                                                  note = 'Para venta'))
    assert len(aisle) == 6 and aisle[0].caption.endswith('Para venta')
    with pytest.raises(InvalidInputError) as nothing:
        wms_labels.labels_of(layout, LabelsIn(label_format = LabelFormat.SIGN,
                                              aisle_id = elements[0].aisle_id + 99))
    assert nothing.value.detail == LayoutError.NOTHING_TO_LABEL.value


def test_each_format_fills_its_pages_and_the_pdf_goes_through_files(
    db,
    monkeypatch
):
    '''Fifteen labels: fifteen thermal pages, two A4 sheets, fifteen signs; stored with a token.'''
    labels = [wms_labels.Label(code = f'A1P1R{number}N1', label_id = f'id-{number}',
                               caption = 'Pasillo de galletas')
              for number in range(1, 16)]
    assert _pages(wms_labels.labels_pdf(labels, LabelFormat.THERMAL)) == 15
    assert _pages(wms_labels.labels_pdf(labels, LabelFormat.SHEET)) == 2
    assert _pages(wms_labels.labels_pdf(labels, LabelFormat.SIGN)) == 15
    # A separator Code 39 cannot write is left out of the barcode only.
    assert wms_labels.labels_pdf([wms_labels.Label('A1_P1_R1_N1', 'id', None)],
                                 LabelFormat.THERMAL).startswith(b'%PDF')

    warehouse_id, _ = _warehouse(db)
    stored = []
    monkeypatch.setattr(wms_labels, 'store_file',
                        lambda key, data, token: stored.append((key, data[:4], token)) or key)
    printed = wms_labels.print_labels(db, CLIENT, (warehouse_id, LabelsIn(
        label_format = LabelFormat.SHEET)), 'Bearer token')
    assert printed.labels == 6 and printed.file_key.startswith('wms/labels/A1_sheet_')
    assert stored == [(printed.file_key, b'%PDF', 'Bearer token')]
