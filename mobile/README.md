# Athena Android (Capacitor)

Native shell for the doctor workspace: a local launcher → a configurable Athena server that serves both `/w` and `/api` (same origin, so the session cookie and CSRF work unchanged), plus camera/file capture in the WebView.

## Prerequisites

- Node.js 18+ and npm
- JDK 21 (`export JAVA_HOME=/opt/homebrew/opt/openjdk@21`)
- Android SDK (`export ANDROID_HOME=$HOME/Library/Android/sdk`)
- Built web workspace: from repo root `cd web && npx vite build`

## One-time setup

```sh
cd mobile
npm install
npx cap sync android
```

## Debug APK

```sh
cd mobile
npx cap sync android
cd android
JAVA_HOME=/opt/homebrew/opt/openjdk@21 ANDROID_HOME=$HOME/Library/Android/sdk ./gradlew assembleDebug
mkdir -p ../dist
cp app/build/outputs/apk/debug/app-debug.apk ../dist/athena-debug.apk
```

## Serve API + SPA (dev)

Point the API at the built SPA so the app is same-origin with cookies:

```sh
export PYTHONPATH=src
export ATHENA_DATABASE_URL=postgresql+psycopg://athena:athena@localhost:5433/ws
export ATHENA_API_KEY=ws-dev-service-key
export ATHENA_COOKIE_INSECURE=1
export ATHENA_CORS_ORIGINS="http://localhost:5180,https://localhost"
export ATHENA_SERVE_WEB_DIST="$PWD/web/dist"
# ...FalkorDB etc. as in your usual run script
python -m uvicorn secondlook.api.app:create_app --factory --host 127.0.0.1 --port 8002
```

### USB + emulator

```sh
adb reverse tcp:8000 tcp:8002
```

In the launcher use `http://localhost:8000` (device port forwarded to host `8002`).

### Wi‑Fi phone (no USB)

Use the laptop LAN IP, e.g. `http://192.168.1.42:8002`, with API bound on `0.0.0.0` and `ATHENA_CORS_ORIGINS` including that origin if needed. Prefer HTTPS in non-dev environments.

## Install on device / emulator

```sh
adb install -r mobile/dist/athena-debug.apk
```

## Voice in the app (what works today)

Verified on the emulator (Android 15): record → upload → local Whisper → transcript → read-back.

- The workspace page is loaded from your Athena server, so Capacitor's JS bridge is **not** present on it;
  the native recorder adapter (`web/src/workspace/voice/nativeRecorderAdapter.js`) therefore does not
  run. Voice uses the WebView's own microphone (`getUserMedia`), which needs `RECORD_AUDIO` **and**
  `MODIFY_AUDIO_SETTINGS` (both declared).
- `getUserMedia` only works in a secure context: **`http://localhost` (emulator or a phone over USB with
  `adb reverse`) or HTTPS**. A phone on plain-HTTP Wi-Fi (`http://192.168.x.x`) can use everything
  except voice; type the instruction instead. Fix for later: serve the server over HTTPS, or give the
  app the server URL as Capacitor's `server.url` at start so the bridge (and the native recorder) is
  injected.
- Sessions do not survive closing the app; sign in again after a restart.

## Change server

- Long-press the Athena mark on the launcher (clears saved URL).
- App overflow menu → **Change server**.
- Deep link: `adb shell am start -a android.intent.action.VIEW -d 'athena://settings'`

## Release build (outline)

Do **not** commit keystores.

```sh
keytool -genkey -v -keystore athena-release.keystore -alias athena -keyalg RSA -keysize 2048 -validity 10000
```

In `android/app/build.gradle`, wire signing from env vars, e.g. `ATHENA_ANDROID_STORE_FILE`, `ATHENA_ANDROID_STORE_PASSWORD`, `ATHENA_ANDROID_KEY_ALIAS`, `ATHENA_ANDROID_KEY_PASSWORD`, then:

```sh
cd mobile/android
./gradlew assembleRelease
```

## Security notes

- Debug APK is debuggable; treat as dev-only.
- Cleartext HTTP is limited in `network_security_config.xml` (localhost / emulator loopback); debug builds also allow cleartext via debug-overrides for private LAN testing.
- Production and internet-facing servers **must** use HTTPS.