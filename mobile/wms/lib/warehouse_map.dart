import 'dart:math' as math;
import 'dart:ui';

/// A product and lot in a location, in units.
class StockItem {
  final String sku;
  final String? name;
  final String? lot;
  final String? expiryDate;
  final double quantity;

  const StockItem(this.sku, this.name, this.lot, this.expiryDate, this.quantity);

  factory StockItem.fromJson(Map<String, dynamic> json) => StockItem(json['sku'] as String,
      json['name'] as String?, json['lot'] as String?, json['expiry_date'] as String?,
      (json['quantity'] as num).toDouble());
}

/// The days that split a company's expiry lights: more than [greenDays] to
/// expire is green, [redDays] or fewer red, between them yellow.
class ExpiryRanges {
  final int greenDays;
  final int redDays;

  const ExpiryRanges(this.greenDays, this.redDays);

  factory ExpiryRanges.fromJson(Map<String, dynamic> json) =>
      ExpiryRanges(json['green_days'] as int, json['red_days'] as int);

  /// The days from [today] to an expiry written YYYY-MM-DD; negative when
  /// it already expired, null when it cannot be read.
  static int? daysLeft(String date, DateTime today) {
    final expiry = DateTime.tryParse(date.length >= 10 ? date.substring(0, 10) : date);
    if (expiry == null) return null;
    final from = DateTime.utc(today.year, today.month, today.day);
    return DateTime.utc(expiry.year, expiry.month, expiry.day).difference(from).inDays;
  }

  /// The light of some days to expire, as the WMS gives it to a location:
  /// beyond [greenDays] green, within it yellow, [redDays] or fewer red.
  ExpiryLight lightOf(int days) =>
      days <= redDays ? ExpiryLight.red : (days <= greenDays ? ExpiryLight.yellow : ExpiryLight.green);
}

/// How near what a location holds is to expiring, as the WMS answers it.
enum ExpiryLight { green, yellow, red }

ExpiryLight? _lightOf(Object? value) => switch (value) {
      'GREEN' => ExpiryLight.green,
      'YELLOW' => ExpiryLight.yellow,
      'RED' => ExpiryLight.red,
      _ => null,
    };

/// A location: one level of an element, with the label printed on it.
class Spot {
  final String labelId;
  final String code;
  final int level;
  final PlanElement element;

  Spot(this.labelId, this.code, this.level, this.element);
}

/// A rack, shelf, pallet or floor area on the plan, in metres, turned on
/// its centre.
class PlanElement {
  final int id;
  final String code;
  final int? aisleId;
  final Rect box;
  final double rotationDeg;
  final List<Spot> spots = [];

  PlanElement(this.id, this.code, this.aisleId, this.box, this.rotationDeg);

  Offset get centre => box.center;
}

/// An aisle on the plan, drawn under its elements.
class PlanAisle {
  final int id;
  final String name;
  final Rect box;
  final double rotationDeg;

  const PlanAisle(this.id, this.name, this.box, this.rotationDeg);
}

/// A door or a window on a wall of the plan, from one end to the other.
class PlanOpening {
  final String kind;
  final Offset from;
  final Offset to;

  const PlanOpening(this.kind, this.from, this.to);

  bool get loadingDoor => kind == 'LOADING_DOOR';
  Offset get middle => Offset((from.dx + to.dx) / 2, (from.dy + to.dy) / 2);
}

/// The elements of a search and, in each, the locations that answer it.
class SpotGroup {
  final PlanElement element;
  final List<Spot> spots;

  const SpotGroup(this.element, this.spots);
}

/// A warehouse as the WMS describes it: its plan in metres, its elements
/// and locations, and what each location holds.
class WarehouseMap {
  final String code;
  final double width;
  final double length;
  final List<Offset> outline;
  final List<PlanAisle> aisles;
  final List<PlanElement> elements;
  final List<PlanOpening> openings;
  /// The company's expiry ranges, when the WMS gives them.
  final ExpiryRanges? ranges;
  final Map<String, List<StockItem>> _held;
  final Map<String, ExpiryLight> _lights;
  final Map<String, Spot> _byLabel;

  WarehouseMap._(this.code, this.width, this.length, this.outline, this.aisles, this.elements,
      this.openings, this.ranges, this._held, this._lights, this._byLabel);

