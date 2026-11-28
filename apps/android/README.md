# Lonora for Android

Native Android client of the Lonora server, written in Flutter (package `ai.lonora.android`,
Android 8.0 / API 26 and later). Design and architecture: [ARCHITECTURE.md](ARCHITECTURE.md);
server contract and inventories: [docs/android/analysis](../../docs/android/analysis/README.md).

The app is a client only. Agents, schedules, provider keys and trading decisions stay on the
Lonora server; the phone never stores a provider or broker secret.

## Toolchain

| Tool | Version |
|---|---|
| Flutter | 3.47.9 (Dart 3.13.7) |
| JDK | 17 or 21 |
| Android SDK | compileSdk 36, build-tools 36 |

```sh
cd apps/android
flutter pub get --enforce-lockfile
```

## Checks

```sh
dart format --output=none --set-exit-if-changed lib test
flutter analyze
flutter test                      # unit, widget and golden tests
flutter test --update-goldens     # only after reviewing an intended visual change
```

Golden tests render with Roboto from the Flutter SDK cache (`test/design/fonts.dart`), the font
the app uses on Android.

### Real-backend tests

Tests named `*backend*_test.dart` and `test/integration/` talk to a real Lonora server. They are
skipped unless `LONORA_TEST_CREDS` names a JSON file
`{server_url, owner_email, owner_password}` for a **disposable** server:

```sh
LONORA_TEST_CREDS=/path/to/creds.json flutter test test/integration
```

Never point them at a production server. How to run a throwaway local server with the scripted
model fixture: [lonora-local-runtime.md](../../docs/android/analysis/lonora-local-runtime.md).
These tests never call order execution, `POST /api/runs`, webhooks or approval decisions.

## Builds

```sh
flutter build apk --debug                      # ai.lonora.android.debug, debug-signed
flutter build apk --release --build-number=N   # signed release APK
flutter build appbundle --release --build-number=N
```

The Google Play build adds `--dart-define=LONORA_DISTRIBUTION=play` (see
[The Google Play build](#the-google-play-build)); without it a build is the lonora.io build.

`versionName` comes from `pubspec.yaml` (`version:`); `--build-number` sets `versionCode`
(CI uses `1000 + run number` for releases). Debug builds install next to release builds
(`.debug` suffix, label "Lonora Debug").

### Release signing

No key, password or keystore lives in this repository. `android/app/build.gradle.kts` reads the
signing identity, in order, from:

1. Environment variables: `LONORA_ANDROID_KEYSTORE` (path), `LONORA_ANDROID_KEYSTORE_PASSWORD`,
   `LONORA_ANDROID_KEY_ALIAS`, `LONORA_ANDROID_KEY_PASSWORD`.
2. A properties file named by `LONORA_ANDROID_SIGNING_PROPERTIES`, by default
   `~/.config/lonora/android-native/signing.properties`:

   ```properties
   storeFile=upload.p12          # relative to this file, or absolute
   storePassword=…
   keyAlias=…
   keyPassword=…
   ```

A release build without a complete identity stops with an error; it never falls back to the
debug key. Release builds are minified and resource-shrunk (R8, `proguard-rules.pro`) and signed
with APK Signature Scheme v2 and v3.

Verified locally on 2026-11-27 with a throwaway key outside the repository: the release APK
(universal, arm64-v8a + armeabi-v7a + x86_64, about 117 MB because native libraries are stored
uncompressed for each ABI) and the App Bundle (about 95 MB; Google Play serves one ABI per
device) both build, and `apksigner verify` reports schemes v2 and v3.

`tool/release_manifest.py <apk>` prints the package, version, SDK levels, signing-certificate
SHA-256 and file SHA-256 of a built APK as JSON (public metadata only).

### Release build on a build server

`tool/build_release.sh` builds the signed release APK on a plain Linux server with Flutter
3.47.9, JDK 17 or 21, Python 3 and the Android SDK (`ANDROID_HOME`). It writes the two files of
a sideloaded release into the folder it is given:

```sh
# On the build server only (or the properties file described above):
export LONORA_ANDROID_KEYSTORE=/srv/lonora-signing/upload.p12
export LONORA_ANDROID_KEYSTORE_PASSWORD=… LONORA_ANDROID_KEY_ALIAS=… LONORA_ANDROID_KEY_PASSWORD=…

tool/build_release.sh --build-number 1013 /srv/lonora-release
```

- `lonora-android-<version>.apk`, where `<version>` is the `version:` of `pubspec.yaml`
  (`--build-number` sets `versionCode`; without it, the number after `+` is used);
- `lonora-android.json`, its update manifest pointing at
  `https://lonora.io/download/lonora-android-<version>.apk`.

The APK looks for updates at `https://lonora.io/download/lonora-android.json`, so publish both
files under `https://lonora.io/download/`: the APK first, then the manifest (served as
`application/json`, see below). The script runs `flutter pub get --enforce-lockfile` and
`flutter build apk --release --dart-define=LONORA_UPDATE_MANIFEST=…`, then
`tool/release_manifest.py`, and ends by printing the APK's public metadata (file and signer
SHA-256). Before building, it stops with a clear error when the Flutter version is not 3.47.9,
the signing identity is incomplete, or the keystore, the properties file or the properties
file's `storeFile` lies inside this repository, by its real path (through `..` or a symlink
too). The APK and the manifest are only moved into the folder once the APK's version matches
`pubspec.yaml`, so a mismatched build leaves an APK published there untouched. It never prints
a password.

