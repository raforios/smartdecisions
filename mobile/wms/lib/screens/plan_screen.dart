import 'package:flutter/material.dart';

import '../api.dart';
import '../map_source.dart';
import '../texts.dart';
import '../warehouse_map.dart';
import '../widgets/expiry_legend.dart';
import '../widgets/plan_view.dart';
import '../widgets/retry.dart';
import '../widgets/spot_list.dart';

/// The warehouse's plan, to find the way by what one sees around: tap an
/// element and its levels show what they hold. Seen by expiry, each element
/// takes the light of its lot that expires first, against the company's
/// ranges.
class PlanScreen extends StatefulWidget {
  final MapSource source;
  final VoidCallback onBack;
  final VoidCallback onSignOut;

  const PlanScreen({super.key, required this.source, required this.onBack, required this.onSignOut});

  @override
  State<PlanScreen> createState() => _PlanScreenState();
}

class _PlanScreenState extends State<PlanScreen> {
  WarehouseMap? _map;
  String? _error;
  PlanElement? _selected;
  bool _byExpiry = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_map == null && _error == null) _load();
  }

  Future<void> _load({bool fresh = false}) async {
    setState(() => _error = null);
    try {
      final map = await widget.source.get(context, fresh: fresh);
      if (mounted) {
        setState(() {
          _map = map;
          _selected = null;
        });
      }
    } on ApiError catch (error) {
      if (error.signedOut) {
        widget.onSignOut();
        return;
      }
      if (mounted) setState(() => _error = errorText(error.code, 'No se pudo leer el plano. Revisa la conexión.'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final map = _map;
    final selected = _selected;
    final text = Theme.of(context).textTheme;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(tooltip: 'Almacenes', icon: const Icon(Icons.arrow_back), onPressed: widget.onBack),
        title: Text('Plano de ${widget.source.warehouse.code}'),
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
                    Text(map.elements.isEmpty ? 'Este almacén todavía no tiene elementos en su plano.'
                        : 'Ubícate por lo que ves a tu alrededor y toca un estante para ver qué guarda. '
                            'Con dos dedos acercas el plano.',
                        style: text.bodyMedium?.copyWith(color: muted)),
                    const SizedBox(height: 12),
                    if (map.ranges != null) ...[
                      SegmentedButton<bool>(
                        segments: const [
                          ButtonSegment(value: false, label: Text('Plano'), icon: Icon(Icons.map_outlined)),
                          ButtonSegment(value: true, label: Text('Vencimientos'), icon: Icon(Icons.event_busy)),
                        ],
                        selected: {_byExpiry},
                        onSelectionChanged: (chosen) => setState(() => _byExpiry = chosen.first),
                      ),
                      const SizedBox(height: 12),
                    ],
                    PlanView(
                        map: map,
                        colors: _byExpiry
                            ? {for (final one in map.elements) one.id: lightColors[map.elementLight(one)] ?? noLightColor}
                            : const {},
                        selected: selected?.id,
                        onTap: (element) => setState(() => _selected = element)),
                    if (_byExpiry && map.ranges != null) ...[
                      const SizedBox(height: 10),
                      ExpiryLegend(ranges: map.ranges!),
                    ],
                    const SizedBox(height: 16),
                    if (selected != null)
                      SpotList(key: ValueKey(selected.id), map: map, group: SpotGroup(selected, selected.spots))
                    else if (map.elements.isNotEmpty)
                      Text('Ningún elemento elegido.', style: text.bodyLarge?.copyWith(color: muted)),
                  ]),
      ),
    );
  }
}
