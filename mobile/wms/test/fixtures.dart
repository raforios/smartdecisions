import 'dart:convert';

import 'package:http/http.dart' as http;

http.Response json(Object body) =>
    http.Response(jsonEncode(body), 200, headers: {'content-type': 'application/json'});

Map<String, dynamic> _element(int id, String code, int? aisle, double x, List<String> labels) => {
      'element_id': id, 'element_type_id': 1, 'aisle_id': aisle, 'number': id, 'code': code,
      'pos_x_m': x, 'pos_y_m': 2.0, 'width_m': 4.0, 'length_m': 1.0, 'rotation_deg': 0, 'height_m': 2.0,
      'locations': [
        for (var level = 1; level <= labels.length; level++)
          {'level': level, 'code': '${code}N$level', 'label_id': labels[level - 1], 'height_m': 1.0,
           'capacity_pallets': null, 'capacity_weight_kg': null}
      ],
    };

/// A small warehouse: a 20 x 10 m room, a loading door at its first corner,
/// two racks of one aisle and a shelf apart.
final layout = {
  'warehouse_id': 7, 'code': 'A2',
  'plan': {'width_m': 20, 'length_m': 10,
           'outline': [{'x': 0, 'y': 0}, {'x': 20, 'y': 0}, {'x': 20, 'y': 10}, {'x': 0, 'y': 10}]},
  'aisles': [
    {'aisle_id': 1, 'number': 1, 'name': null, 'pos_x_m': 2, 'pos_y_m': 3.2, 'width_m': 12, 'length_m': 2,
     'bay_m': 4, 'rotation_deg': 0, 'priority': 1}
  ],
  'elements': [
    _element(3, 'A2E1', null, 16, ['S1']),
    _element(2, 'A2P1R2', 1, 10, ['R2N1', 'R2N2']),
    _element(1, 'A2P1R1', 1, 2, ['R1N1', 'R1N2']),
  ],
  'openings': [
    {'opening_id': 1, 'kind': 'LOADING_DOOR', 'name': null, 'wall': 1, 'offset_m': 0, 'width_m': 4,
     'height_m': 4, 'sill_m': null}
  ],
};

Map<String, dynamic> _held(String label, String code, String sku, String lot, double quantity) => {
      'label_id': label, 'code': code, 'element_id': 0, 'level': 1, 'used_volume_pct': 10,
      'items': [{'sku': sku, 'name': 'Balanceado', 'supplier': 'PROANI', 'lot': lot, 'expiry_date': null,
                 'quantity': quantity}],
    };

/// NUT-GALL-40 in two places: lot L-CI-02 in R1N1, lot L-CI-01 in R2N2.
final stock = [
  _held('R1N1', 'A2P1R1N1', 'NUT-GALL-40', 'L-CI-02', 10),
  _held('R2N2', 'A2P1R2N2', 'NUT-GALL-40', 'L-CI-01', 5),
];
