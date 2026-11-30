import 'package:flutter/material.dart';

import '../format.dart';

/// More than what is still to place of a product and lot: the walker says
/// whether it really is a difference or the quantity was mistyped. True to
/// register it as a difference.
Future<bool> confirmSurplus(BuildContext context,
        {required String sku, required String? lot, required double left, required double units}) async =>
    await showDialog<bool>(
        context: context,
        builder: (context) {
          final over = units - left;
          final which = lot != null ? 'del lote $lot' : 'sin lote';
          return AlertDialog(
            icon: const Icon(Icons.warning_amber_rounded),
            title: const Text('¿Es una diferencia?'),
            content: Text(left > 0
                ? 'De $sku $which faltan ${quantityText(left)} u. por ubicar y estás registrando '
                    '${quantityText(units)} u.: ${quantityText(over)} u. quedarían de más, como diferencia con VENDER.'
                : 'VENDER no envió nada por ubicar de $sku $which: las ${quantityText(units)} u. '
                    'quedarían de más, como diferencia con VENDER.'),
            actions: [
              TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Corregir la cantidad')),
              FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
                onPressed: () => Navigator.of(context).pop(true),
                child: const Text('Sí, registrar'),
              ),
            ],
          );
        }) ??
    false;

/// How many units of something registered by mistake to take back; null
/// when the walker leaves it as it is.
Future<double?> askTakeBack(BuildContext context,
        {required String sku, required String location, required double registered}) =>
    showDialog<double>(
        context: context, builder: (_) => _TakeBackDialog(sku: sku, location: location, registered: registered));

class _TakeBackDialog extends StatefulWidget {
  final String sku;
  final String location;
  final double registered;

  const _TakeBackDialog({required this.sku, required this.location, required this.registered});

  @override
  State<_TakeBackDialog> createState() => _TakeBackDialogState();
}

class _TakeBackDialogState extends State<_TakeBackDialog> {
  late final _units = TextEditingController(text: quantityText(widget.registered));
  String? _error;

  @override
  void dispose() {
    _units.dispose();
    super.dispose();
  }

  void _submit() {
    final units = double.tryParse(_units.text.replaceAll(',', '.'));
    if (units == null || units <= 0 || units > widget.registered) {
      setState(() => _error = 'Entre 1 y ${quantityText(widget.registered)} u.');
      return;
    }
    Navigator.of(context).pop(units);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Corregir lo registrado'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Registraste ${quantityText(widget.registered)} u. de ${widget.sku} en ${widget.location}. '
            '¿Cuántas no correspondían? Vuelven a quedar por ubicar.'),
        const SizedBox(height: 16),
        TextField(
          controller: _units,
          autofocus: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: 'Unidades a quitar', suffixText: 'u.', errorText: _error),
          onSubmitted: (_) => _submit(),
        ),
      ]),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Dejarlo así')),
        FilledButton(
          style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
          onPressed: _submit,
          child: const Text('Quitar'),
        ),
      ],
    );
  }
}
