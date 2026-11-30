import 'package:flutter/material.dart';

import '../api.dart';
import '../brand.dart';
import '../session.dart';
import '../texts.dart';
import '../widgets/notice.dart';

/// Signs in with AUTH, the same account as the portal.
class LoginScreen extends StatefulWidget {
  final Brand brand;
  final VoidCallback onSignedIn;

  const LoginScreen({super.key, required this.brand, required this.onSignedIn});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  bool _hidden = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    Session.lastEmail().then((email) => _email.text = email ?? '');
  }

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_email.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = 'Escribe tu correo y tu contraseña.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await WmsApi.login(_email.text.trim(), _password.text);
      widget.onSignedIn();
    } on ApiError catch (error) {
      setState(() => _error = errorText(error.code, 'No se pudo iniciar sesión. Revisa la conexión.'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      backgroundColor: Colors.white,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(24, 32, 24, 24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: AutofillGroup(
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Align(
                    alignment: Alignment.centerLeft,
                    child: Image.asset(widget.brand.logo, height: 72, semanticLabel: widget.brand.code),
                  ),
                  const SizedBox(height: 32),
                  Text('Recorrido del almacén', style: text.headlineSmall),
                  const SizedBox(height: 8),
                  Text('Entra con la misma cuenta que usas en el portal del WMS.',
                      style: text.bodyLarge?.copyWith(color: scheme.onSurfaceVariant)),
                  const SizedBox(height: 28),
                  TextField(
                    controller: _email,
                    keyboardType: TextInputType.emailAddress,
                    autofillHints: const [AutofillHints.email],
                    autocorrect: false,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(labelText: 'Correo', prefixIcon: Icon(Icons.mail_outline)),
                  ),
                  const SizedBox(height: 16),
                  TextField(
                    controller: _password,
                    obscureText: _hidden,
                    autofillHints: const [AutofillHints.password],
                    onSubmitted: (_) => _submit(),
                    decoration: InputDecoration(
                      labelText: 'Contraseña',
                      prefixIcon: const Icon(Icons.lock_outline),
                      suffixIcon: IconButton(
                        tooltip: _hidden ? 'Mostrar la contraseña' : 'Ocultar la contraseña',
                        icon: Icon(_hidden ? Icons.visibility : Icons.visibility_off),
                        onPressed: () => setState(() => _hidden = !_hidden),
                      ),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 16),
                    Notice(kind: NoticeKind.error, text: _error!),
                  ],
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed: _busy ? null : _submit,
                    child: Text(_busy ? 'Entrando…' : 'Entrar'),
                  ),
                ]),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
