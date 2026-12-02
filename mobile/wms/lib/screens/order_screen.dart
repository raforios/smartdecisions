import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../texts.dart';
import '../warehouse_map.dart';
import '../widgets/expiry_legend.dart';
import '../widgets/notice.dart';
import '../widgets/plan_view.dart';
import '../widgets/retry.dart';

/// One part of an order's line: what to take and how much, from one place.
class _Pick {
  final Map<String, dynamic> line;
  final Map<String, dynamic> part;
  final Spot? spot;

  /// The company's expiry ranges, to say how near its lot is to expiring.
  final ExpiryRanges? ranges;

  const _Pick(this.line, this.part, this.spot, this.ranges);

  String get sku => line['sku'] as String;
  String? get name => line['name'] as String?;
  String? get lot => part['lot'] as String?;
  String? get expiry => part['expiry_date'] as String?;
  num get quantity => part['quantity'] as num;
}

/// An order to fetch: the stops numbered in the order to walk them, from
/// the loading door, on the plan and in a list; at each stop, what to take
/// from each level and how much. Only a guide: the WMS already took it out
/// of the stock.
class OrderScreen extends StatefulWidget {
  final MapSource source;
  final Map<String, dynamic> order;

  const OrderScreen({super.key, required this.source, required this.order});

  @override
  State<OrderScreen> createState() => _OrderScreenState();
}

class _OrderScreenState extends State<OrderScreen> {
  WarehouseMap? _map;
  String? _error;

  /// The plan by expiry: where what expires first is waiting.
  bool _byExpiry = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_map == null && _error == null) _load();
  }

  Future<void> _load() async {
    setState(() => _error = null);
    try {
      final map = await widget.source.get(context);
      if (mounted) setState(() => _map = map);
    } on ApiError catch (error) {
      if (mounted) {
        setState(() => _error = errorText(error.code, 'No se pudo leer el plano del almacén. Revisa la conexión.'));
      }
    }
  }

  List<_Pick> _picks(WarehouseMap map) => [
        for (final line in (widget.order['lines'] as List).cast<Map<String, dynamic>>())
          for (final part in (line['locations'] as List).cast<Map<String, dynamic>>())
            _Pick(line, part, part['to_place'] == true ? null : map.spot(part['label_id'] as String),
                map.ranges),
      ];

  @override
  Widget build(BuildContext context) {
    final map = _map;
    final title = widget.order['vender_id'] as String? ?? 'Orden ${widget.order['order_id']}';
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(
        child: _error != null
            ? RetryMessage(text: _error!, onRetry: _load)
            : map == null
                ? const Center(child: CircularProgressIndicator())
                : _guide(map),
      ),
    );
  }

  Widget _guide(WarehouseMap map) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final picks = _picks(map);
    final placed = picks.where((one) => one.spot != null).toList();
    final unplaced = picks.where((one) => one.spot == null).toList();
    final stops = map.route(placed.map((one) => one.spot!.element));
    final numbers = {for (var index = 0; index < stops.length; index++) stops[index].id: index + 1};
    final shortage = (widget.order['lines'] as List)
        .cast<Map<String, dynamic>>()
        .fold<num>(0, (sum, line) => sum + (line['shortage'] as num));
    final description = widget.order['description'] as String?;
    return ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
      if (description != null) ...[Text(description, style: text.bodyLarge), const SizedBox(height: 12)],
      if (stops.isNotEmpty) ...[
        Text(stops.length == 1 ? '1 parada' : '${stops.length} paradas', style: text.titleLarge),
        const SizedBox(height: 4),
        Text(
            map.openings.any((one) => one.loadingDoor)
                ? 'Desde la puerta de carga, cada vez a la más cercana.'
                : 'Cada vez a la más cercana. El plano de este almacén no tiene puerta de carga: '
                    'se empieza por su esquina de inicio.',
            style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
        const SizedBox(height: 12),
        if (map.ranges != null) ...[
          PlanModeSwitch(byExpiry: _byExpiry, onChanged: (value) => setState(() => _byExpiry = value)),
          const SizedBox(height: 12),
        ],
        PlanView(map: map, numbered: numbers, colors: _byExpiry ? expiryColors(map) : const {}),
        if (_byExpiry && map.ranges != null) ...[const SizedBox(height: 10), ExpiryLegend(ranges: map.ranges!)],
        const SizedBox(height: 16),
      ],
      if (shortage > 0) ...[
        Notice(
            kind: NoticeKind.error,
            text: 'Faltaron ${quantityText(shortage)} u.',
            detail: 'El stock no alcanzó para toda la orden.'),
        const SizedBox(height: 16),
      ],
      for (final stop in stops) ...[
        _Stop(
            number: numbers[stop.id]!,
            element: stop,
            picks: placed.where((one) => one.spot!.element.id == stop.id).toList()
              ..sort((a, b) => a.spot!.level.compareTo(b.spot!.level))),
        const SizedBox(height: 10),
      ],
      if (unplaced.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Sin ubicación', style: text.titleMedium),
        const SizedBox(height: 4),
        Text('Salió de lo que todavía falta ubicar de la carga inicial: está en el almacén, pero el recorrido '
            'aún no registró dónde.',
            style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
        const SizedBox(height: 8),
        for (final pick in unplaced) _PickRow(pick: pick),
      ],
    ]);
  }
}

/// A stop of the walk: its number on the plan, the element, and what to take.
class _Stop extends StatelessWidget {
  final int number;
  final PlanElement element;
  final List<_Pick> picks;

  const _Stop({required this.number, required this.element, required this.picks});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          CircleAvatar(
            radius: 16,
            backgroundColor: scheme.secondary,
            child: Text('$number', style: text.titleMedium?.copyWith(color: Colors.white)),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(element.code, style: text.titleLarge),
              for (final pick in picks) _PickRow(pick: pick),
            ]),
          ),
        ]),
      ),
    );
  }
}

/// What to take from one location: the product, its lot and the units.
class _PickRow extends StatelessWidget {
  final _Pick pick;

  const _PickRow({required this.pick});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    final where = pick.spot != null ? 'Nivel ${pick.spot!.level}, ${pick.spot!.code}' : null;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          child: Text.rich(TextSpan(children: [
            if (where != null) TextSpan(text: '$where\n', style: TextStyle(color: muted)),
            TextSpan(text: pick.sku, style: const TextStyle(fontWeight: FontWeight.w700)),
            if (pick.name != null) TextSpan(text: '  ${pick.name}'),
            TextSpan(text: '\n${pick.lot != null ? 'Lote ${pick.lot}' : 'Sin lote'}', style: TextStyle(color: muted)),
          ])),
        ),
        if (pick.expiry != null) ...[const SizedBox(width: 8), ExpiryChip(date: pick.expiry!, ranges: pick.ranges)],
        const SizedBox(width: 8),
        Text('${quantityText(pick.quantity)} u.', style: text.titleLarge),
      ]),
    );
  }
}
