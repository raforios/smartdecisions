import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../texts.dart';
import '../warehouse_map.dart';
import '../widgets/code_input.dart';
import '../widgets/expiry_legend.dart';
import '../widgets/move_dialog.dart';
import '../widgets/plan_view.dart';
import '../widgets/reauth_dialog.dart';
import '../widgets/retry.dart';

/// Why the WMS suggests a move, in a few words, as the portal says it.
const _suggested = {
  'CONSOLIDATE': 'Juntar el mismo lote',
  'EXPIRY_NEAR_DOOR': 'Vence primero: cerca de la puerta',
  'NEARLY_EMPTY': 'Nivel casi vacío',
};

/// What is about to move: part of a location (a product and lot) or the
/// whole location, exchanged with another.
class _Pending {
  final Spot from;
  final StockItem? item;

  const _Pending(this.from, this.item);

  bool get isSwap => item == null;
}

/// Moving between locations, as in the portal: tap an element of the plan,
/// choose what to move from one of its levels (or exchange the whole
/// level), then the destination, tapping it on the plan or reading its
/// label; by hand or with one of the facility's vehicles, which also says
/// the trips. The moves the WMS suggests are made from here too.
class MoveScreen extends StatefulWidget {
  final MapSource source;
  final VoidCallback onBack;
  final VoidCallback onSignOut;

  const MoveScreen({super.key, required this.source, required this.onBack, required this.onSignOut});

  @override
  State<MoveScreen> createState() => _MoveScreenState();
}

class _MoveScreenState extends State<MoveScreen> {
  /// A button beside a text: the theme's buttons take the whole width, and
  /// in a row they would squeeze the text to one letter per line.
  static final _beside = FilledButton.styleFrom(minimumSize: const Size(0, 48));

  /// The plan by expiry: what expires first is seen where it stands, to bring
  /// it near the door.
  bool _byExpiry = false;

