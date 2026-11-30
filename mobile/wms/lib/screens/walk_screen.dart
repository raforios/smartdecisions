import 'package:flutter/material.dart';

import '../api.dart';
import '../texts.dart';
import '../widgets/code_input.dart';
import 'associate_dialog.dart';
import 'progress_screen.dart';

/// One thing registered in this walk, to see what was just done.
class _Registered {
  final String location;
  final String sku;
  final String? lot;
  final double quantity;
  final double toPlace;

  const _Registered(this.location, this.sku, this.lot, this.quantity, this.toPlace);
}

/// The walk of a warehouse that already works: read the location, read the
/// product, choose its lot, write how many and confirm. The location stays
/// for the next product until another one is read.
class WalkScreen extends StatefulWidget {
  final Warehouse warehouse;
  final VoidCallback onBack;
  final VoidCallback onSignOut;

  const WalkScreen({super.key, required this.warehouse, required this.onBack, required this.onSignOut});

  @override
  State<WalkScreen> createState() => _WalkScreenState();
}

class _WalkScreenState extends State<WalkScreen> {
  ReadCode? _location;
  Map<String, dynamic>? _product;
  Map<String, dynamic>? _load;
  String? _lot;
  bool _noLot = false;
  bool _busy = false;
  final _quantity = TextEditingController();
  final _otherLot = TextEditingController();
  final _quantityFocus = FocusNode();
  final List<_Registered> _done = [];

  @override
  void initState() {
    super.initState();
    _refreshLoad();
  }

  @override
  void dispose() {
    _quantity.dispose();
    _otherLot.dispose();
    _quantityFocus.dispose();
    super.dispose();
  }

  Future<void> _refreshLoad() async {
    try {
      final load = await WmsApi.initialLoad(widget.warehouse.id);
      if (mounted) setState(() => _load = load);
    } on ApiError catch (error) {
      _fail(error, 'No se pudo leer la carga inicial.');
    }
  }

