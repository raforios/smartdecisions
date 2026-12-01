/// Where the app talks to: the gateway that routes /v1/auth and /v1/wms.
const String apiUrl = 'https://api.bearsoft.com.bo';

/// How long a request waits before it is given up, in seconds.
const int requestTimeoutSeconds = 30;

/// The look before anyone signs in on this phone; after that, the one the
/// WMS gives for the user's company (`/v1/wms/me`), remembered. Each APK
/// is built with its own (`--dart-define=WMS_BRAND=...`).
const String defaultBrand = String.fromEnvironment('WMS_BRAND', defaultValue: 'VENDER');

/// This build's number, the one the published `version.json` is compared
/// with; 0 in a build made to develop, which never asks to update.
const int appBuild = int.fromEnvironment('WMS_BUILD');

/// Where this APK's releases are published: `version.json` and the APK.
/// Empty in a build made to develop.
const String releasesUrl = String.fromEnvironment('WMS_RELEASES');
