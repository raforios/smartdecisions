import 'package:flutter/material.dart';

import 'api.dart';
import 'brand.dart';
import 'config.dart';
import 'screens/guide_screen.dart';
import 'screens/login_screen.dart';
import 'screens/warehouse_screen.dart';
import 'screens/warehouse_shell.dart';
import 'session.dart';

void main() => runApp(const WmsApp());

/// The WMS app for the warehouse: sign in, learn the walk the first time,
/// choose the warehouse, register where each product of the initial load
/// is, and see what each place holds, the orders to fetch and the plan. It looks like VENDER or BearSoft, as the WMS says for
/// the user's company.
class WmsApp extends StatefulWidget {
  const WmsApp({super.key});

  @override
  State<WmsApp> createState() => _WmsAppState();
}

class _WmsAppState extends State<WmsApp> {
  bool? _signedIn;
  bool _guideSeen = true;
  bool _guideOpen = false;
  Brand _brand = Brand.of(defaultBrand);
  Warehouse? _warehouse;

  @override
  void initState() {
    super.initState();
    _start();
  }

  Future<void> _start() async {
    final token = await Session.token();
    final brand = await Session.brand();
    final seen = await Session.guideSeen();
    setState(() {
      _signedIn = token != null;
      _brand = Brand.of(brand ?? defaultBrand);
      _guideSeen = seen;
    });
  }

  Future<void> _signedInNow() async {
    setState(() => _signedIn = true);
    try {
      final brand = await WmsApi.brand();
      await Session.keepBrand(brand);
      if (mounted) setState(() => _brand = Brand.of(brand));
    } on ApiError {
      // The look stays the remembered one; the walk works the same.
    }
  }

  Future<void> _closeGuide() async {
    await Session.markGuideSeen();
    setState(() {
      _guideSeen = true;
      _guideOpen = false;
    });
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
    if (_signedIn == false) return LoginScreen(brand: _brand, onSignedIn: _signedInNow);
    if (!_guideSeen || _guideOpen) return GuideScreen(onDone: _closeGuide);
    final warehouse = _warehouse;
    if (warehouse == null) {
      return WarehouseScreen(
          onChosen: (one) => setState(() => _warehouse = one),
          onHelp: () => setState(() => _guideOpen = true),
          onSignOut: _signOut);
    }
    return WarehouseShell(
        key: ValueKey(warehouse.id),
        warehouse: warehouse,
        onBack: () => setState(() => _warehouse = null),
        onHelp: () => setState(() => _guideOpen = true),
        onSignOut: _signOut);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'WMS',
      debugShowCheckedModeBanner: false,
      theme: _brand.theme(),
      // A phone's width at most: on a tablet or a browser the screens keep
      // the proportions they were drawn for.
      builder: (context, child) => ColoredBox(
        color: _brand.background,
        child: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 520), child: child)),
      ),
      home: _home(),
    );
  }
}
