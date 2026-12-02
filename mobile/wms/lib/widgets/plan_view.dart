import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../warehouse_map.dart';

/// The colours of the expiry lights, the portal's, readable outdoors too.
const lightColors = {
  ExpiryLight.green: Color(0xFF58A96F),
  ExpiryLight.yellow: Color(0xFFE8C547),
  ExpiryLight.red: Color(0xFFCF4B44),
};

/// An element without a dated lot, on the expiry plan.
const noLightColor = Color(0xFFE4E9F0);

/// Each element of a plan in the light of what expires first in it.
Map<int, Color> expiryColors(WarehouseMap map) =>
    {for (final one in map.elements) one.id: lightColors[map.elementLight(one)] ?? noLightColor};

/// The two ways to see a plan: as it is, or by expiry.
class PlanModeSwitch extends StatelessWidget {
  final bool byExpiry;
  final ValueChanged<bool> onChanged;

  const PlanModeSwitch({super.key, required this.byExpiry, required this.onChanged});

  @override
  Widget build(BuildContext context) => SegmentedButton<bool>(
        segments: const [
          ButtonSegment(value: false, label: Text('Plano'), icon: Icon(Icons.map_outlined)),
          ButtonSegment(value: true, label: Text('Vencimientos'), icon: Icon(Icons.event_busy)),
        ],
        selected: {byExpiry},
        onSelectionChanged: (chosen) => onChanged(chosen.first),
      );
}

/// The warehouse's plan, seen from above as the portal draws it: walls,
/// aisles, elements and doors. Some elements may be marked (what a search
/// or a product answers), numbered (the stops of an order, in the order to
/// walk them) or painted a colour of their own (the expiry plan). Pinch to
/// zoom, drag to move, tap an element to see it.
class PlanView extends StatelessWidget {
  final WarehouseMap map;
  final Set<int> marked;
  final Map<int, int> numbered;
  final Map<int, Color> colors;
  final int? selected;
  final ValueChanged<PlanElement>? onTap;

  const PlanView(
      {super.key,
      required this.map,
      this.marked = const {},
      this.numbered = const {},
      this.colors = const {},
      this.selected,
      this.onTap});

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return LayoutBuilder(builder: (context, box) {
      final width = box.maxWidth;
      final scale = width / math.max(map.width, 1);
      final height = math.max(map.length, 1) * scale;
      return ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: ColoredBox(
          color: scheme.surfaceContainerLow,
          child: InteractiveViewer(
            maxScale: 6,
            child: GestureDetector(
              onTapUp: onTap == null
                  ? null
                  : (details) {
                      final element = map.elementAt(details.localPosition / scale);
                      if (element != null) onTap!(element);
                    },
              child: CustomPaint(
                size: Size(width, height),
                painter: _PlanPainter(map, scale, marked, numbered, colors, selected, scheme),
              ),
            ),
          ),
        ),
      );
    });
  }
}

class _PlanPainter extends CustomPainter {
  final WarehouseMap map;
  final double scale;
  final Set<int> marked;
  final Map<int, int> numbered;
  final Map<int, Color> colors;
  final int? selected;
  final ColorScheme scheme;

  _PlanPainter(this.map, this.scale, this.marked, this.numbered, this.colors, this.selected, this.scheme);

  /// A rectangle in metres, turned on its centre, drawn in pixels.
  void _turned(Canvas canvas, Rect box, double degrees, void Function(Rect drawn) draw) {
    final drawn = Rect.fromLTWH(box.left * scale, box.top * scale, box.width * scale, box.height * scale);
    canvas.save();
    canvas.translate(drawn.center.dx, drawn.center.dy);
    canvas.rotate(degrees * math.pi / 180);
    canvas.translate(-drawn.center.dx, -drawn.center.dy);
    draw(drawn);
    canvas.restore();
  }

