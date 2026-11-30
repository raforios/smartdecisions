import 'package:flutter/material.dart';

import '../widgets/step_track.dart';

/// How the walk works, in its three steps. Shown the first time the app is
/// opened on a phone and again from the help button of the walk.
class GuideScreen extends StatelessWidget {
  final VoidCallback onDone;

  const GuideScreen({super.key, required this.onDone});

  static const _steps = [
    ('Lee la etiqueta de la ubicación',
        'Apunta el lector a la etiqueta del estante o del nivel. La app recuerda la ubicación '
            'hasta que leas otra.'),
    ('Lee el producto',
        'El código de barras o QR de la unidad o del paquete. Si la app no lo conoce, te pide '
            'elegir de qué producto es, una sola vez.'),
    ('Escribe cuántos hay',
        'Confirma el lote y escribe la cantidad. Al registrar, la app queda lista para el '
            'siguiente producto de la misma ubicación.'),
  ];

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          Expanded(
            child: ListView(padding: const EdgeInsets.fromLTRB(24, 32, 24, 16), children: [
              Text('Cómo se hace el recorrido', style: text.headlineSmall),
              const SizedBox(height: 8),
              Text(
                  'VENDER ya sabe qué hay en el almacén. Con el recorrido le dices dónde está cada cosa.',
                  style: text.bodyLarge?.copyWith(color: scheme.onSurfaceVariant)),
              const SizedBox(height: 32),
              for (final (index, step) in _steps.indexed)
                TrackStep(
                  number: index + 1,
                  state: TrackState.current,
                  last: index == _steps.length - 1,
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    const SizedBox(height: 6),
                    Text(step.$1, style: text.titleMedium),
                    const SizedBox(height: 4),
                    Text(step.$2, style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
                  ]),
                ),
              const SizedBox(height: 28),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                    color: scheme.primaryContainer, borderRadius: BorderRadius.circular(12)),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Icon(Icons.info_outline, color: scheme.onPrimaryContainer),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                        'Si encuentras algo que VENDER no envió, regístralo igual: queda como diferencia '
                        'para revisarla después.',
                        style: text.bodyMedium?.copyWith(color: scheme.onPrimaryContainer)),
                  ),
                ]),
              ),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
            child: FilledButton(onPressed: onDone, child: const Text('Empezar el recorrido')),
          ),
        ]),
      ),
    );
  }
}
