import 'package:flutter/material.dart';

import '../brand.dart';

/// What a notice says: something refused, something registered, or a hint.
enum NoticeKind { error, done, hint }

/// A message that stays on the screen until the next action, instead of a
/// toast that is gone before the operator looks up from the shelf.
class Notice extends StatelessWidget {
  final NoticeKind kind;
  final String text;
  final String? detail;

  const Notice({super.key, required this.kind, required this.text, this.detail});

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (color, icon) = switch (kind) {
      NoticeKind.error => (Brand.error, Icons.error_outline),
      NoticeKind.done => (scheme.secondary, Icons.check_circle),
      NoticeKind.hint => (scheme.primary, Icons.info_outline),
    };
    final strong = kind == NoticeKind.done;
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: strong ? color : color.withValues(alpha: 0.08),
          borderRadius: BorderRadius.circular(12),
          border: strong ? null : Border.all(color: color.withValues(alpha: 0.4)),
        ),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icon, color: strong ? Colors.white : color, size: strong ? 28 : 24),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(text,
                  style: TextStyle(
                      color: strong ? Colors.white : color,
                      fontSize: strong ? 18 : 15,
                      fontWeight: strong ? FontWeight.w700 : FontWeight.w500)),
              if (detail != null) ...[
                const SizedBox(height: 2),
                Text(detail!,
                    style: TextStyle(color: strong ? Colors.white.withValues(alpha: 0.9) : color, fontSize: 14)),
              ],
            ]),
          ),
        ]),
      ),
    );
  }
}
