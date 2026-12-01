import 'package:flutter/material.dart';

import '../api.dart';
import '../map_source.dart';
import 'move_screen.dart';
import 'orders_screen.dart';
import 'plan_screen.dart';
import 'search_screen.dart';
import 'walk_screen.dart';

/// The warehouse chosen, in five parts at the foot of the screen: place
/// the initial load, search what a place or a product holds, the orders to
/// fetch, move between locations, and the plan. Each part keeps where it
/// was while another is open.
class WarehouseShell extends StatefulWidget {
  final Warehouse warehouse;
  final VoidCallback onBack;
  final VoidCallback onHelp;
  final VoidCallback onSignOut;

  const WarehouseShell(
      {super.key, required this.warehouse, required this.onBack, required this.onHelp, required this.onSignOut});

  @override
  State<WarehouseShell> createState() => _WarehouseShellState();
}

class _WarehouseShellState extends State<WarehouseShell> {
  late final MapSource _source = MapSource(widget.warehouse);
  int _part = 0;
  // A part is built the first time it is opened, not before.
  final Set<int> _opened = {0};

  Widget _build(int part) => switch (part) {
        0 => WalkScreen(source: _source, onBack: widget.onBack, onHelp: widget.onHelp, onSignOut: widget.onSignOut),
        1 => SearchScreen(source: _source, onBack: widget.onBack, onSignOut: widget.onSignOut),
        2 => OrdersScreen(source: _source, onBack: widget.onBack, onSignOut: widget.onSignOut),
        3 => MoveScreen(source: _source, onBack: widget.onBack, onSignOut: widget.onSignOut),
        _ => PlanScreen(source: _source, onBack: widget.onBack, onSignOut: widget.onSignOut),
      };

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: _part,
        children: [for (var part = 0; part < 5; part++) _opened.contains(part) ? _build(part) : const SizedBox()],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _part,
        onDestinationSelected: (part) => setState(() {
          _part = part;
          _opened.add(part);
        }),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.qr_code_scanner), label: 'Ubicar'),
          NavigationDestination(icon: Icon(Icons.search), label: 'Buscar'),
          NavigationDestination(icon: Icon(Icons.local_shipping_outlined), label: 'Salidas'),
          NavigationDestination(icon: Icon(Icons.open_with), label: 'Mover'),
          NavigationDestination(icon: Icon(Icons.map_outlined), label: 'Plano'),
        ],
      ),
    );
  }
}
