import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'api.dart';
import 'config.dart';

/// A release of this APK published after the one installed: its number,
/// its name and where to download it.
class Release {
  final int build;
  final String version;
  final String apk;

  const Release(this.build, this.version, this.apk);
}

/// The release published for this APK when it is newer than the installed
/// one; null when there is none, when this build is one made to develop, or
/// when it cannot be read (the app works the same without it).
Future<Release?> newerRelease() async {
  if (releasesUrl.isEmpty || appBuild == 0) return null;
  try {
    final response = await WmsApi.client
        .get(Uri.parse('$releasesUrl/version.json'), headers: {'Cache-Control': 'no-cache'})
        .timeout(const Duration(seconds: requestTimeoutSeconds));
    if (response.statusCode != 200) return null;
    return newerThan(jsonDecode(response.body), appBuild);
  } on TimeoutException {
    return null;
  } on http.ClientException {
    return null;
  } on FormatException {
    return null;
  }
}

/// The release a published version.json describes, when it is well formed
/// and newer than the installed build.
Release? newerThan(Object? published, int installed) {
  if (published is! Map || published['build'] is! int || published['version'] is! String ||
      published['apk'] is! String) {
    return null;
  }
  final release = Release(published['build'] as int, published['version'] as String, published['apk'] as String);
  return release.build > installed ? release : null;
}