The signing key lives on the build server only, never in this repository or a build log. Back
it up separately: an APK signed with another key cannot update an installed Lonora.
Checked without a build by `flutter test test/tool/build_release_script_test.dart`. Run for
real with a throwaway key outside the repository, on 2026-11-27 from the variables and on
2026-11-28 from a properties file (a relative `storeFile`): each wrote
`lonora-android-1.0.0.apk` (118 MB, `versionCode` 1234 and 1235, signed with schemes v2 and v3)
and its manifest, and printed no password.

### In-app updates (sideloaded builds)

Installs from Google Play update through Play. An APK installed directly looks for updates
only when it was built with the address of a release manifest:

```sh
flutter build apk --release --build-number=N \
  --dart-define=LONORA_UPDATE_MANIFEST=https://releases.example.com/lonora-android.json
```

Without that flag (or with an `http://` address) the build never looks for updates. To publish a release,
upload the APK, then print its manifest and serve it at that address with
`Content-Type: application/json` (UTF-8). Served as anything else (a GitHub release asset comes
as `application/octet-stream`), the app reads no manifest and every check finds no update:

```sh
python3 tool/release_manifest.py build/app/outputs/flutter-apk/app-release.apk \
  --update-manifest https://releases.example.com/lonora-android-1.2.0.apk \
  --notes-ar "…" --notes-en "…" > lonora-android.json
```

```json
{"package": "ai.lonora.android", "version_name": "1.2.0", "version_code": 1012,
 "url": "https://releases.example.com/lonora-android-1.2.0.apk",
 "sha256": "<SHA-256 of the APK file>", "signer_sha256": "<SHA-256 of its signing certificate>",
 "notes": {"ar": "…", "en": "…"}}
```

`sha256` and `signer_sha256` are lower-case hex, read by the script from the file and from
`apksigner` (it refuses an unsigned APK); `tool/build_release.sh` writes them too. The app reads
the manifest at sign-in and on resume (at most every 6 hours) and from About → «Check for
updates», and offers the update when `version_code` (else `version_name`) is newer than its own.
The app ignores a manifest for another package, a link that is not `https`, and the Expo
companion's `/download/lonora.apk` (`ai.lonora.mobile`); the script refuses those links too.
Checked by `python3 -m unittest test/tool/release_manifest_test.py` and
`flutter test test/tool/update_manifest_script_test.dart`.

#### Automatic install (the lonora.io build, Android 12 and later)