  /// A text centred on a point; kept whole inside the plan when `within` is given.
  void _text(Canvas canvas, String text, Offset centre, double size, Color color,
      {FontWeight? weight, Size? within}) {
    final painter = TextPainter(
      text: TextSpan(text: text, style: TextStyle(fontSize: size, color: color, fontWeight: weight)),
      textDirection: TextDirection.ltr,
    )..layout();
    var at = centre - Offset(painter.width / 2, painter.height / 2);
    if (within != null) {
      at = Offset(at.dx.clamp(2, math.max(2, within.width - painter.width - 2)).toDouble(),
          at.dy.clamp(2, math.max(2, within.height - painter.height - 2)).toDouble());
    }
    painter.paint(canvas, at);
  }

  @override
  void paint(Canvas canvas, Size size) {
    final ink = scheme.onSurface;
    if (map.outline.length > 2) {
      final walls = Path()..addPolygon([for (final point in map.outline) point * scale], true);
      canvas.drawPath(walls, Paint()..color = Colors.white);
      canvas.drawPath(walls, Paint()
        ..color = ink
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2);
    }
    for (final aisle in map.aisles) {
      _turned(canvas, aisle.box, aisle.rotationDeg, (drawn) {
        canvas.drawRect(drawn, Paint()..color = scheme.primaryContainer.withValues(alpha: 0.45));
      });
    }
    for (final opening in map.openings) {
      canvas.drawLine(opening.from * scale, opening.to * scale, Paint()
        ..color = opening.loadingDoor ? scheme.secondary : scheme.outline
        ..strokeWidth = opening.loadingDoor ? 6 : 4
        ..strokeCap = StrokeCap.round);
    }
    final hasMarks = marked.isNotEmpty || numbered.isNotEmpty;
    for (final element in map.elements) {
      final isMarked = marked.contains(element.id) || numbered.containsKey(element.id);
      final isSelected = element.id == selected;
      final own = colors[element.id];
      final fill = isSelected
          ? scheme.onPrimaryContainer
          : isMarked
              ? scheme.primary
              : own ?? (hasMarks ? const Color(0xFFDCE0E5) : const Color(0xFFC3CBD5));
      _turned(canvas, element.box, element.rotationDeg, (drawn) {
        final shape = RRect.fromRectAndRadius(drawn, const Radius.circular(2));
        canvas.drawRRect(shape, Paint()..color = fill);
        if (isSelected) {
          canvas.drawRRect(shape.inflate(2), Paint()
            ..color = scheme.secondary
            ..style = PaintingStyle.stroke
            ..strokeWidth = 3);
        }
      });
      final short = element.code.startsWith(map.code) ? element.code.substring(map.code.length) : element.code;
      final number = numbered[element.id];
      if (number != null) {
        final centre = element.centre * scale;
        canvas.drawCircle(centre, 11, Paint()..color = scheme.secondary);
        canvas.drawCircle(centre, 11, Paint()
          ..color = Colors.white
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2);
        _text(canvas, '$number', centre, 12, Colors.white, weight: FontWeight.w700);
      } else {
        final room = math.max(element.box.width, element.box.height) * scale;
        if (room >= 34) {
          _text(canvas, short, element.centre * scale, math.min(11, room / 5),
              isMarked || isSelected
                  ? Colors.white
                  : own != null
                      ? ink
                      : ink.withValues(alpha: hasMarks ? 0.45 : 0.8),
              weight: FontWeight.w600);
        }
      }
    }
    if (map.openings.any((one) => one.loadingDoor)) {
      _text(canvas, 'Puerta de carga', map.start * scale + const Offset(0, -12), 10, scheme.secondary,
          weight: FontWeight.w700, within: size);
    }
  }

  @override
  bool shouldRepaint(covariant _PlanPainter old) =>
      old.map != map || old.scale != scale || old.marked != marked || old.numbered != numbered ||
      old.colors != colors || old.selected != selected;
}
