import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wms/api.dart';
import 'package:wms/session.dart';
import 'package:wms/texts.dart';

http.Response json(Object body, [int status = 200]) =>
    http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json'});

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('signing in keeps the token, and every call then carries it', () async {
    final seen = <String?>[];
    WmsApi.client = MockClient((request) async {
      seen.add(request.headers['Authorization']);
      return request.url.path == '/v1/auth/login'
          ? json({'access_token': 'abc'})
          : json({'items': []});
    });
    await WmsApi.login('almacen@example.com', 'secret');
    expect(await Session.token(), 'abc');
    expect(await Session.lastEmail(), 'almacen@example.com');
    expect(await WmsApi.warehouses(), isEmpty);
    expect(seen, [null, 'Bearer abc']);
  });

  test('a refusal arrives as its status and code', () async {
    WmsApi.client = MockClient((_) async => json({'detail': 'NO_INITIAL_LOAD'}, 409));
    await expectLater(WmsApi.initialLoad(1),
        throwsA(isA<ApiError>().having((e) => e.code, 'code', 'NO_INITIAL_LOAD')
            .having((e) => e.status, 'status', 409)));
    expect(errorText('NO_INITIAL_LOAD', 'x'), contains('VENDER'));
    expect(errorText('SOMETHING_NEW', 'Otra cosa'), 'Otra cosa');
  });

  test('an expired token signs the user out', () async {
    WmsApi.client = MockClient((_) async => json({'detail': 'Not authenticated'}, 401));
    await expectLater(
        WmsApi.products(), throwsA(isA<ApiError>().having((e) => e.signedOut, 'signedOut', true)));
  });

  test('no network is told apart from a refusal', () async {
    WmsApi.client = MockClient((_) async => throw http.ClientException('down'));
    await expectLater(WmsApi.products(),
        throwsA(isA<ApiError>().having((e) => e.code, 'code', 'NO_CONNECTION')));
  });

  test('a location read gives its label and warehouse; the code goes encoded', () async {
    Uri? asked;
    WmsApi.client = MockClient((request) async {
      asked = request.url;
      return json({
        'code': 'A2-01-01 1',
        'kind': 'LOCATION',
        'location': {'label_id': 'L1', 'code': 'A2-01-01', 'warehouse_id': 1},
        'product': null,
      });
    });
    final read = await WmsApi.read('A2-01-01 1');
    expect(asked!.queryParameters['value'], 'A2-01-01 1');
    expect(read.isLocation, isTrue);
    expect(read.labelId, 'L1');
    expect(read.warehouseId, 1);
  });

  test('only active products are offered for an unknown code', () async {
    WmsApi.client = MockClient((_) async => json({
          'items': [
            {'product_id': 1, 'sku': 'A', 'active': true},
            {'product_id': 2, 'sku': 'B', 'active': false},
          ]
        }));
    expect((await WmsApi.products()).map((one) => one['sku']), ['A']);
  });

  test('what was found goes with its location, product, lot and quantity', () async {
    Map<String, dynamic>? sent;
    WmsApi.client = MockClient((request) async {
      sent = jsonDecode(request.body) as Map<String, dynamic>;
      return json({'movement_id': 9});
    });
    await WmsApi.found(labelId: 'L1', sku: 'NUT-GALL-40', lot: 'L-CI-01', packages: 2);
    expect(sent, {'label_id': 'L1', 'sku': 'NUT-GALL-40', 'lot': 'L-CI-01', 'units': 0, 'packages': 2,
                  'confirm_surplus': false});
  });
}
