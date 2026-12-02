import 'package:flutter_test/flutter_test.dart';
import 'package:wms/warehouse_map.dart';

import 'fixtures.dart';

void main() {
  final map = WarehouseMap.from(layout, stock);

  test('an aisle gives its elements, empty locations too, in the order of their codes', () {
    final found = map.search('a2-p1');
    expect(found.map((one) => one.element.code), ['A2P1R1', 'A2P1R2']);
    expect(found.first.spots.map((one) => one.code), ['A2P1R1N1', 'A2P1R1N2']);
    expect(map.held('R1N2'), isEmpty);
  });

  test('an element gives its levels, a level only itself, nothing when no code starts so', () {
    expect(map.search('A2P1R2').single.spots.length, 2);
    expect(map.search('A2P1R2N2').single.spots.single.code, 'A2P1R2N2');
    expect(map.search('B9'), isEmpty);
  });

  test('where a product is, the same lot first', () {
    expect(map.holding('NUT-GALL-40', lot: 'L-CI-01').map((one) => one.code), ['A2P1R2N2', 'A2P1R1N1']);
    expect(map.holding('NUT-CERD-40'), isEmpty);
  });

  test('a walk starts at the loading door and goes each time to the nearest', () {
    final stops = map.route([map.elements[0], map.elements[1], map.elements[2]]);
    expect(stops.map((one) => one.code), ['A2P1R1', 'A2P1R2', 'A2E1']);
    expect(map.start, const Offset(2, 0));
  });

  test('a tap on the plan finds the element under it', () {
    expect(map.elementAt(const Offset(12, 2.5))?.code, 'A2P1R2');
    expect(map.elementAt(const Offset(1, 8)), isNull);
  });

  test('a product by its code or name, and its locations element by element', () {
    expect(map.products.map((one) => one.sku), ['NUT-GALL-40']);
    expect(map.findProducts('nut-gall-40').single.sku, 'NUT-GALL-40');
    expect(map.findProducts('balance').single.sku, 'NUT-GALL-40');
    expect(map.findProducts('cerdo'), isEmpty);
    expect(map.holdingGroups(['NUT-GALL-40']).map((one) => one.element.code), ['A2P1R1', 'A2P1R2']);
    expect(map.unitsOf('NUT-GALL-40'), 15);
  });

  test('every product that matches, without minding case or accents, narrowing as it is written', () {
    Map<String, dynamic> held(String label, String code, String sku, String name) => {
          'label_id': label, 'code': code, 'element_id': 0, 'level': 1, 'used_volume_pct': 10,
          'items': [{'sku': sku, 'name': name, 'supplier': 'UNI01', 'lot': null, 'expiry_date': null, 'quantity': 4}],
        };
    final soaps = WarehouseMap.from(layout, [
      held('R1N1', 'A2P1R1N1', 'DV-90', 'JABÓN DOVE 90G'),
      held('R2N2', 'A2P1R2N2', 'DV-SH', 'Shampoo Dove'),
    ]);
    expect(soaps.findProducts('dove').map((one) => one.sku), ['DV-90', 'DV-SH']);
    expect(soaps.findProducts('jabon').single.sku, 'DV-90');
    expect(soaps.findProducts('Jabón dove 9').single.sku, 'DV-90');
    expect(soaps.holdingGroups(['DV-90', 'DV-SH']).map((one) => one.element.code), ['A2P1R1', 'A2P1R2']);
  });

  test('each location keeps its light and an element shows the worst of its levels', () {
    final lit = WarehouseMap.from(layout, [
      {...stock[0], 'expiry_light': 'GREEN'},
      {...stock[1], 'expiry_light': 'RED'},
    ], ranges: const ExpiryRanges(90, 30));
    PlanElement element(String code) => lit.elements.firstWhere((one) => one.code == code);
    expect(lit.light('R1N1'), ExpiryLight.green);
    expect(lit.elementLight(element('A2P1R1')), ExpiryLight.green);
    expect(lit.elementLight(element('A2P1R2')), ExpiryLight.red);
    expect(lit.elementLight(element('A2E1')), isNull);
    expect(lit.ranges?.greenDays, 90);
    expect(map.light('R1N1'), isNull);
  });

  test('the days to an expiry give its light as the WMS gives it to a location', () {
    const ranges = ExpiryRanges(90, 30);
    final today = DateTime(2026, 12, 2, 23, 30);
    expect(ExpiryRanges.daysLeft('2026-12-12', today), 10);
    expect(ExpiryRanges.daysLeft('2026-11-30', today), -2);
    expect(ExpiryRanges.daysLeft('no es fecha', today), isNull);
    expect(ranges.lightOf(-2), ExpiryLight.red);
    expect(ranges.lightOf(30), ExpiryLight.red);
    expect(ranges.lightOf(31), ExpiryLight.yellow);
    expect(ranges.lightOf(90), ExpiryLight.yellow);
    expect(ranges.lightOf(91), ExpiryLight.green);
  });
}

