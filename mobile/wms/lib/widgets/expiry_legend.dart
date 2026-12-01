import 'package:flutter/material.dart';

import '../warehouse_map.dart';
import 'plan_view.dart';

/// What each colour of the expiry plan means, with the company's days.
class ExpiryLegend extends StatelessWidget {
  final ExpiryRanges ranges;

  const ExpiryLegend({super.key, required this.ranges});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme.bodyMedium;
    final yellowFrom = ranges.redDays + 1;
    final entries = [
      (lightColors[ExpiryLight.green]!, 'Más de ${ranges.greenDays} días'),
      (
        lightColors[ExpiryLight.yellow]!,
        yellowFrom == ranges.greenDays ? '${ranges.greenDays} días' : '$yellowFrom a ${ranges.greenDays} días'
      ),
      (lightColors[ExpiryLight.red]!, '${ranges.redDays} días o menos, o vencido'),
      (noLightColor, 'Sin vencimiento'),
    ];
    return Wrap(spacing: 16, runSpacing: 8, children: [
      for (final (color, label) in entries)
        Row(mainAxisSize: MainAxisSize.min, children: [
          Container(
              width: 16,
              height: 16,
              decoration: BoxDecoration(
                  color: color,
                  borderRadius: BorderRadius.circular(3),
                  border: Border.all(color: Colors.black26))),
          const SizedBox(width: 6),
          Text(label, style: text),
        ]),
    ]);
  }
}
