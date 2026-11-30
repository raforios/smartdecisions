/// Where the app talks to: the gateway that routes /v1/auth and /v1/wms.
const String apiUrl = 'https://api.bearsoft.com.bo';

/// How long a request waits before it is given up, in seconds.
const int requestTimeoutSeconds = 30;

/// The look before anyone signs in on this phone; after that, the one the
/// WMS gives for the user's company (`/v1/wms/me`), remembered.
const String defaultBrand = 'VENDER';
