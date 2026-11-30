import 'package:flutter/material.dart';

/// How the app looks for a company: VENDER's, for the companies that come
/// through VENDER, or BearSoft's. The same palettes as the portal
/// (css/brand-vender.css and common/styles/base.css).
class Brand {
  final String code;
  final String logo;
  final Color primary;
  final Color primaryStrong;
  final Color soft;
  final Color done;
  final Color background;
  final Color ink;
  final Color muted;

  const Brand._(this.code, this.logo, this.primary, this.primaryStrong, this.soft, this.done,
      this.background, this.ink, this.muted);

  static const vender = Brand._('VENDER', 'assets/vender-logo.png', Color(0xFF346CB0),
      Color(0xFF2A5891), Color(0xFFDEE9F5), Color(0xFF00A28A), Color(0xFFF5F5F5),
      Color(0xFF28313B), Color(0xFF686F76));

  static const bearsoft = Brand._('BEARSOFT', 'assets/bearsoft-logo.png', Color(0xFF2F6FB5),
      Color(0xFF255A94), Color(0xFFDCEAFA), Color(0xFF12796F), Color(0xFFF7F9FC),
      Color(0xFF0D1A31), Color(0xFF5B6B85));

  /// The brand of a code the WMS sends; BearSoft's for any other.
  static Brand of(String? code) => code == vender.code ? vender : bearsoft;

  /// Errors: the same red for both, readable on white in a dim aisle.
  static const Color error = Color(0xFFB3261E);

  /// What was found beyond the load: a difference to review, not an error.
  static const Color surplus = Color(0xFFB26A00);

  ThemeData theme() {
    final scheme = ColorScheme.fromSeed(seedColor: primary).copyWith(
      primary: primary,
      onPrimary: Colors.white,
      primaryContainer: soft,
      onPrimaryContainer: primaryStrong,
      secondary: done,
      onSecondary: Colors.white,
      error: error,
      surface: Colors.white,
      onSurface: ink,
      onSurfaceVariant: muted,
      outline: const Color(0xFFC9CED4),
    );
    final base = ThemeData(useMaterial3: true, colorScheme: scheme);
    // Read standing, at arm's length: one step bigger than the phone's default.
    final text = base.textTheme.apply(bodyColor: ink, displayColor: ink).copyWith(
          headlineSmall: base.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700, color: ink),
          titleLarge: base.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700, color: ink),
          titleMedium: base.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600, color: ink),
          bodyLarge: base.textTheme.bodyLarge?.copyWith(fontSize: 17, color: ink),
          bodyMedium: base.textTheme.bodyMedium?.copyWith(fontSize: 15, color: ink),
        );
    final field = OutlineInputBorder(borderRadius: BorderRadius.circular(10));
    return base.copyWith(
      scaffoldBackgroundColor: background,
      textTheme: text,
      appBarTheme: AppBarTheme(
        backgroundColor: primary,
        foregroundColor: Colors.white,
        elevation: 0,
        centerTitle: false,
        titleTextStyle: text.titleLarge?.copyWith(color: Colors.white),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: field,
        enabledBorder: field.copyWith(borderSide: const BorderSide(color: Color(0xFFC9CED4))),
        focusedBorder: field.copyWith(borderSide: BorderSide(color: primary, width: 2)),
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size.fromHeight(56),
          textStyle: text.titleMedium,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(0, 56),
          textStyle: text.titleMedium,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        ),
      ),
      cardTheme: CardThemeData(
        color: Colors.white,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12), side: const BorderSide(color: Color(0xFFE3E6EA))),
      ),
      snackBarTheme: const SnackBarThemeData(behavior: SnackBarBehavior.floating),
    );
  }
}
