# WMS — mobile app

The Android app of the WMS, for the people who work inside a warehouse in
use: the walk of the initial load, what each place holds, the orders to
fetch and the plan.

**The walk.** The app was born for the walk of a warehouse that already works.
VENDER's initial load says what the warehouse holds but not where; the
operator walks the warehouse, reads each location's label and each
product's code (barcode, QR or the client's own) and writes how many, and
the WMS registers where each part of the load stands
(`POST /v1/wms/initial-load/found`). A code nobody knows is given to a
catalog product on the spot. What goes beyond what is still to place
(what VENDER did not send, or more than it sent) is registered as a
difference only once the walker confirms it, and what was registered by
mistake is corrected from the walk's list.

The product may also be chosen first, from the list of what is still to
place, which shows where the WMS already holds it (the same lot first);
then the walk asks for the location.

**Search.** The start of a location's code gives every location under it,
empty ones too: an aisle its elements, an element its levels, a level only
itself.

**Orders.** The WMS takes each dispatch order out of the stock by itself as
it arrives; the app only guides whoever fetches it: what, from where and
how much, the stops numbered on the plan from the loading door, each time
the nearest.

**Plan.** The warehouse seen from above, as the portal draws it; tapping an
element shows what each level holds. The phone's position is not used.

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
then `flutter run --flavor vender` (or `bearsoft`). Building the APK needs the Docker VM to have about
6 GB of memory.

## Layout

| Path | What |
|---|---|
| `lib/main.dart` | The app: signed in or not, the guide the first time, the warehouse chosen |
| `lib/config.dart` | The gateway's address, the request timeout, the look before anyone signs in, the build and where releases are published |
| `lib/updates.dart` | Whether a newer release of this APK is published |
| `lib/brand.dart` | VENDER's and BearSoft's palettes, logos and theme; the WMS says which (`/v1/wms/me`) |
| `lib/api.dart` | AUTH and the WMS through the gateway |
| `lib/session.dart` | The token, the brand and whether the guide was seen, kept between openings |
| `lib/texts.dart` | What the user reads for each code the services answer |
| `lib/format.dart` | Quantities as the warehouse reads them, and the initial load's progress |
| `lib/warehouse_map.dart` | The plan in metres, the locations and what each holds; search, where a product is, the order to walk |
| `lib/map_source.dart` | The plan and stock of the warehouse chosen, read once and shared by its screens |
| `lib/widgets/code_input.dart` | Reading a code: industrial scanner, typed or camera |
| `lib/widgets/step_track.dart` | The three steps of the walk on their track, in the guide and the walk |
| `lib/widgets/notice.dart` | What was registered or refused, kept on screen until the next action |
| `lib/widgets/reauth_dialog.dart` | The session ran out: the password again, and the request goes on |
| `lib/widgets/plan_view.dart` | The plan drawn, with elements marked, numbered or painted by their expiry light; zoom and tap |
| `lib/widgets/expiry_legend.dart` | What each colour of the expiry plan means, with the company's days |
| `lib/widgets/move_dialog.dart` | Confirms a move or a swap: the units and the vehicle, or by hand |
| `lib/widgets/spot_list.dart` | An element level by level: what each location holds, or empty |
| `lib/widgets/retry.dart` | Why something could not be read, and trying again |
| `lib/screens/` | Sign in, guide, warehouses in use, the five parts of a warehouse (walk, search by location or product, orders, move, plan by stock or expiry), the list to place, an order, unknown code, progress |
| `assets/` | VENDER's and BearSoft's logos |

## Endpoints used

| Method | Path | For |
|---|---|---|
| `POST` | `/v1/auth/login` | Sign in |
| `GET` | `/v1/wms/me` | The look of the user's company |
| `GET` | `/v1/wms/facilities`, `/v1/wms/facilities/{id}/warehouses` | The warehouses the user sees |
| `GET` | `/v1/wms/warehouses/{id}/initial-load` | Progress and the lots still to place |
| `GET` | `/v1/wms/warehouses/{id}/layout` | The plan: walls, aisles, elements with their locations, doors |
| `GET` | `/v1/wms/warehouses/{id}/stock` | What each location holds, its expiry light and the company's ranges |
| `GET` | `/v1/wms/outbound?warehouse_id=` | The dispatch orders and where each part is taken from |
| `GET` | `/v1/wms/codes?value=` | What a code read is: a location, a product or unknown |
| `GET` | `/v1/wms/products` | The catalog, to find an unknown code's product |
| `POST` | `/v1/wms/products/{id}/codes` | Give an unknown code to a product |
| `POST` | `/v1/wms/initial-load/found` | Register what was found in a location; beyond what is to place, only confirmed as a difference |
| `POST` | `/v1/wms/initial-load/found/take-back` | Take back what was registered by mistake |
| `GET` | `/v1/wms/facilities/{id}/vehicles` | The facility's vehicles, to move with one |
| `GET` | `/v1/wms/warehouses/{id}/suggestions` | The moves the WMS suggests |
| `POST` | `/v1/wms/movements` | Move part of a location to another (with a vehicle, the trips) |
| `POST` | `/v1/wms/movements/swap` | Two locations exchange what they hold |

## Two looks, one app

The APK comes in two flavors, the same code: `vender`, with VENDER's icon,
for the companies that come through VENDER, and `bearsoft`, with
BearSoft's, for the rest (`android/app/src/<flavor>/res`). The look inside
the app is the one the WMS gives for the user's company; the flavor only
sets the icon and the look before signing in.

## Signing and releases

The release key never enters the repository (`*.jks`, `*.keystore` and
`android/key.properties` are ignored); it is kept with the databases'
passwords. `android/key.properties`, beside the key:

```properties
storeFile=wms-release.jks
storePassword=...
keyAlias=wms
keyPassword=...
```

`./release.sh` publishes a release: raise `version:` in `pubspec.yaml`
(name+build), then it builds both signed APKs and uploads each with its
`version.json` to the WMS portal's bucket, built for 64-bit ARM only
(arm64-v8a: the Android phones and tablets of the last five years):
`https://wms-vender.com/app/vender/wms.apk` and
`https://wms.bearsoft.com.bo/app/bearsoft/wms.apk`. On opening, an
installed app reads its `version.json` and, when the build is newer,
offers the download above every screen. A build made to develop (no
`WMS_BUILD`) never asks.
