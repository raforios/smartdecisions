import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../brand.dart';

/// How far the initial load is: per product and lot, what VENDER sent,
/// what was found, what is still to place and what was found beyond it.
class ProgressScreen extends StatelessWidget {
  final Warehouse warehouse;
  final Map<String, dynamic> load;

  const ProgressScreen({super.key, required this.warehouse, required this.load});


  @override
  Widget build(BuildContext context) {
    final lines = (load['lines'] as List).cast<Map<String, dynamic>>();
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final expected = load['expected'] as num;
    final share = placedShare(expected, load['to_place'] as num);
    return Scaffold(
      appBar: AppBar(title: Text('Avance de ${warehouse.code}')),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        Text('${(share * 100).round()} % ubicado', style: text.headlineSmall),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(6),
          child: LinearProgressIndicator(
              value: share, minHeight: 12, color: scheme.secondary, backgroundColor: scheme.primaryContainer),
        ),
        const SizedBox(height: 20),
        GridView.count(
          crossAxisCount: 2,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          mainAxisSpacing: 10,
          crossAxisSpacing: 10,
          childAspectRatio: 2.2,
          children: [
            _Figure('Por ubicar', quantityText(load['to_place'] as num), scheme.primary),
            _Figure('Encontrado', quantityText(load['found'] as num), scheme.secondary),
            _Figure('Envió VENDER', quantityText(expected), scheme.onSurface),
            _Figure('Salió antes de ubicarse', quantityText(load['taken_out'] as num), scheme.onSurfaceVariant),
            if ((load['surplus'] as num) > 0)
              _Figure('De más, diferencia', quantityText(load['surplus'] as num), Brand.surplus),
          ],
        ),
        const SizedBox(height: 24),
        Text('Por producto y lote, en unidades', style: text.titleMedium),
        const SizedBox(height: 8),
        if (lines.isEmpty) const Text('Este almacén no tiene carga inicial de VENDER.'),
        for (final line in lines) ...[_Line(line), const SizedBox(height: 10)],
      ]),
    );
  }
}

/// One figure of the progress, its number big.
class _Figure extends StatelessWidget {
  final String label;
  final String value;
  final Color color;

  const _Figure(this.label, this.value, this.color);

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
          Text(value, style: text.headlineSmall?.copyWith(color: color)),
          Text(label, style: text.bodyMedium, maxLines: 1, overflow: TextOverflow.ellipsis),
        ]),
      ),
    );
  }
}

/// A product and lot: how much of what VENDER sent was found.
class _Line extends StatelessWidget {
  final Map<String, dynamic> line;

  const _Line(this.line);

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final expected = line['expected'] as num;
    final surplus = line['surplus'] as num;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('${line['sku']}  ${line['name'] ?? ''}', style: text.titleMedium),
          Text('Lote ${line['lot'] ?? 'sin lote'}', style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
          const SizedBox(height: 10),
          if (expected > 0)
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                  value: placedShare(expected, line['to_place'] as num),
                  minHeight: 8,
                  color: scheme.secondary,
                  backgroundColor: scheme.primaryContainer),
            ),
          const SizedBox(height: 6),
          Text(
              expected > 0
                  ? 'Encontrado ${quantityText(line['found'] as num)} de '
                      '${quantityText(expected)}, faltan ${quantityText(line['to_place'] as num)}'
                  : 'VENDER no lo envió',
              style: text.bodyMedium),
          if (surplus > 0)
            Text('${quantityText(surplus)} u. de más, quedan como diferencia',
                style: text.bodyMedium?.copyWith(color: Brand.surplus, fontWeight: FontWeight.w600)),
        ]),
      ),
    );
  }
}
