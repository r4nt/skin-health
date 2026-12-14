# `android-capture` — Thin CameraX Capture-Only Companion

Optional native Android capture companion for phones where mobile browser `getUserMedia` macro focus is insufficient for tiny skin lesions.

## Privacy Architecture

- **Zero photo-cloud leakage:** No gallery/shared-storage APIs, no external storage permissions, and `android:allowBackup="false"` in `AndroidManifest.xml`.
- **App-private scratch storage only:** Captures exclusively to `context.filesDir/pending_captures/<uuid>.jpg`, uploads directly over HTTPS/TLS (`usesCleartextTraffic="false"`), verifies the server-returned SHA-256 digest matches the local file digest, and **deletes the local file immediately**.
- **Crash-safe sweep:** Any orphaned files in `pending_captures/` are wiped on app startup and screen disposal.
- **Cloudflare Access support:** Optional `CF-Access-Client-Id` / `CF-Access-Client-Secret` service token headers for Zero Trust protected tunnels.

## Building

Open `android-capture/` in Android Studio (JDK 17, Android SDK 35) or build an unsigned debug APK on a machine with the Android SDK:

```bash
cd android-capture
gradle assembleDebug
```
