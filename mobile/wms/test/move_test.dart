import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wms/api.dart';
import 'package:wms/brand.dart';
import 'package:wms/map_source.dart';
import 'package:wms/screens/move_screen.dart';
import 'package:wms/widgets/plan_view.dart';

import 'fixtures.dart';

const warehouse = Warehouse(7, 'A2', 'Los Pinos', 'Alimentos', true, facilityId: 1);

final suggestion = {
  'kind': 'CONSOLIDATE', 'sku': 'NUT-GALL-40', 'name': 'Balanceado', 'supplier': 'PROANI', 'lot': 'L-CI-01',
  'expiry_date': null, 'quantity': 5, 'from_label': 'R2N2', 'from_code': 'A2P1R2N2', 'to_label': 'R1N2',
  'to_code': 'A2P1R1N2',
};

/// The WMS of the tests: the warehouse, a forklift, one suggestion; each
/// move or swap is kept to look at.
MockClient wms(List<http.Request> sent) => MockClient((request) async {
      final path = request.url.path;
      if (request.method == 'POST') {
        sent.add(request);
        return json({'items': [], 'trips': path.endsWith('/swap') ? null : 2});
      }
      if (path.endsWith('/layout')) return json(layout);
      if (path.endsWith('/stock')) {
        return json({'warehouse_id': 7, 'locations': stock, 'expiry_ranges': {'green_days': 90, 'red_days': 30}});
      }
      if (path.endsWith('/vehicles')) {
        return json({'items': [
          {'vehicle_id': 4, 'facility_id': 1, 'name': 'Montacargas', 'capacity_kg': 1000,
           'created_by': 'x', 'created_at': '2026-12-01T10:00:00Z'}
        ]});
      }
      return json({'warehouse_id': 7, 'items': [suggestion]});
    });

Future<void> open(WidgetTester tester) async {
  tester.view.physicalSize = const Size(480, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  // The app's own theme: its buttons take the whole width unless told not to.
  await tester.pumpWidget(MaterialApp(
      theme: Brand.vender.theme(),
      home: Scaffold(body: MoveScreen(source: MapSource(warehouse), onBack: () {}, onSignOut: () {}))));
  await tester.pumpAndSettle();
}

/// Taps a point of the plan given in metres.
Future<void> tapPlan(WidgetTester tester, Offset metres) async {
  final plan = tester.getRect(find.byType(PlanView).first);
  await tester.tapAt(plan.topLeft + metres * (plan.width / 20));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('a suggestion is made as the WMS proposed it, with the vehicle chosen', (tester) async {
    final sent = <http.Request>[];
    WmsApi.client = wms(sent);
    await open(tester);
    expect(find.text('Juntar el mismo lote'), findsOneWidget);

    await tester.tap(find.text('Aplicar'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButtonFormField<Vehicle?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Montacargas (1000 kg)').last);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Mover'));
    await tester.pumpAndSettle();

    expect(jsonDecode(sent.single.body), {
      'from_label': 'R2N2', 'to_label': 'R1N2', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01', 'quantity': 5,
      'vehicle_id': 4,
    });
    expect(find.text('5 u. de NUT-GALL-40 movidas a A2P1R1N2: 2 viajes.'), findsOneWidget);
  });

  testWidgets('part of a level moves to a label read, and a whole level is exchanged on the plan', (tester) async {
    final sent = <http.Request>[];
    WmsApi.client = wms(sent);
    await open(tester);

    await tapPlan(tester, const Offset(4, 2.5));
    await tester.tap(find.widgetWithText(FilledButton, 'Mover').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'S1');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Unidades a mover'), '4');
    await tester.tap(find.widgetWithText(FilledButton, 'Mover'));
    await tester.pumpAndSettle();
    expect(jsonDecode(sent.last.body), {
      'from_label': 'R1N1', 'to_label': 'S1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-02', 'quantity': 4,
      'vehicle_id': null,
    });

    await tapPlan(tester, const Offset(4, 2.5));
    await tester.tap(find.text('Intercambiar'));
    await tester.pumpAndSettle();
    await tapPlan(tester, const Offset(12, 2.5));
    await tester.tap(find.widgetWithText(FilledButton, 'Aquí').last);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Intercambiar'));
    await tester.pumpAndSettle();
    expect(sent.last.url.path, endsWith('/movements/swap'));
    expect(jsonDecode(sent.last.body), {'first_label': 'R1N1', 'second_label': 'R2N2', 'vehicle_id': null});
    expect(find.text('A2P1R1N1 y A2P1R2N2 intercambiados.'), findsOneWidget);
  });

  testWidgets('beside a product its button leaves the text its width', (tester) async {
    WmsApi.client = wms([]);
    await open(tester);
    await tapPlan(tester, const Offset(4, 2.5));

    final sku = tester.getSize(find.textContaining('NUT-GALL-40', findRichText: true).first);
    final button = tester.getSize(find.widgetWithText(FilledButton, 'Mover').first);
    expect(button.width, lessThan(200));
    expect(sku.width, greaterThan(button.width));
  });

  testWidgets('the plan to move from is seen by expiry too', (tester) async {
    WmsApi.client = wms([]);
    await open(tester);
    expect(find.text('Vencimientos'), findsOneWidget);
    await tester.tap(find.text('Vencimientos'));
    await tester.pumpAndSettle();
    expect(find.textContaining('o menos, o vencido'), findsOneWidget);
  });
}

