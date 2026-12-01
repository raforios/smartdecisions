import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'config.dart';
import 'session.dart';

/// A refusal from a service: its HTTP status and the stable code it sent.
class ApiError implements Exception {
  final int status;
  final String? code;

  const ApiError(this.status, this.code);

  /// The token expired or was refused: the user signs in again.
  bool get signedOut => status == 401;

  @override
  String toString() => 'ApiError($status, $code)';
}

/// A warehouse of the layout, as the walk needs it, and the facility it is
/// in (its vehicles move things).
class Warehouse {
  final int id;
  final String code;
  final String name;
  final String facility;
  final bool inUse;
  final int? facilityId;

  const Warehouse(this.id, this.code, this.name, this.facility, this.inUse, {this.facilityId});
}

/// A vehicle of the facility and how much it carries by weight.
class Vehicle {
  final int id;
  final String name;
  final double capacityKg;

  const Vehicle(this.id, this.name, this.capacityKg);
}

/// What a code read in the warehouse is: a location, a product (with what
/// it stands for, a unit or a package) or nothing known.
class ReadCode {
  final String code;
  final String kind;
  final String? labelId;
  final String? locationCode;
  final int? warehouseId;
  final Map<String, dynamic>? product;

  const ReadCode(this.code, this.kind, this.labelId, this.locationCode, this.warehouseId,
      this.product);

  bool get isLocation => kind == 'LOCATION';
  bool get isProduct => kind == 'PRODUCT';
}

/// The WMS and AUTH, through the gateway. Every call carries the user's
/// token; the client is the company the token names.
class WmsApi {
  /// The HTTP client; the tests put a fake one here.
  static http.Client client = http.Client();

  static Future<Map<String, String>> _headers() async {
    final token = await Session.token();
    return {
      'Accept': 'application/json',
      'Content-Type': 'application/json',
      if (token != null) 'Authorization': 'Bearer $token',
    };
  }

  static Future<dynamic> _send(String method, String path, {Object? body}) async {
    final uri = Uri.parse('$apiUrl$path');
    final headers = await _headers();
    final payload = body == null ? null : jsonEncode(body);
    final http.Response response;
    try {
      response = await (switch (method) {
        'POST' => client.post(uri, headers: headers, body: payload),
        _ => client.get(uri, headers: headers),
      }).timeout(const Duration(seconds: requestTimeoutSeconds));
    } on TimeoutException {
      throw const ApiError(0, 'TIMEOUT');
    } on http.ClientException {
      throw const ApiError(0, 'NO_CONNECTION');
    }
    final decoded = response.body.isEmpty ? null : jsonDecode(utf8.decode(response.bodyBytes));
    if (response.statusCode >= 400) {
      final detail = decoded is Map ? decoded['detail'] : null;
      throw ApiError(response.statusCode, detail is String ? detail : null);
    }
    return decoded;
  }

  /// Signs in with AUTH and keeps the token.
  static Future<void> login(String email, String password) async {
    final answer = await _send('POST', '/v1/auth/login',
        body: {'email': email, 'password': password});
    await Session.keep(answer['access_token'] as String, email);
  }

  /// The look the WMS gives for the user's company: VENDER or BEARSOFT.
  static Future<String> brand() async => (await _send('GET', '/v1/wms/me'))['brand'] as String;

  /// The warehouses the user sees, of every facility they may work in.
  static Future<List<Warehouse>> warehouses() async {
    final facilities = (await _send('GET', '/v1/wms/facilities'))['items'] as List;
    final found = <Warehouse>[];
    for (final facility in facilities) {
      final items = (await _send('GET',
          '/v1/wms/facilities/${facility['facility_id']}/warehouses'))['items'] as List;
      found.addAll(items.map((one) => Warehouse(one['warehouse_id'] as int,
          one['code'] as String, one['name'] as String, facility['name'] as String,
          one['status'] == 'IN_USE', facilityId: facility['facility_id'] as int)));
    }
    return found;
  }

  /// A warehouse's initial load: what VENDER sent, what was found, what is
  /// still to place, per product and lot.
  static Future<Map<String, dynamic>> initialLoad(int warehouseId) async =>
      Map<String, dynamic>.from(
          await _send('GET', '/v1/wms/warehouses/$warehouseId/initial-load'));

  /// What a code read is.
  static Future<ReadCode> read(String value) async {
    final answer = await _send('GET', '/v1/wms/codes?value=${Uri.encodeQueryComponent(value)}');
    final location = answer['location'] as Map<String, dynamic>?;
    return ReadCode(answer['code'] as String, answer['kind'] as String,
        location?['label_id'] as String?, location?['code'] as String?,
        location?['warehouse_id'] as int?, answer['product'] as Map<String, dynamic>?);
  }

