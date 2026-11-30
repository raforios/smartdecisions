import 'package:flutter/material.dart';

/// Why something could not be read, with the button that tries again.
class RetryMessage extends StatelessWidget {
  final String text;
  final VoidCallback onRetry;

  const RetryMessage({super.key, required this.text, required this.onRetry});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(text, textAlign: TextAlign.center),
          const SizedBox(height: 12),
          OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Reintentar')),
        ]),
      ),
    );
  }
}
