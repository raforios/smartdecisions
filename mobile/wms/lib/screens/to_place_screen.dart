import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../warehouse_map.dart';
import '../widgets/plan_view.dart';

/// What the initial load still has to place, product by product and lot by
/// lot, to choose one first and then go find it. Each one shows where the
/// WMS already holds that product, the same lot first: usually the rest is
/// nearby. Choosing one returns it to the walk, which asks for the location.
class ToPlaceScreen extends StatefulWidget {
  final MapSource source;
  final Map<String, dynamic> load;

  const ToPlaceScreen({super.key, required this.source, required this.load});

  @override
  State<ToPlaceScreen> createState() => _ToPlaceScreenState();
}

class _ToPlaceScreenState extends State<ToPlaceScreen> {
  final _filter = TextEditingController();
  WarehouseMap? _map;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_map == null) _loadMap();
  }

  @override
  void dispose() {
    _filter.dispose();
    super.dispose();
  }

  /// The plan and stock, for where each product already is. Without them
  /// the list still works.
  Future<void> _loadMap() async {
    try {
      final map = await widget.source.get(context, fresh: true);
      if (mounted) setState(() => _map = map);
    } on ApiError {
      // Only the hints of where it already is are missing.
    }
  }

  List<Map<String, dynamic>> get _lines {
    final wanted = _filter.text.trim().toUpperCase();
    final lines = (widget.load['lines'] as List)
        .cast<Map<String, dynamic>>()
        .where((line) => (line['to_place'] as num) > 0)
        .where((line) =>
            wanted.isEmpty ||
            (line['sku'] as String).toUpperCase().contains(wanted) ||
            ((line['name'] as String?) ?? '').toUpperCase().contains(wanted) ||
            ((line['lot'] as String?) ?? '').toUpperCase().contains(wanted))
        .toList();
    lines.sort((a, b) => (b['to_place'] as num).compareTo(a['to_place'] as num));
    return lines;
  }

  Future<void> _open(Map<String, dynamic> line) async {
    final chosen = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _LineSheet(line: line, map: _map),
    );
    if (chosen == true && mounted) Navigator.of(context).pop(line);
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final lines = _lines;
    return Scaffold(
      appBar: AppBar(title: Text('Por ubicar en ${widget.source.warehouse.code}')),
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
          Text('Elige un producto y ve a buscarlo', style: text.titleLarge),
          const SizedBox(height: 4),
          Text('Al elegirlo, el recorrido te pide la ubicación donde lo encontraste y la cantidad.',
              style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
          const SizedBox(height: 12),
          TextField(
            controller: _filter,
            decoration: const InputDecoration(labelText: 'Buscar por SKU, nombre o lote', prefixIcon: Icon(Icons.search)),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 16),
          if (lines.isEmpty)
            Text(_filter.text.isEmpty ? 'No falta ubicar nada de la carga inicial.' : 'Nada coincide con la búsqueda.',
                style: text.bodyLarge),
          for (final line in lines) ...[
            Card(
              clipBehavior: Clip.antiAlias,
              child: ListTile(
                contentPadding: const EdgeInsets.fromLTRB(16, 6, 12, 6),
                title: Text(line['sku'] as String, style: text.titleMedium),
                subtitle: Text(
                    '${line['name'] ?? ''}\n${line['lot'] != null ? 'Lote ${line['lot']}' : 'Sin lote'}',
                    style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                isThreeLine: true,
                trailing: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                  Text(quantityText(line['to_place'] as num), style: text.titleLarge?.copyWith(color: scheme.primary)),
                  Text('u. faltan', style: text.bodySmall?.copyWith(color: scheme.onSurfaceVariant)),
                ]),
                onTap: () => _open(line),
              ),
            ),
            const SizedBox(height: 10),
          ],
        ]),
      ),
    );
  }
}

/// A product and lot to place: how much is missing, where the WMS already
/// holds it, and the button that takes it to the walk.
class _LineSheet extends StatelessWidget {
  final Map<String, dynamic> line;
  final WarehouseMap? map;

  const _LineSheet({required this.line, required this.map});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final sku = line['sku'] as String;
    final lot = line['lot'] as String?;
    final known = map;
    final where = known?.holding(sku, lot: lot) ?? const <Spot>[];
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
        child: ListView(shrinkWrap: true, padding: const EdgeInsets.fromLTRB(20, 0, 20, 20), children: [
          Text(sku, style: text.headlineSmall),
          if (line['name'] != null) Text(line['name'] as String, style: text.bodyLarge),
          const SizedBox(height: 4),
          Text('${lot != null ? 'Lote $lot' : 'Sin lote'} · faltan ${quantityText(line['to_place'] as num)} u. '
              'de ${quantityText(line['expected'] as num)} que envió VENDER',
              style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
          const SizedBox(height: 16),
          Text('Dónde ya está en el almacén', style: text.titleMedium),
          const SizedBox(height: 6),
          if (known == null)
            Text('No se pudo leer el almacén: busca el producto recorriendo.',
                style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant))
          else if (where.isEmpty)
            Text('Todavía no se encontró en ninguna ubicación: es el primero que registras.',
                style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant))
          else ...[
            for (final spot in where.take(6))
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Row(children: [
                  Icon(Icons.place_outlined, size: 18, color: scheme.primary),
                  const SizedBox(width: 6),
                  Expanded(child: Text(spot.code, style: text.bodyLarge)),
                  Text(_there(known, spot, sku, lot), style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                ]),
              ),
            const SizedBox(height: 8),
            PlanView(map: known, marked: {for (final spot in where) spot.element.id}),
          ],
          const SizedBox(height: 20),
          FilledButton.icon(
            onPressed: () => Navigator.of(context).pop(true),
            icon: const Icon(Icons.qr_code_scanner),
            label: const Text('Ubicar este producto'),
          ),
        ]),
      ),
    );
  }

  /// How much of the product a location holds, and whether it is this lot.
  static String _there(WarehouseMap map, Spot spot, String sku, String? lot) {
    final items = map.held(spot.labelId).where((item) => item.sku == sku);
    final units = items.fold<double>(0, (sum, item) => sum + item.quantity);
    final same = items.any((item) => item.lot == lot);
    return '${quantityText(units)} u.${same ? '' : ', otro lote'}';
  }
}
