import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

/// A code read, and how: a barcode, a QR, or written by hand (also what an
/// industrial scanner types, which arrives as keystrokes ending in Enter).
class ReadValue {
  final String value;
  final String kind;

  const ReadValue(this.value, this.kind);
}

/// Reads a code three ways: an industrial scanner types it into the field,
/// the user writes it, or the camera reads it. Generic on purpose: barcodes,
/// QRs and each client's own codes.
class CodeInput extends StatefulWidget {
  final String label;
  final ValueChanged<ReadValue> onRead;
  final bool enabled;

  const CodeInput({super.key, required this.label, required this.onRead, this.enabled = true});

  @override
  State<CodeInput> createState() => _CodeInputState();
}

class _CodeInputState extends State<CodeInput> {
  final _controller = TextEditingController();
  final _focus = FocusNode();

  @override
  void dispose() {
    _controller.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _send(String value, String kind) {
    final code = value.trim();
    if (code.isEmpty) return;
    _controller.clear();
    widget.onRead(ReadValue(code, kind));
    // Ready for the next read: a scanner types straight into the field.
    _focus.requestFocus();
  }

  Future<void> _camera() async {
    final read = await Navigator.of(context).push<ReadValue>(
        MaterialPageRoute(builder: (_) => const _CameraPage()));
    if (read != null) _send(read.value, read.kind);
  }

  @override
  Widget build(BuildContext context) {
    return Row(children: [
      Expanded(
        child: TextField(
          controller: _controller,
          focusNode: _focus,
          enabled: widget.enabled,
          autofocus: true,
          textInputAction: TextInputAction.done,
          decoration: InputDecoration(labelText: widget.label, border: const OutlineInputBorder()),
          onSubmitted: (value) => _send(value, 'CLIENT'),
        ),
      ),
      const SizedBox(width: 8),
      IconButton.filled(
        tooltip: 'Leer con la cámara',
        onPressed: widget.enabled ? _camera : null,
        icon: const Icon(Icons.qr_code_scanner),
      ),
    ]);
  }
}

/// The camera, until it reads one code.
class _CameraPage extends StatefulWidget {
  const _CameraPage();

  @override
  State<_CameraPage> createState() => _CameraPageState();
}

class _CameraPageState extends State<_CameraPage> {
  bool _done = false;

  void _detect(BarcodeCapture capture) {
    if (_done || capture.barcodes.isEmpty) return;
    final barcode = capture.barcodes.first;
    final value = barcode.rawValue;
    if (value == null || value.isEmpty) return;
    _done = true;
    final kind = barcode.format == BarcodeFormat.qrCode ? 'QR' : 'BARCODE';
    Navigator.of(context).pop(ReadValue(value, kind));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Apunta al código')),
      body: MobileScanner(onDetect: _detect),
    );
  }
}