  /// From the WMS's layout and stock of the same warehouse.
  factory WarehouseMap.from(Map<String, dynamic> layout, List<Map<String, dynamic>> stock,
      {ExpiryRanges? ranges}) {
    final plan = layout['plan'] as Map<String, dynamic>;
    final outline = [
      for (final point in (plan['outline'] as List).cast<Map<String, dynamic>>())
        Offset((point['x'] as num).toDouble(), (point['y'] as num).toDouble())
    ];
    Rect box(Map<String, dynamic> one) => Rect.fromLTWH((one['pos_x_m'] as num).toDouble(),
        (one['pos_y_m'] as num).toDouble(), (one['width_m'] as num).toDouble(), (one['length_m'] as num).toDouble());
    final aisles = [
      for (final one in (layout['aisles'] as List).cast<Map<String, dynamic>>())
        PlanAisle(one['aisle_id'] as int, one['name'] as String? ?? 'Pasillo ${one['number']}', box(one),
            (one['rotation_deg'] as num).toDouble())
    ];
    final byLabel = <String, Spot>{};
    final elements = <PlanElement>[];
    for (final one in (layout['elements'] as List).cast<Map<String, dynamic>>()) {
      final element = PlanElement(one['element_id'] as int, one['code'] as String, one['aisle_id'] as int?,
          box(one), (one['rotation_deg'] as num).toDouble());
      for (final spot in (one['locations'] as List).cast<Map<String, dynamic>>()) {
        final made = Spot(spot['label_id'] as String, spot['code'] as String, spot['level'] as int, element);
        element.spots.add(made);
        byLabel[made.labelId] = made;
      }
      element.spots.sort((a, b) => a.level.compareTo(b.level));
      elements.add(element);
    }
    final openings = <PlanOpening>[];
    for (final one in (layout['openings'] as List).cast<Map<String, dynamic>>()) {
      final wall = one['wall'] as int;
      if (outline.length < 2 || wall < 1 || wall > outline.length) continue;
      final start = outline[wall - 1];
      final end = outline[wall % outline.length];
      final side = end - start;
      if (side.distance == 0) continue;
      final along = side / side.distance;
      final offset = (one['offset_m'] as num).toDouble();
      final width = (one['width_m'] as num).toDouble();
      openings.add(PlanOpening(one['kind'] as String, start + along * offset, start + along * (offset + width)));
    }
    final held = {
      for (final one in stock)
        one['label_id'] as String:
            (one['items'] as List).cast<Map<String, dynamic>>().map(StockItem.fromJson).toList()
    };
    final lights = {
      for (final one in stock)
        one['label_id'] as String: ?_lightOf(one['expiry_light'])
    };
    return WarehouseMap._(layout['code'] as String, (plan['width_m'] as num).toDouble(),
        (plan['length_m'] as num).toDouble(), outline, aisles, elements, openings, ranges, held,
        lights, byLabel);
  }

  /// What a location holds; nothing when it is empty.
  List<StockItem> held(String labelId) => _held[labelId] ?? const [];

  /// The expiry light of a location, from its lot that expires first; none
  /// when it is empty or no lot has a date.
  ExpiryLight? light(String labelId) => _lights[labelId];

  /// The light of an element: the worst of its levels'.
  ExpiryLight? elementLight(PlanElement element) {
    final lights = {for (final spot in element.spots) light(spot.labelId)};
    for (final worst in [ExpiryLight.red, ExpiryLight.yellow, ExpiryLight.green]) {
      if (lights.contains(worst)) return worst;
    }
    return null;
  }

  /// The products the warehouse holds, once each, in the order of their codes.
  List<StockItem> get products {
    final found = <String, StockItem>{};
    for (final items in _held.values) {
      for (final item in items) {
        found.putIfAbsent(item.sku, () => item);
      }
    }
    return found.values.toList()..sort((a, b) => a.sku.compareTo(b.sku));
  }

  /// Text as the product search compares it: no case and no accents.
  static String folded(String text) {
    const from = 'áàäâãéèëêíìïîóòöôõúùüûñç';
    const to = 'aaaaaeeeeiiiiooooouuuunc';
    final lower = text.toLowerCase();
    final out = StringBuffer();
    for (final char in lower.split('')) {
      final at = from.indexOf(char);
      out.write(at < 0 ? char : to[at]);
    }
    return out.toString();
  }

