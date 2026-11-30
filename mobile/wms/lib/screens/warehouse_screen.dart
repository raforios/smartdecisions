import 'package:flutter/material.dart';

import '../api.dart';
import '../texts.dart';

/// The warehouses the user sees: the walk is made in one of them.
class WarehouseScreen extends StatefulWidget {
  final ValueChanged<Warehouse> onChosen;
  final VoidCallback onSignOut;

  const WarehouseScreen({super.key, required this.onChosen, required this.onSignOut});

  @override
  State<WarehouseScreen> createState() => _WarehouseScreenState();
}

class _WarehouseScreenState extends State<WarehouseScreen> {
  late Future<List<Warehouse>> _warehouses = WmsApi.warehouses();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Elige el almacén'), actions: [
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
          if (warehouses.isEmpty) {
            return const Center(child: Text('Tu usuario todavía no trabaja en ningún almacén.'));
          }
          return ListView.separated(
            itemCount: warehouses.length,
            separatorBuilder: (_, _) => const Divider(height: 1),
            itemBuilder: (context, index) {
              final one = warehouses[index];
              return ListTile(
                title: Text('${one.code} · ${one.name}'),
                subtitle: Text('${one.facility} · ${one.inUse ? 'en uso' : 'en construcción'}'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => widget.onChosen(one),
              );
            },
          );
        },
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
