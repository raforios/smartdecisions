import 'package:flutter/widgets.dart';

import 'api.dart';
import 'warehouse_map.dart';
import 'widgets/reauth_dialog.dart';

/// The plan and stock of the warehouse chosen, read once and shared by the
/// screens that search, show orders and draw the plan; read again on
/// request, since the stock changes as receipts and orders arrive.
class MapSource {
  final Warehouse warehouse;
  Future<WarehouseMap>? _map;

  MapSource(this.warehouse);

  Future<WarehouseMap> get(BuildContext context, {bool fresh = false}) {
    if (fresh || _map == null) {
      final pending = withSession(context, () async {
        final layout = await WmsApi.layout(warehouse.id);
        final stock = await WmsApi.stock(warehouse.id);
        final ranges = stock['expiry_ranges'] as Map<String, dynamic>?;
        return WarehouseMap.from(layout, (stock['locations'] as List).cast<Map<String, dynamic>>(),
            ranges: ranges == null ? null : ExpiryRanges.fromJson(ranges));
      });
      _map = pending;
      // A failed read is tried again next time instead of kept.
      pending.then((_) {}, onError: (Object error) {
        if (identical(_map, pending)) _map = null;
      });
    }
    return _map!;
  }
}
