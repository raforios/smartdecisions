import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wms/api.dart';
import 'package:wms/screens/walk_screen.dart';

http.Response json(Object body) =>
    http.Response(jsonEncode(body), 200, headers: {'content-type': 'application/json'});

const load = {
  'warehouse_id': 7, 'expected': 400, 'found': 0, 'taken_out': 0, 'to_place': 400, 'surplus': 0,
  'lines': [
    {'sku': 'NUT-GALL-40', 'name': 'Balanceado', 'lot': 'L-CI-01', 'expected': 400, 'found': 0,
     'taken_out': 0, 'to_place': 400, 'surplus': 0},
  ],
};

void main() {
  testWidgets('after the product is read, what is typed is how many', (tester) async {
    SharedPreferences.setMockInitialValues({});
    WmsApi.client = MockClient((request) async {
      if (request.url.path.endsWith('/initial-load')) return json(load);
      final value = request.url.queryParameters['value'];
      return value == 'A2E1N1'
          ? json({'code': value, 'kind': 'LOCATION',
                  'location': {'label_id': 'L1', 'code': 'A2E1N1', 'warehouse_id': 7}, 'product': null})
          : json({'code': value, 'kind': 'PRODUCT', 'location': null,
                  'product': {'product_id': 1, 'sku': 'NUT-GALL-40', 'name': 'Balanceado',
                              'presentation': 'UNIT', 'factor': 1}});
    });
    await tester.pumpWidget(MaterialApp(
        home: WalkScreen(warehouse: const Warehouse(7, 'A2', 'Los Pinos', 'Alimentos', true),
            onBack: () {}, onSignOut: () {})));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'A2E1N1');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '7771234500012');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();

    final quantity = find.widgetWithText(TextField, 'Unidades encontradas');
    expect(tester.widget<TextField>(quantity).focusNode!.hasFocus, isTrue);
  });
}