  /// The client's catalog, to find the product of an unknown code.
  static Future<List<Map<String, dynamic>>> products() async =>
      ((await _send('GET', '/v1/wms/products'))['items'] as List)
          .cast<Map<String, dynamic>>()
          .where((one) => one['active'] == true)
          .toList();

  /// Gives an unknown code to a product: from then on it is read as that
  /// product. Its kind is how it was read: a barcode, a QR or written.
  static Future<void> addCode(int productId, String code, String presentation, String kind) async =>
      _send('POST', '/v1/wms/products/$productId/codes',
          body: {'code': code, 'presentation': presentation, 'kind': kind});

  /// The inside of a warehouse: its walls, aisles, elements with their
  /// locations, and doors.
  static Future<Map<String, dynamic>> layout(int warehouseId) async =>
      Map<String, dynamic>.from(await _send('GET', '/v1/wms/warehouses/$warehouseId/layout'));

  /// What each location of a warehouse holds (empty ones are not listed),
  /// with each one's expiry light and the company's ranges.
  static Future<Map<String, dynamic>> stock(int warehouseId) async =>
      Map<String, dynamic>.from(await _send('GET', '/v1/wms/warehouses/$warehouseId/stock'));

  /// The dispatch orders of a warehouse, the latest first, each with where
  /// every part of its lines is taken from.
  static Future<List<Map<String, dynamic>>> orders(int warehouseId) async =>
      ((await _send('GET', '/v1/wms/outbound?warehouse_id=$warehouseId'))['items'] as List)
          .cast<Map<String, dynamic>>();

  /// Registers what the walk found in a location. What goes beyond what is
  /// still to place is refused (`SURPLUS_NOT_CONFIRMED`) unless the walker
  /// confirmed it as a difference.
  static Future<Map<String, dynamic>> found(
          {required String labelId,
          required String sku,
          String? lot,
          double units = 0,
          double packages = 0,
          bool confirmSurplus = false}) async =>
      Map<String, dynamic>.from(await _send('POST', '/v1/wms/initial-load/found', body: {
        'label_id': labelId,
        'sku': sku,
        'lot': lot,
        'units': units,
        'packages': packages,
        'confirm_surplus': confirmSurplus,
      }));

  /// Takes back units the walk registered by mistake in a location.
  static Future<Map<String, dynamic>> takeBack(
          {required String labelId, required String sku, String? lot, required double units}) async =>
      Map<String, dynamic>.from(await _send('POST', '/v1/wms/initial-load/found/take-back',
          body: {'label_id': labelId, 'sku': sku, 'lot': lot, 'units': units, 'packages': 0}));

  /// The vehicles of a facility, by name.
  static Future<List<Vehicle>> vehicles(int facilityId) async =>
      [
        for (final one in ((await _send('GET', '/v1/wms/facilities/$facilityId/vehicles'))['items'] as List)
            .cast<Map<String, dynamic>>())
          Vehicle(one['vehicle_id'] as int, one['name'] as String, (one['capacity_kg'] as num).toDouble())
      ];

  /// The moves the WMS suggests for a warehouse; it makes them or not.
  static Future<List<Map<String, dynamic>>> suggestions(int warehouseId) async =>
      ((await _send('GET', '/v1/wms/warehouses/$warehouseId/suggestions'))['items'] as List)
          .cast<Map<String, dynamic>>();

  /// Moves part of what a location holds to another; with a vehicle, the
  /// answer says the trips.
  static Future<Map<String, dynamic>> move(
          {required String fromLabel,
          required String toLabel,
          required String sku,
          String? lot,
          required double quantity,
          int? vehicleId}) async =>
      Map<String, dynamic>.from(await _send('POST', '/v1/wms/movements', body: {
        'from_label': fromLabel,
        'to_label': toLabel,
        'sku': sku,
        'lot': lot,
        'quantity': quantity,
        'vehicle_id': vehicleId,
      }));

  /// Two locations exchange what they hold, each way recorded.
  static Future<Map<String, dynamic>> swap(
          {required String firstLabel, required String secondLabel, int? vehicleId}) async =>
      Map<String, dynamic>.from(await _send('POST', '/v1/wms/movements/swap',
          body: {'first_label': firstLabel, 'second_label': secondLabel, 'vehicle_id': vehicleId}));
}
