import 'package:flutter/material.dart';

import '../api.dart';
import '../texts.dart';

/// The warehouses the user sees: the walk is made in one of them.
class WarehouseScreen extends StatefulWidget {
  final ValueChanged<Warehouse> onChosen;
  final VoidCallback onHelp;
  final VoidCallback onSignOut;

  const WarehouseScreen(
      {super.key, required this.onChosen, required this.onHelp, required this.onSignOut});

  @override
  State<WarehouseScreen> createState() => _WarehouseScreenState();
}

class _WarehouseScreenState extends State<WarehouseScreen> {
  late Future<List<Warehouse>> _warehouses = WmsApi.warehouses();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Almacenes'), actions: [
        IconButton(tooltip: 'Cómo se hace el recorrido', icon: const Icon(Icons.help_outline), onPressed: widget.onHelp),
        IconButton(tooltip: 'Salir', icon: const Icon(Icons.logout), onPressed: widget.onSignOut),
      ]),
      body: FutureBuilder<List<Warehouse>>(
        future: _warehouses,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            final error = snapshot.error;
            if (error is ApiError && error.signedOut) {
              WidgetsBinding.instance.addPostFrameCallback((_) => widget.onSignOut());
            }
            return _Retry(
              text: errorText(error is ApiError ? error.code : null,
                  'No se pudieron leer los almacenes. Revisa la conexión.'),
              onRetry: () => setState(() => _warehouses = WmsApi.warehouses()),
            );
          }
          final warehouses = snapshot.data!;
          final text = Theme.of(context).textTheme;
          return ListView(padding: const EdgeInsets.all(20), children: [
            Text('¿Qué almacén vas a recorrer?', style: text.headlineSmall),
            const SizedBox(height: 6),
            Text('Elige el almacén donde estás ahora.',
                style: text.bodyLarge?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)),
            const SizedBox(height: 20),
            if (warehouses.isEmpty)
              const Text('Tu usuario todavía no trabaja en ningún almacén. Pide al encargado que te agregue '
                  'desde el portal.'),
            for (final one in warehouses) ...[
              _WarehouseCard(warehouse: one, onTap: () => widget.onChosen(one)),
              const SizedBox(height: 12),
            ],
          ]);
        },
      ),
    );
  }
}

/// A warehouse to choose: its code big, where it is, and whether it is
/// already in use.
class _WarehouseCard extends StatelessWidget {
  final Warehouse warehouse;
  final VoidCallback onTap;

  const _WarehouseCard({required this.warehouse, required this.onTap});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final tone = warehouse.inUse ? scheme.secondary : scheme.onSurfaceVariant;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 8, 16),
          child: Row(children: [
            Container(
              width: 56,
              height: 56,
              alignment: Alignment.center,
              decoration: BoxDecoration(color: scheme.primaryContainer, borderRadius: BorderRadius.circular(10)),
              child: Icon(Icons.warehouse_outlined, color: scheme.onPrimaryContainer, size: 30),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Flexible(child: Text(warehouse.code, style: text.titleLarge)),
                  const SizedBox(width: 10),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    decoration: BoxDecoration(
                        color: tone.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(20)),
                    child: Text(warehouse.inUse ? 'En uso' : 'En construcción',
                        style: text.bodySmall?.copyWith(color: tone, fontWeight: FontWeight.w600)),
                  ),
                ]),
                Text(warehouse.name, style: text.bodyLarge),
                const SizedBox(height: 4),
                Row(children: [
                  Icon(Icons.place_outlined, size: 16, color: scheme.onSurfaceVariant),
                  const SizedBox(width: 4),
                  Flexible(
                    child: Text(warehouse.facility, style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                  ),
                ]),
              ]),
            ),
            Icon(Icons.chevron_right, color: scheme.onSurfaceVariant),
          ]),
        ),
      ),
    );
  }
}

/// A message with the button that tries again.
class _Retry extends StatelessWidget {
  final String text;
  final VoidCallback onRetry;

  const _Retry({required this.text, required this.onRetry});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(text, textAlign: TextAlign.center),
          const SizedBox(height: 12),
          OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Reintentar')),
        ]),
      ),
    );
  }
}
