import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wms/api.dart';
import 'package:wms/map_source.dart';
import 'package:wms/screens/order_screen.dart';
import 'package:wms/screens/search_screen.dart';
import 'package:wms/screens/walk_screen.dart';
import 'package:wms/screens/warehouse_screen.dart';

import 'fixtures.dart';

const warehouse = Warehouse(7, 'A2', 'Los Pinos', 'Alimentos', true);

const load = {
  'warehouse_id': 7, 'expected': 400, 'found': 0, 'taken_out': 0, 'to_place': 400, 'surplus': 0,
  'lines': [
    {'sku': 'NUT-GALL-40', 'name': 'Balanceado', 'lot': 'L-CI-01', 'expected': 400, 'found': 0,
     'taken_out': 0, 'to_place': 400, 'surplus': 0},
  ],
};

/// A tall screen: the plan and every stop or level fit without scrolling.
void tallScreen(WidgetTester tester) {
  tester.view.physicalSize = const Size(480, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  surplusAndCorrection();

  testWidgets('only the warehouses in use are listed', (tester) async {
    WmsApi.client = MockClient((request) async => request.url.path.endsWith('/facilities')
        ? json({'items': [{'facility_id': 1, 'name': 'Los Pinos'}]})
        : json({'items': [
            {'warehouse_id': 7, 'code': 'A2', 'name': 'Alimentos', 'status': 'IN_USE'},
            {'warehouse_id': 9, 'code': 'B1', 'name': 'Nuevo', 'status': 'UNDER_CONSTRUCTION'},
          ]}));
    await tester.pumpWidget(MaterialApp(home: WarehouseScreen(onChosen: (_) {}, onHelp: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();
    expect(find.text('A2'), findsOneWidget);
    expect(find.text('B1'), findsNothing);
  });

  testWidgets('the start of a code shows each level of what is under it, empty ones too', (tester) async {
    WmsApi.client = MockClient((request) async =>
        request.url.path.endsWith('/layout') ? json(layout) : json({'warehouse_id': 7, 'locations': stock}));
    await tester.pumpWidget(MaterialApp(
        home: SearchScreen(source: MapSource(warehouse), onBack: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'A2P1R1');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(find.text('1 elemento, 2 ubicaciones, 1 vacía'), findsOneWidget);
    expect(find.text('Vacía'), findsOneWidget);
    expect(find.textContaining('NUT-GALL-40', findRichText: true), findsOneWidget);
  });

  testWidgets('a product by part of its name shows every location that holds it', (tester) async {
    tallScreen(tester);
    WmsApi.client = MockClient((request) async =>
        request.url.path.endsWith('/layout') ? json(layout) : json({'warehouse_id': 7, 'locations': stock}));
    await tester.pumpWidget(MaterialApp(
        home: SearchScreen(source: MapSource(warehouse), onBack: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Producto'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'balance');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(find.text('Balanceado · 15 u. en 2 ubicaciones'), findsOneWidget);
    expect(find.text('A2P1R1'), findsOneWidget);
    expect(find.text('A2P1R2'), findsOneWidget);
  });

  testWidgets('a product narrows while it is written, without waiting for Enter', (tester) async {
    tallScreen(tester);
    WmsApi.client = MockClient((request) async =>
        request.url.path.endsWith('/layout') ? json(layout) : json({'warehouse_id': 7, 'locations': stock}));
    await tester.pumpWidget(MaterialApp(
        home: SearchScreen(source: MapSource(warehouse), onBack: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Producto'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'BALANCÉ');
    await tester.pumpAndSettle();

    expect(find.text('Balanceado · 15 u. en 2 ubicaciones'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'balanceado de cerdo');
    await tester.pumpAndSettle();
    expect(find.textContaining('Ningún producto guardado'), findsOneWidget);
  });

  testWidgets('an order lists its stops from the loading door, the nearest first', (tester) async {
    tallScreen(tester);
    WmsApi.client = MockClient((request) async =>
        request.url.path.endsWith('/layout') ? json(layout) : json({'warehouse_id': 7, 'locations': stock}));
    final order = {
      'order_id': '13', 'vender_id': 'PD-1', 'status': 'COMPLETED', 'description': null,
      'lines': [
        {'sku': 'NUT-GALL-40', 'name': 'Balanceado', 'lot': null, 'quantity': 15, 'shortage': 0,
         'locations': [
           {'label_id': 'R2N2', 'code': 'A2P1R2N2', 'lot': 'L-CI-01', 'quantity': 5, 'to_place': false},
           {'label_id': 'R1N1', 'code': 'A2P1R1N1', 'lot': 'L-CI-02', 'quantity': 10, 'to_place': false},
         ]},
      ],
    };
    await tester.pumpWidget(MaterialApp(home: OrderScreen(source: MapSource(warehouse), order: order)));
    await tester.pumpAndSettle();

    expect(find.text('2 paradas'), findsOneWidget);
    final first = tester.getTopLeft(find.text('A2P1R1')).dy;
    final second = tester.getTopLeft(find.text('A2P1R2')).dy;
    expect(first, lessThan(second));
  });

  testWidgets('each stop of an order says how near its lot is to expiring, and the plan shows it', (tester) async {
    tallScreen(tester);
    final now = DateTime.now();
    final soon = DateTime(now.year, now.month, now.day + 10).toIso8601String().substring(0, 10);
    WmsApi.client = MockClient((request) async => request.url.path.endsWith('/layout')
        ? json(layout)
        : json({'warehouse_id': 7, 'locations': stock, 'expiry_ranges': {'green_days': 90, 'red_days': 30}}));
    final order = {
      'order_id': '14', 'vender_id': 'PD-2', 'status': 'COMPLETED', 'description': null,
      'lines': [
        {'sku': 'NUT-GALL-40', 'name': 'Balanceado', 'lot': null, 'quantity': 5, 'shortage': 0,
         'locations': [
           {'label_id': 'R1N1', 'code': 'A2P1R1N1', 'lot': 'L-CI-02', 'expiry_date': soon, 'quantity': 5,
            'to_place': false},
         ]},
      ],
    };
    await tester.pumpWidget(MaterialApp(home: OrderScreen(source: MapSource(warehouse), order: order)));
    await tester.pumpAndSettle();

    expect(find.text('Vence $soon\n10 días'), findsOneWidget);
    await tester.tap(find.text('Vencimientos'));
    await tester.pumpAndSettle();
    expect(find.textContaining('o menos, o vencido'), findsOneWidget);
  });

  testWidgets('a product chosen from the list waits for its location, then how many', (tester) async {
    tallScreen(tester);
    Map<String, dynamic>? registered;
    WmsApi.client = MockClient((request) async {
      final path = request.url.path;
      if (path.endsWith('/initial-load')) return json(load);
      if (path.endsWith('/layout')) return json(layout);
      if (path.endsWith('/stock')) return json({'warehouse_id': 7, 'locations': stock});
      if (path.endsWith('/initial-load/found')) {
        registered = jsonDecode(request.body) as Map<String, dynamic>;
        return json({'code': 'A2P1R2N1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01', 'quantity': 3,
                     'to_place': 397, 'surplus': 0});
      }
      return json({'code': 'A2P1R2N1', 'kind': 'LOCATION',
                   'location': {'label_id': 'R2N1', 'code': 'A2P1R2N1', 'warehouse_id': 7}, 'product': null});
    });
    await tester.pumpWidget(MaterialApp(
        home: WalkScreen(source: MapSource(warehouse), onBack: () {}, onHelp: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Elegir de la lista por ubicar'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('NUT-GALL-40'));
    await tester.pumpAndSettle();
    // Where the WMS already holds it, the same lot first.
    expect(find.text('A2P1R2N2'), findsOneWidget);
    await tester.tap(find.text('Ubicar este producto'));
    await tester.pumpAndSettle();

    expect(find.text('Lee la etiqueta donde está NUT-GALL-40'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'Ubicación'), 'A2P1R2N1');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    final quantity = find.widgetWithText(TextField, 'Unidades encontradas');
    expect(tester.widget<TextField>(quantity).focusNode!.hasFocus, isTrue);
    await tester.enterText(quantity, '3');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(registered, {'label_id': 'R2N1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01', 'units': 3.0, 'packages': 0,
                        'confirm_surplus': false});
  });
}

/// A walk in A2 at location A2P1R2N1 with NUT-GALL-40 read; `found` and
/// `takeBack` answer what the WMS would, and record what was sent.
Future<void> _readyToCount(WidgetTester tester, List<Map<String, dynamic>> sent) async {
  WmsApi.client = MockClient((request) async {
    final path = request.url.path;
    if (path.endsWith('/initial-load')) return json(load);
    if (path.endsWith('/initial-load/found') || path.endsWith('/take-back')) {
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      sent.add({'path': path.split('/').last, ...body});
      final units = (body['units'] as num).toDouble();
      return json({'code': 'A2P1R2N1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01', 'quantity': units,
                   'to_place': path.endsWith('/take-back') ? 400 : 0, 'surplus': 0});
    }
    final value = request.url.queryParameters['value'];
    return value == 'A2P1R2N1'
        ? json({'code': value, 'kind': 'LOCATION',
                'location': {'label_id': 'R2N1', 'code': 'A2P1R2N1', 'warehouse_id': 7}, 'product': null})
        : json({'code': value, 'kind': 'PRODUCT', 'location': null,
                'product': {'product_id': 1, 'sku': 'NUT-GALL-40', 'name': 'Balanceado',
                            'presentation': 'UNIT', 'factor': 1}});
  });
  await tester.pumpWidget(MaterialApp(
      home: WalkScreen(source: MapSource(warehouse), onBack: () {}, onHelp: () {}, onSignOut: () {})));
  await tester.pumpAndSettle();
  for (final code in ['A2P1R2N1', '7771234500012']) {
    await tester.enterText(find.byType(TextField).first, code);
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
  }
}

void surplusAndCorrection() {
  testWidgets('more than what is still to place asks first, and goes only when confirmed', (tester) async {
    tallScreen(tester);
    final sent = <Map<String, dynamic>>[];
    await _readyToCount(tester, sent);
    await tester.enterText(find.widgetWithText(TextField, 'Unidades encontradas'), '1280');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    expect(find.text('¿Es una diferencia?'), findsOneWidget);
    await tester.tap(find.text('Corregir la cantidad'));
    await tester.pumpAndSettle();
    expect(sent, isEmpty);

    await tester.enterText(find.widgetWithText(TextField, 'Unidades encontradas'), '1280');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sí, registrar'));
    await tester.pumpAndSettle();
    expect(sent.single['confirm_surplus'], isTrue);
  });

  testWidgets('what was registered by mistake is corrected from the list of the walk', (tester) async {
    tallScreen(tester);
    final sent = <Map<String, dynamic>>[];
    await _readyToCount(tester, sent);
    await tester.enterText(find.widgetWithText(TextField, 'Unidades encontradas'), '12');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    await tester.tap(find.text('Corregir'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Unidades a quitar'), '2');
    await tester.tap(find.text('Quitar'));
    await tester.pumpAndSettle();

    expect(sent.last, {'path': 'take-back', 'label_id': 'R2N1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01',
                       'units': 2.0, 'packages': 0});
    expect(find.textContaining('Corregido: 2 u. menos en A2P1R2N1'), findsOneWidget);
    expect(find.textContaining('(2 corregidas)'), findsOneWidget);
  });
}
