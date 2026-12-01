import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';
import '../map_source.dart';
import '../texts.dart';
import '../warehouse_map.dart';
import '../widgets/code_input.dart';
import '../widgets/notice.dart';
import '../widgets/plan_view.dart';
import '../widgets/retry.dart';
import '../widgets/spot_list.dart';

/// What there is in a place of the warehouse: the start of a location's
/// code gives every location under it, empty ones too — an aisle gives its
/// elements, an element its levels, a level only itself. A label read
/// gives its location. Searching a product —its code, part of its name or
/// its barcode— gives the locations that hold it, also on the plan.
class SearchScreen extends StatefulWidget {
  final MapSource source;
  final VoidCallback onBack;
  final VoidCallback onSignOut;

  const SearchScreen({super.key, required this.source, required this.onBack, required this.onSignOut});

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> {
  WarehouseMap? _map;
  String? _error;
  String? _written;
  List<SpotGroup> _found = const [];
  bool _onPlan = false;
  bool _byProduct = false;

  /// The products that answer what was written, when more than one does.
  List<StockItem> _choices = const [];

  /// The product whose locations are shown.
  StockItem? _product;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_map == null && _error == null) _load();
  }

  Future<void> _load({bool fresh = false}) async {
    setState(() => _error = null);
    try {
      final map = await widget.source.get(context, fresh: fresh);
      if (!mounted) return;
      setState(() {
        _map = map;
        if (_written != null) _found = _answer(map, _written!);
      });
    } on ApiError catch (error) {
      if (error.signedOut) {
        widget.onSignOut();
        return;
      }
      if (mounted) setState(() => _error = errorText(error.code, 'No se pudo leer el almacén. Revisa la conexión.'));
    }
  }

  /// A label read is its location; anything else, the start of codes.
  static List<SpotGroup> _answer(WarehouseMap map, String written) {
    final spot = map.spot(written);
    if (spot != null) return [SpotGroup(spot.element, [spot])];
    return map.search(written);
  }

  void _search(ReadValue read) {
    final map = _map;
    if (map == null) return;
    if (_byProduct) {
      _searchProduct(map, read.value);
      return;
    }
    setState(() {
      _written = read.value;
      _found = _answer(map, read.value);
    });
  }

  /// A product by its code or name among what the warehouse holds; else a
  /// barcode the WMS knows, whose product may not be here.
  Future<void> _searchProduct(WarehouseMap map, String written) async {
    var matches = map.findProducts(written);
    if (matches.isEmpty) {
      try {
        final read = await WmsApi.read(written);
        final sku = read.isProduct ? (read.product?['sku'] as String?) : null;
        if (sku != null) matches = map.findProducts(sku);
      } on ApiError catch (error) {
        if (error.signedOut) {
          widget.onSignOut();
          return;
        }
      }
    }
    if (!mounted) return;
    setState(() {
      _written = written;
      _choices = matches.length > 1 ? matches : const [];
      _choose(map, matches.length == 1 ? matches.single : null);
    });
  }

  void _choose(WarehouseMap map, StockItem? product) {
    _product = product;
    _found = product == null ? const [] : map.holdingGroups(product.sku);
  }

  /// How to search, with codes of this warehouse: each client codes its
  /// locations its own way.
  static String _hint(WarehouseMap map) {
    final element = map.elements.where((one) => one.spots.length > 1).firstOrNull ??
        map.elements.where((one) => one.spots.isNotEmpty).firstOrNull;
    if (element == null) return 'Escribe el comienzo del código de la ubicación, o lee su etiqueta.';
    return 'Escribe el comienzo del código: ${element.code} muestra ese elemento nivel por nivel, '
        '${element.spots.first.code} solo esa ubicación, y menos letras, todo lo que está debajo. '
        'También puedes leer la etiqueta.';
  }

  String _productSummary(WarehouseMap map, StockItem product) {
    final spots = _found.fold<int>(0, (sum, one) => sum + one.spots.length);
    final name = product.name == null ? '' : '${product.name} · ';
    return '$name${quantityText(map.unitsOf(product.sku))} u. en '
        '${spots == 1 ? '1 ubicación' : '$spots ubicaciones'}';
  }

  String _summary() {
    final spots = _found.fold<int>(0, (sum, one) => sum + one.spots.length);
    final empty = _found.fold<int>(
        0, (sum, one) => sum + one.spots.where((spot) => _map!.held(spot.labelId).isEmpty).length);
    final elements = _found.length == 1 ? '1 elemento' : '${_found.length} elementos';
    final where = spots == 1 ? '1 ubicación' : '$spots ubicaciones';
    return '$elements, $where, $empty ${empty == 1 ? 'vacía' : 'vacías'}';
  }

  @override
  Widget build(BuildContext context) {
    final map = _map;
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('Buscar en ${widget.source.warehouse.code}'),
        actions: [
          IconButton(
              tooltip: 'Leer de nuevo el almacén', icon: const Icon(Icons.refresh), onPressed: () => _load(fresh: true)),
        ],
      ),
      body: SafeArea(
        child: _error != null
            ? RetryMessage(text: _error!, onRetry: _load)
            : map == null
                ? const Center(child: CircularProgressIndicator())
                : ListView(padding: const EdgeInsets.fromLTRB(20, 16, 20, 32), children: [
                    SegmentedButton<bool>(
                      segments: const [
                        ButtonSegment(value: false, label: Text('Ubicación'), icon: Icon(Icons.place_outlined)),
                        ButtonSegment(value: true, label: Text('Producto'), icon: Icon(Icons.inventory_2_outlined)),
                      ],
                      selected: {_byProduct},
                      onSelectionChanged: (chosen) => setState(() {
                        _byProduct = chosen.first;
                        _written = null;
                        _found = const [];
                        _choices = const [];
                        _product = null;
                      }),
                    ),
                    const SizedBox(height: 16),
                    Text(_byProduct ? '¿Dónde está este producto?' : '¿Qué hay en este lugar?', style: text.titleLarge),
                    const SizedBox(height: 4),
                    Text(
                        _byProduct
                            ? 'Escribe el código o parte del nombre del producto, o lee su código de barras.'
                            : _hint(map),
                        style: text.bodyMedium?.copyWith(color: muted)),
                    const SizedBox(height: 12),
                    CodeInput(
                        key: ValueKey(_byProduct),
                        label: _byProduct ? 'Producto' : 'Código de la ubicación',
                        onRead: _search),
                    const SizedBox(height: 20),
                    if (_byProduct && _choices.isNotEmpty && _product == null) ...[
                      Text('Varios productos coinciden con «$_written»: elige uno.', style: text.bodyLarge),
                      const SizedBox(height: 8),
                      for (final one in _choices)
                        Card(
                          child: ListTile(
                            title: Text(one.sku, style: const TextStyle(fontWeight: FontWeight.w700)),
                            subtitle: one.name == null ? null : Text(one.name!),
                            trailing: Text('${quantityText(map.unitsOf(one.sku))} u.'),
                            onTap: () => setState(() => _choose(map, one)),
                          ),
                        ),
                    ] else if (_byProduct && _written != null && _product == null)
                      Notice(
                          kind: NoticeKind.error,
                          text: 'Ningún producto guardado en ${map.code} coincide con «$_written».',
                          detail: 'Revisa el código o el nombre; si es un producto nuevo, todavía no tiene ubicación.')
                    else if (!_byProduct && _written != null && _found.isEmpty)
                      Notice(
                          kind: NoticeKind.error,
                          text: 'Ninguna ubicación de ${map.code} empieza con «$_written».',
                          detail: 'Revisa el código: los de este almacén empiezan con ${map.code}.')
                    else if (_written != null) ...[
                      Row(children: [
                        Expanded(
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(_product?.sku ?? WarehouseMap.plain(_written!), style: text.headlineSmall),
                            Text(_product == null ? _summary() : _productSummary(map, _product!),
                                style: text.bodyMedium?.copyWith(color: muted)),
                          ]),
                        ),
                        IconButton.filledTonal(
                          tooltip: _onPlan ? 'Ocultar el plano' : 'Ver en el plano',
                          icon: Icon(_onPlan ? Icons.map : Icons.map_outlined),
                          onPressed: () => setState(() => _onPlan = !_onPlan),
                        ),
                      ]),
                      const SizedBox(height: 12),
                      if (_onPlan) ...[
                        PlanView(map: map, marked: {for (final one in _found) one.element.id}),
                        const SizedBox(height: 12),
                      ],
                      for (final group in _found) ...[
                        SpotList(map: map, group: group, folded: _found.length > 3),
                        const SizedBox(height: 10),
                      ],
                    ],
                  ]),
      ),
    );
  }
}