  WarehouseMap? _map;
  String? _error;
  PlanElement? _selected;
  _Pending? _pending;
  PlanElement? _target;
  List<Vehicle> _vehicles = const [];
  List<Map<String, dynamic>> _suggestions = const [];
  bool _busy = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_map == null && _error == null) _load();
  }

  Future<void> _load({bool fresh = false}) async {
    setState(() => _error = null);
    try {
      final warehouse = widget.source.warehouse;
      final map = await widget.source.get(context, fresh: fresh);
      if (!mounted) return;
      final extras = await withSession(context, () async => (
            warehouse.facilityId == null ? const <Vehicle>[] : await WmsApi.vehicles(warehouse.facilityId!),
            await WmsApi.suggestions(warehouse.id),
          ));
      if (!mounted) return;
      setState(() {
        _map = map;
        _vehicles = extras.$1;
        _suggestions = extras.$2;
        _selected = _selected == null ? null : map.elements.where((one) => one.id == _selected!.id).firstOrNull;
      });
    } on ApiError catch (error) {
      if (error.signedOut) {
        widget.onSignOut();
        return;
      }
      if (mounted) setState(() => _error = errorText(error.code, 'No se pudo leer el almacén. Revisa la conexión.'));
    }
  }

  void _cancel() => setState(() {
        _pending = null;
        _target = null;
      });

  /// A label read, or a location's whole code written, as the destination.
  void _read(ReadValue read) {
    final map = _map!;
    final wanted = WarehouseMap.plain(read.value);
    final spot = map.spot(read.value) ??
        map.search(read.value).expand((one) => one.spots).where((one) => WarehouseMap.plain(one.code) == wanted).firstOrNull;
    if (spot == null) {
      _say('Ninguna ubicación de ${map.code} es «${read.value}».');
      return;
    }
    _to(spot);
  }

  void _say(String text) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  String _itemText(StockItem item) =>
      '${item.sku}${item.name != null ? ' ${item.name}' : ''}${item.lot != null ? ', lote ${item.lot}' : ', sin lote'}';

  /// The destination chosen: confirm and move, or exchange.
  Future<void> _to(Spot to) async {
    final pending = _pending!;
    if (to.labelId == pending.from.labelId) {
      _say('Es la misma ubicación: elige otra.');
      return;
    }
    final item = pending.item;
    final choice = await confirmMove(context,
        title: pending.isSwap ? 'Intercambiar' : 'Mover',
        detail: pending.isSwap
            ? 'Lo que guarda ${pending.from.code} pasa a ${to.code}, y lo de ${to.code} a ${pending.from.code}.'
            : '${_itemText(item!)}\nDe ${pending.from.code} a ${to.code}.',
        available: item?.quantity,
        vehicles: _vehicles,
        action: pending.isSwap ? 'Intercambiar' : 'Mover');
    if (choice == null || !mounted) return;
    await _run(() => pending.isSwap
        ? WmsApi.swap(firstLabel: pending.from.labelId, secondLabel: to.labelId, vehicleId: choice.vehicle?.id)
        : WmsApi.move(
            fromLabel: pending.from.labelId,
            toLabel: to.labelId,
            sku: item!.sku,
            lot: item.lot,
            quantity: choice.quantity!,
            vehicleId: choice.vehicle?.id),
        pending.isSwap
            ? '${pending.from.code} y ${to.code} intercambiados'
            : '${quantityText(choice.quantity!)} u. de ${item!.sku} movidas a ${to.code}');
  }

  /// A suggested move, as the WMS proposed it.
  Future<void> _suggestion(Map<String, dynamic> one) async {
    final quantity = (one['quantity'] as num).toDouble();
    final choice = await confirmMove(context,
        title: _suggested[one['kind']] ?? 'Sugerencia',
        detail: '${one['sku']}${one['name'] != null ? ' ${one['name']}' : ''}'
            '${one['lot'] != null ? ', lote ${one['lot']}' : ''}\nDe ${one['from_code']} a ${one['to_code']}.',
        available: quantity,
        vehicles: _vehicles,
        action: 'Mover');
    if (choice == null || !mounted) return;
    await _run(
        () => WmsApi.move(
            fromLabel: one['from_label'] as String,
            toLabel: one['to_label'] as String,
            sku: one['sku'] as String,
            lot: one['lot'] as String?,
            quantity: choice.quantity!,
            vehicleId: choice.vehicle?.id),
        '${quantityText(choice.quantity!)} u. de ${one['sku']} movidas a ${one['to_code']}');
  }

  /// Sends a move, tells how it went (and the trips, with a vehicle) and
  /// reads the warehouse again.
  Future<void> _run(Future<Map<String, dynamic>> Function() send, String done) async {
    setState(() => _busy = true);
    try {
      final answer = await withSession(context, send);
      final trips = answer['trips'] as int?;
      if (!mounted) return;
      _say(trips == null ? '$done.' : '$done: ${trips == 1 ? '1 viaje' : '$trips viajes'}.');
      _cancel();
      await _load(fresh: true);
    } on ApiError catch (error) {
      if (error.signedOut) {
        widget.onSignOut();
        return;
      }
      if (mounted) _say(errorText(error.code, 'No se pudo mover. Revisa la conexión.'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final map = _map;
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    final pending = _pending;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('Mover en ${widget.source.warehouse.code}'),
        actions: [
          IconButton(
              tooltip: 'Leer de nuevo el almacén', icon: const Icon(Icons.refresh), onPressed: () => _load(fresh: true)),
        ],
        bottom: _busy ? const PreferredSize(preferredSize: Size.fromHeight(4), child: LinearProgressIndicator()) : null,
      ),
      body: SafeArea(
        child: _error != null
            ? RetryMessage(text: _error!, onRetry: _load)
            : map == null
                ? const Center(child: CircularProgressIndicator())
                : ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
                    if (pending == null) ..._choosing(map, text, muted) else ..._destination(map, pending, text, muted),
                  ]),
      ),
    );
  }

  /// Before a move: the plan to choose an element, its levels, and the
  /// moves suggested.
  List<Widget> _choosing(WarehouseMap map, TextTheme text, Color muted) {
    final selected = _selected;
    return [
      Text('Toca un elemento del plano y elige qué mover de sus niveles.',
          style: text.bodyMedium?.copyWith(color: muted)),
      const SizedBox(height: 12),
      ..._modeSwitch(map),
      PlanView(
          map: map,
          colors: _byExpiry ? expiryColors(map) : const {},
          selected: selected?.id,
          onTap: (element) => setState(() => _selected = element)),
      ..._legend(map),
      const SizedBox(height: 16),
      if (selected != null)
        for (final spot in selected.spots) _level(map, spot, text, muted),
      if (_suggestions.isNotEmpty) ...[
        const SizedBox(height: 20),
        Text('Sugerencias', style: text.titleLarge),
        const SizedBox(height: 4),
        Text('Movimientos que ordenan el almacén; haz los que te parezcan.', style: text.bodyMedium?.copyWith(color: muted)),
        const SizedBox(height: 8),
        for (final one in _suggestions)
          Card(
            child: ListTile(
              title: Text(_suggested[one['kind']] ?? '${one['kind']}'),
              subtitle: Text('${one['sku']}${one['lot'] != null ? ', lote ${one['lot']}' : ''} · '
                  '${quantityText(one['quantity'] as num)} u.\n${one['from_code']} → ${one['to_code']}'),
              isThreeLine: true,
              trailing: FilledButton.tonal(
                  style: _beside, onPressed: _busy ? null : () => _suggestion(one), child: const Text('Aplicar')),
            ),
          ),
      ],
    ];
  }

  /// The switch between the plan and the plan by expiry, when the WMS gives
  /// the company's ranges.
  List<Widget> _modeSwitch(WarehouseMap map) => map.ranges == null
      ? const []
      : [
          PlanModeSwitch(byExpiry: _byExpiry, onChanged: (value) => setState(() => _byExpiry = value)),
          const SizedBox(height: 12),
        ];

  List<Widget> _legend(WarehouseMap map) => _byExpiry && map.ranges != null
      ? [const SizedBox(height: 10), ExpiryLegend(ranges: map.ranges!)]
      : const [];

  /// One level of the element chosen: what it holds, each with «Mover», and
  /// «Intercambiar» for the whole level.
  Widget _level(WarehouseMap map, Spot spot, TextTheme text, Color muted) {
    final items = map.held(spot.labelId);
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: Text(spot.code, style: text.titleMedium)),
            if (items.isNotEmpty)
              TextButton.icon(
                onPressed: _busy ? null : () => setState(() => _pending = _Pending(spot, null)),
                icon: const Icon(Icons.swap_horiz),
                label: const Text('Intercambiar'),
              ),
          ]),
          if (items.isEmpty) Text('Vacía', style: text.bodyLarge?.copyWith(color: muted)),
          for (final item in items)
            Row(children: [
              Expanded(
                child: Text.rich(TextSpan(children: [
                  TextSpan(text: item.sku, style: const TextStyle(fontWeight: FontWeight.w700)),
                  TextSpan(text: '  ${quantityText(item.quantity)} u.'),
                  TextSpan(
                      text: '\n${item.lot != null ? 'Lote ${item.lot}' : 'Sin lote'}',
                      style: TextStyle(color: muted)),
                ])),
              ),
              FilledButton.tonal(
                style: _beside,
                onPressed: _busy ? null : () => setState(() => _pending = _Pending(spot, item)),
                child: const Text('Mover'),
              ),
            ]),
        ]),
      ),
    );
  }

  /// Choosing where it goes: a label read, or an element tapped and one of
  /// its levels.
  List<Widget> _destination(WarehouseMap map, _Pending pending, TextTheme text, Color muted) {
    final target = _target;
    return [
      Card(
        child: ListTile(
          leading: Icon(pending.isSwap ? Icons.swap_horiz : Icons.open_with),
          title: Text(pending.isSwap ? 'Intercambiar ${pending.from.code}' : _itemText(pending.item!)),
          subtitle: Text(pending.isSwap ? 'con otra ubicación' : 'desde ${pending.from.code}'),
          trailing: TextButton(onPressed: _cancel, child: const Text('Cancelar')),
        ),
      ),
      const SizedBox(height: 12),
      Text('¿A dónde? Lee la etiqueta del destino, o tócalo en el plano y elige el nivel.',
          style: text.bodyMedium?.copyWith(color: muted)),
      const SizedBox(height: 12),
      CodeInput(label: 'Etiqueta o código del destino', onRead: _read, enabled: !_busy),
      const SizedBox(height: 12),
      ..._modeSwitch(map),
      PlanView(
          map: map,
          marked: {pending.from.element.id},
          colors: _byExpiry ? expiryColors(map) : const {},
          selected: target?.id,
          onTap: (element) => setState(() => _target = element)),
      ..._legend(map),
      if (target != null) ...[
        const SizedBox(height: 12),
        Text(target.code, style: text.titleMedium),
        const SizedBox(height: 4),
        for (final spot in target.spots)
          if (spot.labelId != pending.from.labelId)
            Card(
              child: ListTile(
                title: Text(spot.code),
                subtitle: Text(map.held(spot.labelId).isEmpty
                    ? 'Vacía'
                    : map.held(spot.labelId).map((one) => '${one.sku} ${quantityText(one.quantity)} u.').join(', ')),
                trailing: FilledButton(style: _beside, onPressed: _busy ? null : () => _to(spot), child: const Text('Aquí')),
              ),
            ),
      ],
    ];
  }
}
