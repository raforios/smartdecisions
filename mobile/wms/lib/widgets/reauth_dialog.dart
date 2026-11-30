import 'package:flutter/material.dart';

import '../api.dart';
import '../session.dart';
import '../texts.dart';
import 'notice.dart';

/// The session ran out in the middle of the walk: the user writes the
/// password again, here, and the walk goes on where it was. True once
/// signed in again; false if the user chose to leave.
Future<bool> askToSignInAgain(BuildContext context) async =>
    await showDialog<bool>(context: context, barrierDismissible: false, builder: (_) => const _ReauthDialog()) ??
    false;

class _ReauthDialog extends StatefulWidget {
  const _ReauthDialog();

  @override
  State<_ReauthDialog> createState() => _ReauthDialogState();
}

class _ReauthDialogState extends State<_ReauthDialog> {
  final _password = TextEditingController();
  String? _email;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    Session.lastEmail().then((email) => setState(() => _email = email));
  }

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_password.text.isEmpty || _email == null) {
      setState(() => _error = 'Escribe tu contraseña.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await WmsApi.login(_email!, _password.text);
      if (mounted) Navigator.of(context).pop(true);
    } on ApiError catch (error) {
      setState(() => _error = errorText(error.code, 'No se pudo iniciar sesión. Revisa la conexión.'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Tu sesión terminó'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Escribe tu contraseña para seguir donde estabas: lo que estabas registrando se guarda al entrar.'
            '${_email != null ? '\n\nCuenta: $_email' : ''}'),
        const SizedBox(height: 16),
        TextField(
          controller: _password,
          obscureText: true,
          autofocus: true,
          autofillHints: const [AutofillHints.password],
          onSubmitted: (_) => _submit(),
          decoration: const InputDecoration(labelText: 'Contraseña', prefixIcon: Icon(Icons.lock_outline)),
        ),
        if (_error != null) ...[const SizedBox(height: 12), Notice(kind: NoticeKind.error, text: _error!)],
      ]),
      actions: [
        TextButton(onPressed: _busy ? null : () => Navigator.of(context).pop(false), child: const Text('Salir')),
        FilledButton(
          style: FilledButton.styleFrom(minimumSize: const Size(0, 48)),
          onPressed: _busy ? null : _submit,
          child: Text(_busy ? 'Entrando…' : 'Entrar y seguir'),
        ),
      ],
    );
  }
}

/// A request to the WMS; if the session ran out, the user signs in again
/// right there and the same request goes once more, so nothing typed is
/// lost. Leaving instead lets the refusal through, and the app signs out.
Future<T> withSession<T>(BuildContext context, Future<T> Function() request) async {
  try {
    return await request();
  } on ApiError catch (error) {
    if (!error.signedOut || !context.mounted || !await askToSignInAgain(context)) rethrow;
    return request();
  }
}