  void _say(String text, {bool error = false}) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(
          content: Text(text),
          backgroundColor: error ? Theme.of(context).colorScheme.error : null));
  }

  void _fail(ApiError error, String fallback) {
    if (error.signedOut) {
      widget.onSignOut();
      return;
    }
    _say(errorText(error.code, fallback), error: true);
  }

  /// The lots of a product still to place in the initial load.
  List<Map<String, dynamic>> _lotsOf(String sku) => ((_load?['lines'] as List?) ?? [])
      .cast<Map<String, dynamic>>()
      .where((line) => line['sku'] == sku && (line['to_place'] as num) > 0)
      .toList();

  Future<void> _readLocation(ReadValue read) async {
    setState(() => _busy = true);
    try {
      final found = await WmsApi.read(read.value);
      if (!found.isLocation) {
        _say('Eso no es una ubicación: lee la etiqueta de la ubicación.', error: true);
      } else if (found.warehouseId != widget.warehouse.id) {
        _say('Esa ubicación es de otro almacén.', error: true);
      } else {
        setState(() {
          _location = found;
          _product = null;
        });
      }
    } on ApiError catch (error) {
      _fail(error, 'No se pudo leer el código.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _readProduct(ReadValue read) async {
    setState(() => _busy = true);
    try {
      final found = await WmsApi.read(read.value);
      if (found.isLocation) {
        // Another location read: the walk moves on to it.
        if (found.warehouseId == widget.warehouse.id) {
          setState(() {
            _location = found;
            _product = null;
          });
          _say('Ubicación ${found.locationCode}.');
        } else {
          _say('Esa ubicación es de otro almacén.', error: true);
        }
      } else if (found.isProduct) {
        _choose(found.product!);
      } else if (mounted) {
        final product = await showDialog<Map<String, dynamic>>(
            context: context, builder: (_) => AssociateDialog(read: read));
        if (product != null) _choose(product);
      }
    } on ApiError catch (error) {
      _fail(error, 'No se pudo leer el código.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _choose(Map<String, dynamic> product) {
    final lots = _lotsOf(product['sku'] as String);
    setState(() {
      _product = product;
      _lot = lots.length == 1 ? lots.first['lot'] as String? : null;
      _noLot = lots.length == 1 && lots.first['lot'] == null;
      _otherLot.clear();
      _quantity.clear();
    });
    // The lot is usually the one VENDER sent: what follows is how many. Asked
    // after the frame, once the product's field that held the focus is gone.
    WidgetsBinding.instance.addPostFrameCallback((_) => _quantityFocus.requestFocus());
  }

  Future<void> _confirm() async {
    final product = _product!;
    final quantity = double.tryParse(_quantity.text.replaceAll(',', '.'));
    if (quantity == null || quantity <= 0) {
      _say('Escribe la cantidad encontrada.', error: true);
      return;
    }
    final lot = _noLot ? null : (_lot ?? (_otherLot.text.trim().isEmpty ? null : _otherLot.text.trim()));
    if (!_noLot && lot == null) {
      _say('Elige el lote, escríbelo o marca «Sin lote».', error: true);
      return;
    }
    final packages = product['presentation'] == 'PACKAGE';
    setState(() => _busy = true);
    try {
      final result = await WmsApi.found(
          labelId: _location!.labelId!,
          sku: product['sku'] as String,
          lot: lot,
          units: packages ? 0 : quantity,
          packages: packages ? quantity : 0);
      setState(() {
        _done.insert(0, _Registered(result['code'] as String, result['sku'] as String,
            result['lot'] as String?, (result['quantity'] as num).toDouble(),
            (result['to_place'] as num).toDouble()));
        _product = null;
      });
      _say('Registrado: ${_number(result['quantity'] as num)} u. en ${result['code']}.');
      await _refreshLoad();
    } on ApiError catch (error) {
      _fail(error, 'No se pudo registrar.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  static String _number(num value) =>
      value == value.roundToDouble() ? value.toInt().toString() : value.toStringAsFixed(3);

  Widget _productForm() {
    final product = _product!;
    final lots = _lotsOf(product['sku'] as String);
    final packages = product['presentation'] == 'PACKAGE';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('${product['sku']} · ${product['name'] ?? ''}',
              style: Theme.of(context).textTheme.titleMedium),
          Text(packages ? 'Leído por paquete (${product['factor']} u. cada uno)' : 'Leído por unidad'),
          const SizedBox(height: 12),
          if (lots.isNotEmpty) ...[
            const Text('Lote (de la carga inicial)'),
            Wrap(spacing: 8, children: [
              for (final line in lots)
                ChoiceChip(
                  label: Text('${line['lot'] ?? 'Sin lote'} · faltan ${_number(line['to_place'] as num)} u.'),
                  selected: !_noLot && _lot == line['lot'] || (_noLot && line['lot'] == null),
                  onSelected: (_) => setState(() {
                    _lot = line['lot'] as String?;
                    _noLot = line['lot'] == null;
                    _otherLot.clear();
                  }),
                ),
            ]),
          ] else
            const Text('Ese producto no tiene nada por ubicar: lo que registres queda como sobrante.'),
          const SizedBox(height: 8),
          TextField(
            controller: _otherLot,
            enabled: !_noLot,
            decoration: const InputDecoration(labelText: 'Otro lote', border: OutlineInputBorder()),
            onChanged: (_) => setState(() => _lot = null),
          ),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: _noLot,
            title: const Text('Sin lote'),
            onChanged: (value) => setState(() {
              _noLot = value ?? false;
              if (_noLot) _lot = null;
            }),
          ),
          TextField(
            controller: _quantity,
            focusNode: _quantityFocus,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(
                labelText: packages ? 'Paquetes encontrados' : 'Unidades encontradas',
                border: const OutlineInputBorder()),
            onSubmitted: (_) => _confirm(),
          ),
          const SizedBox(height: 12),
          Row(children: [
            OutlinedButton(onPressed: _busy ? null : () => setState(() => _product = null), child: const Text('Cancelar')),
            const SizedBox(width: 8),
            Expanded(
              child: FilledButton.icon(
                onPressed: _busy ? null : _confirm,
                icon: const Icon(Icons.check),
                label: const Text('Registrar'),
              ),
            ),
          ]),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final load = _load;
    final expected = (load?['expected'] as num?) ?? 0;
    final advanced = load == null || expected == 0
        ? 0
        : (((load['found'] as num) + (load['taken_out'] as num)) / expected * 100).clamp(0, 100).round();
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('${widget.warehouse.code} · carga inicial'),
        actions: [
          IconButton(
            tooltip: 'Avance',
            icon: const Icon(Icons.insights),
            onPressed: load == null
                ? null
                : () => Navigator.of(context).push(MaterialPageRoute(
                    builder: (_) => ProgressScreen(warehouse: widget.warehouse, load: load))),
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(16), children: [
          if (load != null)
            Text(expected == 0
                ? 'Este almacén no tiene carga inicial de VENDER.'
                : 'Avance $advanced % · por ubicar ${_number(load['to_place'] as num)} u.'),
          const SizedBox(height: 12),
          if (_location == null)
            CodeInput(label: 'Lee la ubicación', onRead: _readLocation, enabled: !_busy)
          else ...[
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.place),
              title: Text(_location!.locationCode ?? ''),
              subtitle: const Text('Ubicación'),
              trailing: TextButton(
                  onPressed: _busy ? null : () => setState(() {
                        _location = null;
                        _product = null;
                      }),
                  child: const Text('Cambiar')),
            ),
            if (_product == null)
              CodeInput(label: 'Lee el producto', onRead: _readProduct, enabled: !_busy)
            else
              _productForm(),
          ],
          if (_done.isNotEmpty) ...[
            const SizedBox(height: 24),
            Text('Lo último registrado', style: Theme.of(context).textTheme.titleSmall),
            for (final one in _done.take(10))
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text('${one.sku}${one.lot != null ? ' · ${one.lot}' : ''} · ${_number(one.quantity)} u.'),
                subtitle: Text('${one.location} · quedan por ubicar ${_number(one.toPlace)} u.'),
              ),
          ],
        ]),
      ),
    );
  }
}