Customers of the lonora.io build never download an update by hand
(`lib/platform/updates/self_update.dart`, MainActivity's `ai.lonora.android/updates` channel):

1. **Download.** A manifest with a newer `version_code` and a valid `sha256` starts a download
   in the background into the app's private files (`files/updates/lonora-<versionCode>.apk`).
   On Wi-Fi or Ethernet it starts at once. On any other connection it waits 3 days from when
   that version was first seen, then uses the connection there is; without a connection it
   waits. An interrupted download continues where it stopped (HTTP `Range`) at the next
   return to the app, start or change of connection. The download host must honour `Range` and
   serve the APK uncompressed; a redirect never leaves `https`.
2. **Verification.** The file's SHA-256 must be the manifest's: a file that is not is deleted,
   never installed, and fetched again no sooner than an hour later; after 3 bad files of one
   version the notice takes over. Then Android reads the archive: its package must be this
   app's, its `versionCode` the manifest's `version_code`, and it must be signed with the
   installed app's certificate (or one of its rotation lineage), and by `signer_sha256` when the
   manifest names it (anywhere in the APK's rotation lineage: after a key rotation apksigner
   names the original key first). A file with the manifest's SHA-256 that fails this is
   deleted and the notice takes over at once: fetched again, it would be the same bytes.
3. **Permission.** Once, with Lonora's own short explanation («التحديث التلقائي»), the app opens
   Android's «Install unknown apps» page for Lonora. It asks only while the owner is in the app,
   not during a call or an order. «ليس الآن», or the switch left off, means the notice, and it
   is not asked again.
4. **Install.** A PackageInstaller session that needs no tap (`USER_ACTION_NOT_REQUIRED`), only
   when the app goes to the background (hidden or paused; an update verified before the app was
   closed installs at the first background after the next start, never while the owner has just
   opened it), and never during a voice call (connecting, connected or ending), while an order's
   review, ticket or stop-and-target sheet is open, or while an order or a trade approval's
   decision is on its way (`lib/platform/install_guard.dart`). A call or order that ends while
   the app is still in the background lets it install then. MainActivity hashes the file again
   as it streams it into the session and commits only the manifest's bytes, and only while no
   Lonora screen is started: if the owner comes back while it streams, the session is dropped
   and the next background tries again (`deferred`). On Android 14 and later, once Lonora is its
   own installer of record (after its first automatic update), Android also waits, up to 15
   minutes, until Lonora is not in the foreground and no call is ongoing on the phone; coming
   back to Lonora meanwhile drops the session too. After the commit nothing stops Android from
   replacing the app: an owner who comes back in those seconds sees Lonora close.

Whenever Android still needs the owner, today's notice comes back (once per version), and its
«تنزيل» opens the APK link in the browser: Android 11 or older, the permission refused,
`pending_user_action`, a failure or an aborted session, 3 bad files, or a manifest without
`sha256`. A release still not installed 7 days after it was first seen (a download that never
ends, the explanation never shown) is announced too, while the automatic update goes on. About
and the update sheet keep offering «تنزيل» meanwhile; while Lonora installs the update itself
the sheet says so. The state (the version, its file, whether it was verified, bad
files, the question asked) is in device prefs (`lonora.update.auto`,
`lonora.update.installAsked`) and survives restarts; it is cleared once the new version runs.
Checked by `flutter test test/platform/self_update_test.dart
test/platform/self_update_wiring_test.dart` (fakes of the channel, the download, the
connection and the lifecycle; a loopback server for `Range`).

#### The Google Play build

One flag makes it: `--dart-define=LONORA_DISTRIBUTION=play`, e.g.
`flutter build appbundle --release --build-number=N --dart-define=LONORA_DISTRIBUTION=play`.
Dart then never downloads or installs an update, and Gradle (reading Flutter's `dart-defines`
property) removes `REQUEST_INSTALL_PACKAGES`, `UPDATE_PACKAGES_WITHOUT_USER_ACTION` and the
installer's status receiver from the manifest. Without the flag (any other value too) it is the
lonora.io build. Give the Play build no `LONORA_UPDATE_MANIFEST`: Play updates it. CI builds its
App Bundle with the flag. To confirm, `aapt2 dump permissions` of the built APK lists neither
permission.

#### What only a real phone can confirm

The tests fake Android. Still to be seen on phones (Android 12, 13, 14 and 15, and at least one
Samsung and one Xiaomi):

- that the install really asks nothing once «Install unknown apps» is on (Android's own
  conditions for `USER_ACTION_NOT_REQUIRED`: the app updates itself, its target SDK, some
  manufacturers ask anyway — then the notice takes over);
- that a session committed just after the app went to the background is accepted, that the
  app is replaced cleanly, and how it reopens afterwards (Android does not reopen it by itself);
- whether turning on «Install unknown apps» restarts Lonora (the update then installs at the
  next start);
- that Android itself refuses an APK signed with another key or older than the installed one;
- that a download survives the screen turning off, and resumes after Android stops the app in
  the background;
- that lonora.io (or its CDN) answers `Range` with `206`, so a resumed download does not start
  over;
- that connectivity_plus reports Wi-Fi as expected (a phone hotspot counts as Wi-Fi);
- that coming back to Lonora while the APK streams into the session (a few seconds after
  leaving it) drops the session (`deferred`) and the next background installs it;
- on Android 14+, after a first automatic update: that Lonora is its own installer of record,
  that the install waits during a phone call and goes on when it ends, that coming back to
  Lonora during that wait drops the session, and that a wait longer than 15 minutes ends in
  `deferred`;
- how long Android takes from the commit to the replaced app for a ~120 MB APK (the time an
  owner coming back would see Lonora close);
- after a key rotation (v3.1), that the manifest's `signer_sha256` is among the certificates
  Android reports for the APK.

## CI

`.github/workflows/android.yml` runs format, analyze, tests and a debug APK on every push that
touches `apps/android/`. A manual run with `release: true` also builds the signed release APK
and App Bundle from these repository secrets:

| Secret | Content |
|---|---|
| `LONORA_ANDROID_KEYSTORE_BASE64` | base64 of the upload keystore (PKCS12 or JKS) |
| `LONORA_ANDROID_KEYSTORE_PASSWORD` | keystore password |
| `LONORA_ANDROID_KEY_ALIAS` | key alias |
| `LONORA_ANDROID_KEY_PASSWORD` | key password |

The keystore is restored into the runner's temp folder for the build and deleted afterwards.
