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


/// The expiry of what is taken from a stop: its date and the days it has
/// left, in the colour of its light; only the date without the ranges.
class ExpiryChip extends StatelessWidget {
  final String date;
  final ExpiryRanges? ranges;

  const ExpiryChip({super.key, required this.date, required this.ranges});

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme.bodyMedium;
    final days = ExpiryRanges.daysLeft(date, DateTime.now());
    final light = (ranges == null || days == null) ? null : ranges!.lightOf(days);
    final left = days == null
        ? ''
        : days < 0
            ? '\nvencido hace ${-days} ${days == -1 ? 'día' : 'días'}'
            : days == 0
                ? '\nvence hoy'
                : '\n$days ${days == 1 ? 'día' : 'días'}';
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
          color: (lightColors[light] ?? noLightColor).withValues(alpha: 0.22),
          borderRadius: BorderRadius.circular(6),
          border: Border(left: BorderSide(color: lightColors[light] ?? noLightColor, width: 5))),
      child: Text('Vence $date$left',
          textAlign: TextAlign.right, style: text?.copyWith(fontWeight: FontWeight.w600)),
    );
  }
}
