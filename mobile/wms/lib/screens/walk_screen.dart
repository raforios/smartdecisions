import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../texts.dart';
import '../widgets/code_input.dart';
import '../widgets/notice.dart';
import '../widgets/quantity_dialogs.dart';
import '../widgets/reauth_dialog.dart';
import '../widgets/step_track.dart';
import 'associate_dialog.dart';
import 'progress_screen.dart';
import 'to_place_screen.dart';

/// One thing registered in this walk, to see what was just done and to
/// correct it if it was a mistake.
class _Registered {
  final String labelId;
  final String location;
  final String sku;
  final String? lot;
  final double quantity;
  double toPlace;
  double surplus;
  double takenBack = 0;

  _Registered(this.labelId, this.location, this.sku, this.lot, this.quantity, this.toPlace, this.surplus);

  double get standing => quantity - takenBack;
}

/// The walk of a warehouse that already works: read the location, read the
/// product, choose its lot, write how many and confirm. The location stays
/// for the next product until another one is read. The product may also be
/// chosen first, from the list of what is still to place; then the walk
/// asks for the location where it was found.
class WalkScreen extends StatefulWidget {
  final MapSource source;
  final VoidCallback onBack;
  final VoidCallback onHelp;
  final VoidCallback onSignOut;

  const WalkScreen(
      {super.key, required this.source, required this.onBack, required this.onHelp, required this.onSignOut});

  @override
  State<WalkScreen> createState() => _WalkScreenState();
}

class _WalkScreenState extends State<WalkScreen> {
  Warehouse get _warehouse => widget.source.warehouse;