  /// The products held whose code is what was written, or else every one
  /// whose code or name holds it, without minding case or accents: the
  /// more is written, the fewer remain.
  List<StockItem> findProducts(String written) {
    final wanted = folded(written.trim());
    if (wanted.isEmpty) return const [];
    final all = products;
    final exact = all.where((one) => folded(one.sku) == wanted).toList();
    if (exact.isNotEmpty) return exact;
    return all
        .where((one) => folded(one.sku).contains(wanted) || folded(one.name ?? '').contains(wanted))
        .toList();
  }

  /// The locations that hold any of the products, element by element in
  /// the order of their codes, each element's levels from the floor up.
  List<SpotGroup> holdingGroups(Iterable<String> skus) {
    final byElement = <int, SpotGroup>{};
    final seen = <String>{};
    for (final sku in skus) {
      for (final spot in holding(sku)) {
        if (!seen.add(spot.labelId)) continue;
        byElement.putIfAbsent(spot.element.id, () => SpotGroup(spot.element, [])).spots.add(spot);
      }
    }
    final groups = byElement.values.toList()..sort((a, b) => a.element.code.compareTo(b.element.code));
    for (final group in groups) {
      group.spots.sort((a, b) => a.level.compareTo(b.level));
    }
    return groups;
  }

  /// How many units of a product the warehouse holds.
  double unitsOf(String sku) => [
        for (final items in _held.values)
          for (final item in items)
            if (item.sku == sku) item.quantity
      ].fold(0, (sum, one) => sum + one);

  /// The location of a label, if it is of this warehouse.
  Spot? spot(String labelId) => _byLabel[labelId];

  /// A code as people write it: capitals, without separators.
  static String plain(String code) => code.toUpperCase().replaceAll(RegExp(r'[\s\-._/]'), '');

  /// The locations whose code starts with what was written, element by
  /// element in the order of their codes: an aisle gives its elements, an
  /// element its levels, a level only itself. Empty ones too.
  List<SpotGroup> search(String written) {
    final wanted = plain(written);
    if (wanted.isEmpty) return const [];
    final groups = <SpotGroup>[];
    for (final element in elements) {
      final spots = element.spots.where((one) => plain(one.code).startsWith(wanted)).toList();
      if (spots.isNotEmpty) groups.add(SpotGroup(element, spots));
    }
    groups.sort((a, b) => a.element.code.compareTo(b.element.code));
    return groups;
  }

  /// The locations that hold a product, the same lot first.
  List<Spot> holding(String sku, {String? lot}) {
    final found = [
      for (final entry in _held.entries)
        if (entry.value.any((item) => item.sku == sku) && _byLabel[entry.key] != null) _byLabel[entry.key]!
    ];
    bool sameLot(Spot spot) => held(spot.labelId).any((item) => item.sku == sku && item.lot == lot);
    found.sort((a, b) {
      final lots = (sameLot(a) ? 0 : 1).compareTo(sameLot(b) ? 0 : 1);
      return lots != 0 ? lots : a.code.compareTo(b.code);
    });
    return found;
  }

  /// Where a walk starts: the first loading door, or the corner the plan
  /// starts from when it has none.
  Offset get start {
    for (final one in openings) {
      if (one.loadingDoor) return one.middle;
    }
    return outline.isNotEmpty ? outline.first : Offset.zero;
  }

  /// The order to visit some elements: from the start, each time the
  /// nearest one not visited yet. Straight distances; a short walk, not
  /// the shortest possible.
  List<PlanElement> route(Iterable<PlanElement> stops) {
    final left = {for (final one in stops) one.id: one}.values.toList();
    final ordered = <PlanElement>[];
    var here = start;
    while (left.isNotEmpty) {
      left.sort((a, b) => (a.centre - here).distance.compareTo((b.centre - here).distance));
      final next = left.removeAt(0);
      ordered.add(next);
      here = next.centre;
    }
    return ordered;
  }

  /// The element drawn at a point of the plan, in metres, if any.
  PlanElement? elementAt(Offset point) {
    for (final element in elements.reversed) {
      final angle = -element.rotationDeg * math.pi / 180;
      final relative = point - element.centre;
      final turned = Offset(relative.dx * math.cos(angle) - relative.dy * math.sin(angle),
          relative.dx * math.sin(angle) + relative.dy * math.cos(angle));
      // A little margin: thin shelves are hard to hit with a finger.
      final reach = element.box.inflate(0.4);
      if (reach.contains(element.centre + turned)) return element;
    }
    return null;
  }
}
