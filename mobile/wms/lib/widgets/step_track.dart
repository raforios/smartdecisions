import 'package:flutter/material.dart';

/// Where a step of the walk stands: done, the one to do now, or still ahead.
enum TrackState { done, current, ahead }

/// One step of the walk on its track: the number in a circle, the line down
/// to the next step, and what the step holds beside them. The same track
/// shows the guide and the walk itself, so what the guide teaches is what
/// the walk looks like.
class TrackStep extends StatelessWidget {
  final int number;
  final TrackState state;
  final bool last;
  final Widget child;

  const TrackStep(
      {super.key, required this.number, required this.state, required this.child, this.last = false});

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = switch (state) {
      TrackState.done => scheme.secondary,
      TrackState.current => scheme.primary,
      TrackState.ahead => scheme.outline,
    };
    return IntrinsicHeight(
      child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SizedBox(
          width: 44,
          child: Column(children: [
            Container(
              width: 36,
              height: 36,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: state == TrackState.ahead ? Colors.white : color,
                border: Border.all(color: color, width: 2),
              ),
              child: state == TrackState.done
                  ? const Icon(Icons.check, size: 20, color: Colors.white)
                  : Text('$number',
                      style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 17,
                          color: state == TrackState.current ? Colors.white : color)),
            ),
            if (!last)
              Expanded(
                child: Container(
                    width: 2,
                    margin: const EdgeInsets.symmetric(vertical: 4),
                    color: state == TrackState.done ? scheme.secondary : scheme.outline),
              ),
          ]),
        ),
        const SizedBox(width: 12),
        Expanded(child: Padding(padding: EdgeInsets.only(bottom: last ? 0 : 20), child: child)),
      ]),
    );
  }
}
