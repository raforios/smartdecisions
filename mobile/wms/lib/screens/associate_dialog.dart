import 'package:flutter/material.dart';

import '../api.dart';
import '../texts.dart';
import '../widgets/code_input.dart';

/// A code nobody knows: the user finds its product in the catalog and says
/// whether the code is of a unit or a package. From then on the code is read
/// as that product, in this walk and in every later one.
class AssociateDialog extends StatefulWidget {
  final ReadValue read;

  const AssociateDialog({super.key, required this.read});

  @override
  State<AssociateDialog> createState() => _AssociateDialogState();
}

class _AssociateDialogState extends State<AssociateDialog> {
  late final Future<List<Map<String, dynamic>>> _catalog = WmsApi.products();
  final _search = TextEditingController();
  Map<String, dynamic>? _chosen;
  String _presentation = 'UNIT';
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final product = _chosen!;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await WmsApi.addCode(product['product_id'] as int, widget.read.value, _presentation, widget.read.kind);
      if (!mounted) return;
      Navigator.of(context).pop({
        'product_id': product['product_id'],
        'sku': product['sku'],
        'name': product['name'],
        'factor': product['factor'],
        'presentation': _presentation,
      });
    } on ApiError catch (error) {
      setState(() => _error = errorText(error.code, 'No se pudo asociar el código.'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Código desconocido'),
      content: SizedBox(
        width: 420,
        child: FutureBuilder<List<Map<String, dynamic>>>(
          future: _catalog,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const SizedBox(height: 120, child: Center(child: CircularProgressIndicator()));
            }
            if (snapshot.hasError) return const Text('No se pudo leer el catálogo.');
            final text = _search.text.trim().toLowerCase();
            final matches = snapshot.data!
                .where((one) => text.isEmpty ||
                    '${one['sku']} ${one['name'] ?? ''}'.toLowerCase().contains(text))
                .take(30)
                .toList();
            return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text('«${widget.read.value}» no es de ningún producto. Búscalo y asócialo.'),
              const SizedBox(height: 12),
              TextField(
                controller: _search,
                decoration: const InputDecoration(
                    labelText: 'Código o nombre del producto', border: OutlineInputBorder()),
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: 8),
              SizedBox(
                height: 220,
                child: RadioGroup<int>(
                  groupValue: _chosen?['product_id'] as int?,
                  onChanged: (id) => setState(
                      () => _chosen = matches.firstWhere((one) => one['product_id'] == id)),
                  child: ListView(children: [
                    for (final one in matches)
                      RadioListTile<int>(
                        dense: true,
                        value: one['product_id'] as int,
                        title: Text(one['sku'] as String),
                        subtitle: one['name'] == null ? null : Text(one['name'] as String),
                      ),
                  ]),
                ),
              ),
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'UNIT', label: Text('Es de una unidad')),
                  ButtonSegment(value: 'PACKAGE', label: Text('Es de un paquete')),
                ],
                selected: {_presentation},
                onSelectionChanged: (value) => setState(() => _presentation = value.first),
              ),
              if (_error != null) ...[
                const SizedBox(height: 8),
                Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ],
            ]);
          },
        ),
      ),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(
            onPressed: _busy || _chosen == null ? null : _save,
            child: Text(_busy ? 'Asociando…' : 'Asociar')),
      ],
    );
  }
}
