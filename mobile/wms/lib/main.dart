import 'package:flutter/material.dart';

import 'api.dart';
import 'screens/login_screen.dart';
import 'screens/walk_screen.dart';
import 'screens/warehouse_screen.dart';
import 'session.dart';

void main() => runApp(const WmsApp());

/// The WMS app for the warehouse's walk: sign in, choose the warehouse and
/// register where each product of the initial load is.
class WmsApp extends StatefulWidget {
  const WmsApp({super.key});

  @override
  State<WmsApp> createState() => _WmsAppState();
}

class _WmsAppState extends State<WmsApp> {
  bool? _signedIn;
  Warehouse? _warehouse;

  @override
  void initState() {
    super.initState();
    Session.token().then((token) => setState(() => _signedIn = token != null));
  }

  Future<void> _signOut() async {
    await Session.end();
    setState(() {
      _signedIn = false;
      _warehouse = null;
    });
  }

  Widget _home() {
    if (_signedIn == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    if (_signedIn == false) return LoginScreen(onSignedIn: () => setState(() => _signedIn = true));
    final warehouse = _warehouse;
    if (warehouse == null) {
      return WarehouseScreen(onChosen: (one) => setState(() => _warehouse = one), onSignOut: _signOut);
    }
    return WalkScreen(
        key: ValueKey(warehouse.id),
        warehouse: warehouse,
        onBack: () => setState(() => _warehouse = null),
        onSignOut: _signOut);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'WMS',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: const Color(0xFF2F6FB5), useMaterial3: true),
      home: _home(),
    );
  }
}
