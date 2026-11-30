import 'package:flutter/material.dart';

import '../format.dart';
import '../warehouse_map.dart';

/// An element and, level by level, what each of its locations holds: each
/// product with its lot and units, or «Vacía».
class SpotList extends StatelessWidget {
  final WarehouseMap map;
  final SpotGroup group;

  /// Shows only the element's code and a summary until it is opened.
  final bool folded;

  const SpotList({super.key, required this.map, required this.group, this.folded = false});

  /// How many of the locations hold nothing.
  int get _empty => group.spots.where((one) => map.held(one.labelId).isEmpty).length;

  String get _summary {
    final count = group.spots.length;
    final empty = _empty;
    final where = count == 1 ? '1 ubicación' : '$count ubicaciones';
    if (empty == 0) return where;
    if (empty == count) return '$where, ${count == 1 ? 'vacía' : 'todas vacías'}';
    return '$where, $empty ${empty == 1 ? 'vacía' : 'vacías'}';
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final levels = [for (final spot in group.spots) _Level(map: map, spot: spot)];
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          initiallyExpanded: !folded,
          title: Text(group.element.code, style: text.titleLarge),
          subtitle: Text(_summary, style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
          childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          children: levels,
        ),
      ),
    );
  }
}

/// One location: its code and level, and what it holds.
class _Level extends StatelessWidget {
  final WarehouseMap map;
  final Spot spot;

  const _Level({required this.map, required this.spot});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    final items = map.held(spot.labelId);
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(
          width: 44,
          padding: const EdgeInsets.symmetric(vertical: 6),
          alignment: Alignment.center,
          decoration: BoxDecoration(
              color: items.isEmpty ? scheme.surfaceContainerHighest : scheme.primaryContainer,
              borderRadius: BorderRadius.circular(8)),
          child: Text('N${spot.level}',
              style: text.titleMedium?.copyWith(
                  color: items.isEmpty ? scheme.onSurfaceVariant : scheme.onPrimaryContainer)),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(spot.code, style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
            if (items.isEmpty)
              Text('Vacía', style: text.bodyLarge?.copyWith(color: scheme.onSurfaceVariant))
            else
              for (final item in items)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Expanded(
                      child: Text.rich(TextSpan(children: [
                        TextSpan(text: item.sku, style: const TextStyle(fontWeight: FontWeight.w700)),
                        if (item.name != null) TextSpan(text: '  ${item.name}'),
                        TextSpan(
                            text: '\n${item.lot != null ? 'Lote ${item.lot}' : 'Sin lote'}'
                                '${item.expiryDate != null ? ', vence ${_date(item.expiryDate!)}' : ''}',
                            style: TextStyle(color: scheme.onSurfaceVariant)),
                      ])),
                    ),
                    const SizedBox(width: 8),
                    Text('${quantityText(item.quantity)} u.', style: text.titleMedium),
                  ]),
                ),
          ]),
        ),
      ]),
    );
  }

  /// A date of the calendar as people write it here: day/month/year.
  static String _date(String iso) {
    final parts = iso.split('-');
    return parts.length == 3 ? '${parts[2]}/${parts[1]}/${parts[0]}' : iso;
  }
}
