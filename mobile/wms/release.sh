#!/usr/bin/env bash
# Publishes a release of the app: one signed APK per look (VENDER and
# BearSoft), each with the version.json the installed apps read to offer
# the update. The version is pubspec.yaml's (name+build): raise it first.
#
#   ./release.sh            both looks
#   ./release.sh vender     only one
#
# Needs android/key.properties and the release key (kept with the databases'
# passwords), Docker with about 6 GB of memory, and the deploy_ml profile.
set -euo pipefail
cd "$(dirname "$0")"

BUCKET="bearsoft-wms-portal"
DISTRIBUTION="E3DFC400U5HW7L"
PROFILE="deploy_ml"

# Each look downloads from its own site (both are the same bucket) and
# shows its brand before anyone signs in.
site_of() { case "$1" in vender) echo "https://wms-vender.com" ;; *) echo "https://wms.bearsoft.com.bo" ;; esac; }
brand_of() { case "$1" in vender) echo "VENDER" ;; *) echo "BEARSOFT" ;; esac; }

[ -f android/key.properties ] || { echo "Falta android/key.properties (la llave de firma)."; exit 1; }
VERSION_LINE=$(grep -E '^version:' pubspec.yaml | awk '{print $2}')
VERSION="${VERSION_LINE%%+*}"
BUILD="${VERSION_LINE##*+}"
if [ $# -eq 0 ]; then FLAVORS=(vender bearsoft); else FLAVORS=("$@"); fi

for FLAVOR in "${FLAVORS[@]}"; do
    case "$FLAVOR" in vender|bearsoft) ;; *) echo "Aspecto desconocido: $FLAVOR (vender o bearsoft)."; exit 1 ;; esac
    RELEASES="$(site_of "$FLAVOR")/app/${FLAVOR}"
    echo "== ${FLAVOR}: ${VERSION} (${BUILD}) -> ${RELEASES}"
    # 64-bit ARM only: the phones and tablets of the last five years; no
    # 32-bit armv7, and no x86_64 (emulators on a PC).
    docker compose exec -T flutter flutter build apk --release --flavor "$FLAVOR" \
        --target-platform android-arm64 \
        --dart-define=WMS_BRAND="$(brand_of "$FLAVOR")" --dart-define=WMS_BUILD="$BUILD" \
        --dart-define=WMS_RELEASES="$RELEASES"
    # A fresh Gradle daemon for each look: the one left from the first build
    # does not fit in the container's memory beside the second.
    docker compose exec -T -w /app/android flutter ./gradlew --stop -q
    APK="build/app/outputs/flutter-apk/app-${FLAVOR}-release.apk"
    printf '{"build": %s, "version": "%s", "apk": "%s/wms.apk"}\n' "$BUILD" "$VERSION" "$RELEASES" \
        > "build/version-${FLAVOR}.json"
    # One PUT, not `aws s3 cp`: its multipart upload of the APK (tens of MB)
    # ended without an error and without the file in the bucket.
    aws s3api put-object --bucket "$BUCKET" --key "app/${FLAVOR}/wms.apk" --body "$APK" \
        --content-type application/vnd.android.package-archive --cache-control no-cache \
        --profile "$PROFILE" --cli-read-timeout 900 --output text --query ETag
    aws s3 cp "build/version-${FLAVOR}.json" "s3://${BUCKET}/app/${FLAVOR}/version.json" \
        --profile "$PROFILE" --no-progress --content-type application/json --cache-control no-cache
done
aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths '/app/*' \
    --profile "$PROFILE" --query 'Invalidation.Status' --output text
