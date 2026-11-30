import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../texts.dart';
import '../widgets/reauth_dialog.dart';
import '../widgets/retry.dart';
import 'order_screen.dart';

/// Where an order stands, as the warehouse reads it: the WMS takes each
/// order out of the stock by itself as it arrives, so the list only guides
/// whoever goes to fetch the goods.
const Map<String, String> orderStates = {
  'RECEIVED': 'Por descontar',
  'IN_PROGRESS': 'Descontada en parte',
  'COMPLETED': 'Descontada',
  'SHORT': 'Descontada con faltante',
};

/// The dispatch orders of the warehouse, the latest first: each opens what
/// to take, from where and how much, in the order to walk.
class OrdersScreen extends StatefulWidget {
  final MapSource source;
  final VoidCallback onBack;
  final VoidCallback onSignOut;

  const OrdersScreen({super.key, required this.source, required this.onBack, required this.onSignOut});

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  List<Map<String, dynamic>>? _orders;
  String? _error;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_orders == null && _error == null) _load();
  }

  Future<void> _load() async {
    setState(() => _error = null);
    try {
      final orders = await withSession(context, () => WmsApi.orders(widget.source.warehouse.id));
      if (mounted) setState(() => _orders = orders.where((one) => one['status'] != 'REJECTED').toList());
    } on ApiError catch (error) {
      if (error.signedOut) {
        widget.onSignOut();
        return;
      }
      if (mounted) setState(() => _error = errorText(error.code, 'No se pudieron leer las salidas. Revisa la conexión.'));
    }
  }

  /// A date of the calendar as people write it here: day/month/year.
  static String _date(String iso) {
    final parts = iso.split('-');
    return parts.length == 3 ? '${parts[2]}/${parts[1]}/${parts[0]}' : iso;
  }

  @override
  Widget build(BuildContext context) {
    final orders = _orders;
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('Salidas de ${widget.source.warehouse.code}'),
        actions: [IconButton(tooltip: 'Leer de nuevo', icon: const Icon(Icons.refresh), onPressed: _load)],
      ),
      body: SafeArea(
        child: _error != null
            ? RetryMessage(text: _error!, onRetry: _load)
            : orders == null
                ? const Center(child: CircularProgressIndicator())
                : RefreshIndicator(
                    onRefresh: _load,
                    child: ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
                      Text('Órdenes de salida', style: text.titleLarge),
                      const SizedBox(height: 4),
                      Text('El WMS ya las descontó del stock. Abre una para ver qué retirar, de dónde y cuánto.',
                          style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                      const SizedBox(height: 16),
                      if (orders.isEmpty) const Text('Este almacén todavía no tiene órdenes de salida.'),
                      for (final order in orders) ...[
                        Card(
                          clipBehavior: Clip.antiAlias,
                          child: ListTile(
                            contentPadding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
                            title: Text(order['vender_id'] as String? ?? 'Orden ${order['order_id']}',
                                style: text.titleMedium),
                            subtitle: Text(
                                '${_date(order['document_date'] as String)} · ${order['supplier_name']}\n'
                                '${_lines(order)} · ${orderStates[order['status']] ?? order['status']}',
                                style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                            isThreeLine: true,
                            trailing: Icon(Icons.chevron_right, color: scheme.onSurfaceVariant),
                            onTap: () => Navigator.of(context).push(MaterialPageRoute(
                                builder: (_) => OrderScreen(source: widget.source, order: order))),
                          ),
                        ),
                        const SizedBox(height: 10),
                      ],
                    ]),
                  ),
      ),
    );
  }

  /// How many lines and units an order takes out.
  static String _lines(Map<String, dynamic> order) {
    final lines = (order['lines'] as List).cast<Map<String, dynamic>>();
    final units = lines.fold<num>(0, (sum, line) => sum + (line['quantity'] as num));
    return '${lines.length == 1 ? '1 producto' : '${lines.length} productos'}, ${quantityText(units)} u.';
  }
}
