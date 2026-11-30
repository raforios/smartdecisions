import 'package:shared_preferences/shared_preferences.dart';

/// The signed-in user's token, kept between openings of the app. It lasts
/// what AUTH says: once it expires the services answer 401 and the app asks
/// to sign in again.
class Session {
  static const String _tokenKey = 'wms_token';
  static const String _emailKey = 'wms_email';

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
}
