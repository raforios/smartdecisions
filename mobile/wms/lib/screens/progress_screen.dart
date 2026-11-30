import 'package:flutter/material.dart';

import '../api.dart';

/// How far the initial load is: per product and lot, what VENDER sent,
/// what was found, what is still to place and what was found beyond it.
class ProgressScreen extends StatelessWidget {
  final Warehouse warehouse;
  final Map<String, dynamic> load;

  const ProgressScreen({super.key, required this.warehouse, required this.load});

  static String _number(num value) =>
      value == value.roundToDouble() ? value.toInt().toString() : value.toStringAsFixed(3);

  @override
  Widget build(BuildContext context) {
    final lines = (load['lines'] as List).cast<Map<String, dynamic>>();
    return Scaffold(
      appBar: AppBar(title: Text('${warehouse.code} · avance')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Wrap(spacing: 12, runSpacing: 12, children: [
          _Figure('Envió VENDER', _number(load['expected'] as num)),
          _Figure('Encontrado', _number(load['found'] as num)),
          _Figure('Salió antes', _number(load['taken_out'] as num)),
          _Figure('Por ubicar', _number(load['to_place'] as num)),
          _Figure('De más', _number(load['surplus'] as num)),
        ]),
        const SizedBox(height: 16),
        if (lines.isEmpty) const Text('Este almacén no tiene carga inicial de VENDER.'),
        for (final line in lines)
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${line['sku']} · ${line['name'] ?? ''}'),
            subtitle: Text('Lote ${line['lot'] ?? '—'} · encontrado ${_number(line['found'] as num)} '
                'de ${_number(line['expected'] as num)}'),
            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
              Text('faltan ${_number(line['to_place'] as num)}'),
              if ((line['surplus'] as num) > 0) Text('de más ${_number(line['surplus'] as num)}'),
            ]),
          ),
      ]),
    );
  }
}

/// One figure of the progress.
class _Figure extends StatelessWidget {
  final String label;
  final String value;

  const _Figure(this.label, this.value);

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: Theme.of(context).textTheme.labelMedium),
          Text(value, style: Theme.of(context).textTheme.titleLarge),
        ]),
      ),
    );
  }
}
