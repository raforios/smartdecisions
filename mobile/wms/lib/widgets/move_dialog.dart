import 'package:flutter/material.dart';

import '../api.dart';
import '../format.dart';

/// What the operator confirmed: how many units (none for a swap) and with
/// which vehicle, or by hand.
class MoveChoice {
  final double? quantity;
  final Vehicle? vehicle;

  const MoveChoice(this.quantity, this.vehicle);
}

/// Confirms a move or a swap: the units to move (up to what is there, all by
/// default) and the vehicle, by hand when there is none. Null when the
/// operator goes back.
Future<MoveChoice?> confirmMove(BuildContext context,
        {required String title,
        required String detail,
        double? available,
        required List<Vehicle> vehicles,
        required String action}) =>
    showDialog<MoveChoice>(
        context: context,
        builder: (_) => _MoveDialog(
            title: title, detail: detail, available: available, vehicles: vehicles, action: action));

class _MoveDialog extends StatefulWidget {
  final String title;
  final String detail;
  final double? available;
  final List<Vehicle> vehicles;
  final String action;

  const _MoveDialog(
      {required this.title,
      required this.detail,
      required this.available,
      required this.vehicles,
      required this.action});

  @override
  State<_MoveDialog> createState() => _MoveDialogState();
}

class _MoveDialogState extends State<_MoveDialog> {
  late final _units =
      TextEditingController(text: widget.available == null ? '' : quantityText(widget.available!));
  Vehicle? _vehicle;
  String? _error;

  @override
  void dispose() {
    _units.dispose();
    super.dispose();
  }

  void _submit() {
    final available = widget.available;
    if (available == null) {
      Navigator.of(context).pop(MoveChoice(null, _vehicle));
      return;
    }
    final units = double.tryParse(_units.text.replaceAll(',', '.'));
    if (units == null || units <= 0 || units > available) {
      setState(() => _error = 'Entre 1 y ${quantityText(available)} u.');
      return;
    }
    Navigator.of(context).pop(MoveChoice(units, _vehicle));
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.title),
      content: SingleChildScrollView(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(widget.detail),
          if (widget.available != null) ...[
            const SizedBox(height: 16),
            TextField(
              controller: _units,
              autofocus: true,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                  labelText: 'Unidades a mover',
                  suffixText: 'u.',
                  helperText: 'Hay ${quantityText(widget.available!)} u.',
                  errorText: _error),
              onSubmitted: (_) => _submit(),
            ),
          ],
          const SizedBox(height: 16),
          DropdownButtonFormField<Vehicle?>(
            initialValue: _vehicle,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Con qué se mueve'),
            items: [
              const DropdownMenuItem<Vehicle?>(value: null, child: Text('A mano')),
              for (final one in widget.vehicles)
                DropdownMenuItem<Vehicle?>(
                    value: one,
                    child: Text('${one.name} (${quantityText(one.capacityKg)} kg)', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (chosen) => setState(() => _vehicle = chosen),
          ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Volver')),
        FilledButton(
          style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
          onPressed: _submit,
          child: Text(widget.action),
        ),
      ],
    );
  }
}