  ReadCode? _location;
  Map<String, dynamic>? _product;
  Map<String, dynamic>? _load;
  String? _lot;
  bool _noLot = false;
  bool _busy = false;
  // The product came from the list: it stays when the location is read.
  bool _fromList = false;
  // What the last action left on screen: what was registered, or why not.
  Widget? _notice;
  final _quantity = TextEditingController();
  final _otherLot = TextEditingController();
  final _quantityFocus = FocusNode();
  final _productFocus = FocusNode();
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
    _productFocus.dispose();
    super.dispose();
  }

  Future<void> _refreshLoad() async {
    try {
      final load = await _call(() => WmsApi.initialLoad(_warehouse.id));
      if (mounted) setState(() => _load = load);
    } on ApiError catch (error) {
      _fail(error, 'No se pudo leer la carga inicial.');
    }
  }

  void _say(String text, {bool error = false, String? detail}) {
    if (error) HapticFeedback.vibrate();
    setState(() => _notice = Notice(
        kind: error ? NoticeKind.error : NoticeKind.hint, text: text, detail: detail));
  }

  /// A request to the WMS that survives a session running out.
  Future<T> _call<T>(Future<T> Function() request) => withSession(context, request);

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
      final found = await _call(() => WmsApi.read(read.value));
      if (!found.isLocation) {
        _say('Eso no es una ubicación: lee la etiqueta de la ubicación.', error: true);
      } else if (found.warehouseId != _warehouse.id) {
        _say('Esa ubicación es de otro almacén.', error: true);
      } else {
        setState(() {
          _location = found;
          if (!_fromList) _product = null;
          _notice = null;
        });
        // A product chosen from the list: what follows is how many.
        if (_product != null) {
          WidgetsBinding.instance.addPostFrameCallback((_) => _quantityFocus.requestFocus());
        }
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
      final found = await _call(() => WmsApi.read(read.value));
      if (found.isLocation) {
        // Another location read: the walk moves on to it.
        if (found.warehouseId == _warehouse.id) {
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
      _notice = null;
      _fromList = false;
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

  /// The list of what is still to place: the product chosen there waits
  /// for its location, counted in units.
  Future<void> _chooseFromList(Map<String, dynamic> load) async {
    final line = await Navigator.of(context).push<Map<String, dynamic>>(
        MaterialPageRoute(builder: (_) => ToPlaceScreen(source: widget.source, load: load)));
    if (line == null || !mounted) return;
    setState(() {
      _notice = null;
      _fromList = true;
      _product = {'sku': line['sku'], 'name': line['name'], 'presentation': 'UNIT', 'factor': 1};
      _lot = line['lot'] as String?;
      _noLot = line['lot'] == null;
      _otherLot.clear();
      _quantity.clear();
    });
    if (_location != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _quantityFocus.requestFocus());
    }
  }

  /// What is still to place of a product and lot, in units.
  double _leftOf(String sku, String? lot) => ((_load?['lines'] as List?) ?? [])
      .cast<Map<String, dynamic>>()
      .where((line) => line['sku'] == sku && line['lot'] == lot)
      .fold<double>(0, (sum, line) => sum + (line['to_place'] as num));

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
    final sku = product['sku'] as String;
    final units = packages ? quantity * (product['factor'] as num) : quantity;
    // More than what is still to place: a difference only if the walker says so.
    final left = _leftOf(sku, lot);
    var surplus = false;
    if (units - left > 0.0005) {
      surplus = await confirmSurplus(context, sku: sku, lot: lot, left: left, units: units);
      if (!surplus) {
        WidgetsBinding.instance.addPostFrameCallback((_) => _quantityFocus.requestFocus());
        return;
      }
    }
    setState(() => _busy = true);
    final labelId = _location!.labelId!;
    try {
      Future<Map<String, dynamic>> send(bool confirmed) => _call(() => WmsApi.found(
          labelId: labelId,
          sku: sku,
          lot: lot,
          units: packages ? 0 : quantity,
          packages: packages ? quantity : 0,
          confirmSurplus: confirmed));
      Map<String, dynamic> result;
      try {
        result = await send(surplus);
      } on ApiError catch (error) {
        // Someone else registered meanwhile: what is left is less than shown.
        if (error.code != 'SURPLUS_NOT_CONFIRMED' || !mounted) rethrow;
        await _refreshLoad();
        if (!mounted) return;
        if (!await confirmSurplus(context, sku: sku, lot: lot, left: _leftOf(sku, lot), units: units)) return;
        result = await send(true);
      }
      setState(() {
        _done.insert(0, _Registered(labelId, result['code'] as String, result['sku'] as String,
            result['lot'] as String?, (result['quantity'] as num).toDouble(),
            (result['to_place'] as num).toDouble(), (result['surplus'] as num).toDouble()));
        _product = null;
        _fromList = false;
        // Ready for the next read at once: the progress refreshes behind.
        _busy = false;
        _notice = Notice(
            kind: NoticeKind.done,
            text: 'Registrado: ${quantityText(result['quantity'] as num)} u. en ${result['code']}',
            detail: _left(_done.first));
      });
      // Back to the product's field, for the next product of this location.
      WidgetsBinding.instance.addPostFrameCallback((_) => _productFocus.requestFocus());
      HapticFeedback.mediumImpact();
      SystemSound.play(SystemSoundType.click);
      unawaited(_refreshLoad());
    } on ApiError catch (error) {
      _fail(error, 'No se pudo registrar.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Takes back what was registered by mistake: it is to place again.
  Future<void> _takeBack(_Registered one) async {
    final units = await askTakeBack(context, sku: one.sku, location: one.location, registered: one.standing);
    if (units == null || !mounted) return;
    setState(() => _busy = true);
    try {
      final result = await _call(
          () => WmsApi.takeBack(labelId: one.labelId, sku: one.sku, lot: one.lot, units: units));
      setState(() {
        one.takenBack += units;
        one.toPlace = (result['to_place'] as num).toDouble();
        one.surplus = (result['surplus'] as num).toDouble();
        _notice = Notice(
            kind: NoticeKind.done,
            text: 'Corregido: ${quantityText(units)} u. menos en ${one.location}',
            detail: _left(one));
      });
      unawaited(_refreshLoad());
    } on ApiError catch (error) {
      _fail(error, 'No se pudo corregir.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// What stays of that product and lot after a registration.
  static String _left(_Registered one, {bool withSku = true}) {
    final lot = one.lot != null ? 'lote ${one.lot}' : 'sin lote';
    final what = withSku ? '${one.sku}, $lot' : '${lot[0].toUpperCase()}${lot.substring(1)}';
    if (one.surplus > 0 && one.toPlace == 0) return '$what: ${quantityText(one.surplus)} u. de más, quedan como diferencia';
    return '$what: quedan ${quantityText(one.toPlace)} u. por ubicar';
  }


  /// Step 3: the lot and how many, for the product read.
  Widget _quantityStep() {
    final product = _product!;
    final lots = _lotsOf(product['sku'] as String);
    final packages = product['presentation'] == 'PACKAGE';
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('¿Cuántos hay?', style: text.titleLarge),
      const SizedBox(height: 12),
      if (lots.isNotEmpty) ...[
        Text(lots.length == 1 ? 'Lote que envió VENDER' : 'Elige el lote', style: text.bodyMedium),
        const SizedBox(height: 6),
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final line in lots)
            ChoiceChip(
              labelPadding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
              label: Text('${line['lot'] ?? 'Sin lote'}, faltan ${quantityText(line['to_place'] as num)} u.',
                  style: text.bodyLarge),
              selected: !_noLot && _lot == line['lot'] || (_noLot && line['lot'] == null),
              onSelected: (_) => setState(() {
                _lot = line['lot'] as String?;
                _noLot = line['lot'] == null;
                _otherLot.clear();
              }),
            ),
        ]),
      ] else
        Notice(
            kind: NoticeKind.hint,
            text: 'VENDER no envió nada por ubicar de este producto.',
            detail: 'Lo que registres queda como diferencia.'),
      const SizedBox(height: 12),
      TextField(
        controller: _otherLot,
        enabled: !_noLot,
        decoration: const InputDecoration(labelText: 'Otro lote', helperText: 'Si el lote de la caja es otro'),
        onChanged: (_) => setState(() => _lot = null),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _noLot,
        title: const Text('El producto no tiene lote'),
        onChanged: (value) => setState(() {
          _noLot = value ?? false;
          if (_noLot) _lot = null;
        }),
      ),
      TextField(
        controller: _quantity,
        focusNode: _quantityFocus,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        style: text.headlineSmall,
        decoration: InputDecoration(
            labelText: packages ? 'Paquetes encontrados' : 'Unidades encontradas',
            helperText: packages ? 'Cada paquete trae ${quantityText(product['factor'] as num)} u.' : null,
            suffixText: packages ? 'paq.' : 'u.'),
        onSubmitted: (_) => _confirm(),
      ),
      const SizedBox(height: 16),
      FilledButton.icon(
        onPressed: _busy ? null : _confirm,
        style: FilledButton.styleFrom(backgroundColor: scheme.secondary),
        icon: const Icon(Icons.check),
        label: Text(_busy ? 'Registrando…' : 'Registrar'),
      ),
      const SizedBox(height: 8),
      TextButton(
          onPressed: _busy
              ? null
              : () => setState(() {
                    _product = null;
                    _fromList = false;
                  }),
          child: const Text('Leer otro producto')),
    ]);
  }

  /// A step already done: what it read, and the way to change it.
  Widget _doneStep(String label, String value, {String? detail, VoidCallback? onChange}) {
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Row(children: [
      Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: text.bodyMedium?.copyWith(color: muted)),
          Text(value, style: text.titleLarge),
          if (detail != null) Text(detail, style: text.bodyMedium?.copyWith(color: muted)),
        ]),
      ),
      if (onChange != null) TextButton(onPressed: _busy ? null : onChange, child: const Text('Cambiar')),
    ]);
  }

  /// A step still ahead: only its name, quiet.
  Widget _aheadStep(String label) => Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text(label,
            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                color: Theme.of(context).colorScheme.onSurfaceVariant, fontWeight: FontWeight.w500)),
      );

  /// How far the initial load is, and the way to its detail.
  Widget _progress(Map<String, dynamic> load) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final expected = (load['expected'] as num?) ?? 0;
    if (expected == 0) {
      return const Notice(
          kind: NoticeKind.hint,
          text: 'VENDER todavía no envió la carga inicial de este almacén.',
          detail: 'El recorrido empieza cuando llegue.');
    }
    final share = placedShare(expected, load['to_place'] as num);
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: () => _openProgress(load),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: Text('${quantityText(load['to_place'] as num)} u. por ubicar', style: text.titleMedium)),
            Text('${(share * 100).round()} %', style: text.titleMedium?.copyWith(color: scheme.secondary)),
          ]),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(6),
            child: LinearProgressIndicator(
                value: share, minHeight: 10, color: scheme.secondary, backgroundColor: scheme.primaryContainer),
          ),
        ]),
      ),
    );
  }

  void _openProgress(Map<String, dynamic> load) => Navigator.of(context)
      .push(MaterialPageRoute(builder: (_) => ProgressScreen(warehouse: _warehouse, load: load)));

  @override
  Widget build(BuildContext context) {
    final load = _load;
    final product = _product;
    final text = Theme.of(context).textTheme;
    final locationState = _location == null ? TrackState.current : TrackState.done;
    final productState =
        product != null ? TrackState.done : (_location == null ? TrackState.ahead : TrackState.current);
    final ready = product != null && _location != null;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('Recorrido de ${_warehouse.code}'),
        actions: [
          IconButton(tooltip: 'Cómo se hace el recorrido', icon: const Icon(Icons.help_outline), onPressed: widget.onHelp),
          IconButton(
              tooltip: 'Avance',
              icon: const Icon(Icons.insights),
              onPressed: load == null ? null : () => _openProgress(load)),
        ],
      ),
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
          if (load != null) _progress(load) else const LinearProgressIndicator(),
          if (load != null && ((load['to_place'] as num?) ?? 0) > 0) ...[
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _busy ? null : () => _chooseFromList(load),
              icon: const Icon(Icons.checklist),
              label: const Text('Elegir de la lista por ubicar'),
            ),
          ],
          const SizedBox(height: 20),
          if (_notice != null) ...[_notice!, const SizedBox(height: 20)],
          TrackStep(
            number: 1,
            state: locationState,
            child: _location == null
                ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    Text(product != null ? 'Lee la etiqueta donde está ${product['sku']}' : 'Lee la etiqueta de la ubicación',
                        style: text.titleLarge),
                    const SizedBox(height: 12),
                    CodeInput(label: 'Ubicación', onRead: _readLocation, enabled: !_busy),
                  ])
                : _doneStep('Ubicación', _location!.locationCode ?? '',
                    onChange: () => setState(() {
                          _location = null;
                          if (!_fromList) _product = null;
                          _notice = null;
                        })),
          ),
          TrackStep(
            number: 2,
            state: productState,
            child: switch (productState) {
              TrackState.ahead => _aheadStep('Lee el producto'),
              TrackState.current => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text('Lee el producto', style: text.titleLarge),
                  const SizedBox(height: 12),
                  CodeInput(label: 'Producto', onRead: _readProduct, enabled: !_busy, focusNode: _productFocus),
                ]),
              TrackState.done => _doneStep(product!['sku'] as String, product['name'] as String? ?? '',
                  detail: _fromList
                      ? 'Elegido de la lista, en unidades'
                      : product['presentation'] == 'PACKAGE'
                          ? 'Leído por paquete de ${quantityText(product['factor'] as num)} u.'
                          : 'Leído por unidad',
                  onChange: () => setState(() {
                        _product = null;
                        _fromList = false;
                      })),
            },
          ),
          TrackStep(
            number: 3,
            state: ready ? TrackState.current : TrackState.ahead,
            last: true,
            child: ready ? _quantityStep() : _aheadStep('Escribe cuántos hay'),
          ),
          if (_done.isNotEmpty) ...[
            const SizedBox(height: 28),
            Text('Registrado en este recorrido', style: text.titleMedium),
            const SizedBox(height: 4),
            for (final one in _done.take(10))
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(one.standing > 0 ? Icons.check_circle_outline : Icons.undo,
                    color: Theme.of(context).colorScheme.secondary),
                title: Text(one.takenBack == 0
                    ? '${quantityText(one.quantity)} u. de ${one.sku} en ${one.location}'
                    : '${quantityText(one.standing)} u. de ${one.sku} en ${one.location} '
                        '(${quantityText(one.takenBack)} corregidas)'),
                subtitle: Text(_left(one, withSku: false)),
                trailing: one.standing > 0
                    ? TextButton(onPressed: _busy ? null : () => _takeBack(one), child: const Text('Corregir'))
                    : null,
              ),
          ],
        ]),
      ),
    );
  }
}
