# WMS — mobile app

The Android app of the WMS for the walk of a warehouse that already works.
VENDER's initial load says what the warehouse holds but not where; the
operator walks the warehouse, reads each location's label and each
product's code (barcode, QR or the client's own) and writes how many, and
the WMS registers where each part of the load stands
(`POST /v1/wms/initial-load/found`). A code nobody knows is given to a
catalog product on the spot. What VENDER did not send is registered as a
difference.

Flutter, Android only, distributed as an APK from S3. The same code builds
for the web, to work on the screens in a browser before trying the camera
on a phone.

## Toolchain in a container

Nothing is installed on the computer: Flutter, the Android SDK and Java
live in the image `ghcr.io/cirruslabs/flutter:3.44.0`.

```bash
cd mobile/wms
docker compose up -d                                   # start
docker compose exec flutter flutter pub get            # dependencies
docker compose exec flutter flutter build web          # web build
docker compose exec flutter flutter run -d web-server --web-hostname 0.0.0.0 --web-port 8090
docker compose down                                    # stop; code and caches stay
```

The code is this folder, mounted at `/app`. The packages and Gradle's
cache live in named volumes (`pub-cache`, `gradle-cache`). The web server
answers at `http://localhost:8090`.

A phone is reached over Wi-Fi with Android's wireless debugging
(Android 11 or later): `docker compose exec flutter adb connect <ip>:<port>`,
then `flutter run`. Building the APK needs the Docker VM to have about
6 GB of memory.

## Layout

| Path | What |
|---|---|
| `lib/main.dart` | The app: signed in or not, the guide the first time, the warehouse chosen, the walk |
| `lib/config.dart` | The gateway's address, the request timeout and the look before anyone signs in |
| `lib/brand.dart` | VENDER's and BearSoft's palettes, logos and theme; the WMS says which (`/v1/wms/me`) |
| `lib/api.dart` | AUTH and the WMS through the gateway |
| `lib/session.dart` | The token, the brand and whether the guide was seen, kept between openings |
| `lib/texts.dart` | What the user reads for each code the services answer |
| `lib/widgets/code_input.dart` | Reading a code: industrial scanner, typed or camera |
| `lib/widgets/step_track.dart` | The three steps of the walk on their track, in the guide and the walk |
| `lib/widgets/notice.dart` | What was registered or refused, kept on screen until the next action |
| `lib/widgets/reauth_dialog.dart` | The session ran out mid-walk: the password again, and the walk goes on |
| `lib/screens/` | Sign in, guide, warehouses, walk, unknown code, progress |
| `assets/` | VENDER's and BearSoft's logos |

## Endpoints used

| Method | Path | For |
|---|---|---|
| `POST` | `/v1/auth/login` | Sign in |
| `GET` | `/v1/wms/me` | The look of the user's company |
| `GET` | `/v1/wms/facilities`, `/v1/wms/facilities/{id}/warehouses` | The warehouses the user sees |
| `GET` | `/v1/wms/warehouses/{id}/initial-load` | Progress and the lots still to place |
| `GET` | `/v1/wms/codes?value=` | What a code read is: a location, a product or unknown |
| `GET` | `/v1/wms/products` | The catalog, to find an unknown code's product |
| `POST` | `/v1/wms/products/{id}/codes` | Give an unknown code to a product |
| `POST` | `/v1/wms/initial-load/found` | Register what was found in a location |

## Signing

The release key never enters the repository (`*.jks`, `*.keystore` and
`android/key.properties` are ignored); it is kept with the databases'
passwords.
