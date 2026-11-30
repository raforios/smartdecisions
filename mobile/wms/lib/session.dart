import 'package:shared_preferences/shared_preferences.dart';

/// The signed-in user's token, kept between openings of the app. It lasts
/// what AUTH says: once it expires the services answer 401 and the app asks
/// to sign in again.
class Session {
  static const String _tokenKey = 'wms_token';
  static const String _emailKey = 'wms_email';
  static const String _brandKey = 'wms_brand';
  static const String _guideKey = 'wms_guide_seen';

  /// The token, if one is kept.
  static Future<String?> token() async =>
      (await SharedPreferences.getInstance()).getString(_tokenKey);

  /// Keeps the token and the e-mail it was issued to.
  static Future<void> keep(String token, String email) async {
    final store = await SharedPreferences.getInstance();
    await store.setString(_tokenKey, token);
    await store.setString(_emailKey, email);
  }

  /// The last e-mail used, to fill the sign-in form.
  static Future<String?> lastEmail() async =>
      (await SharedPreferences.getInstance()).getString(_emailKey);

  /// Forgets the token: the next opening asks to sign in.
  static Future<void> end() async =>
      (await SharedPreferences.getInstance()).remove(_tokenKey);

  /// The look of the last company that signed in on this phone.
  static Future<String?> brand() async =>
      (await SharedPreferences.getInstance()).getString(_brandKey);

  static Future<void> keepBrand(String brand) async =>
      (await SharedPreferences.getInstance()).setString(_brandKey, brand);

  /// Whether the guide of the walk was already shown on this phone.
  static Future<bool> guideSeen() async =>
      (await SharedPreferences.getInstance()).getBool(_guideKey) ?? false;

  static Future<void> markGuideSeen() async =>
      (await SharedPreferences.getInstance()).setBool(_guideKey, true);
}
