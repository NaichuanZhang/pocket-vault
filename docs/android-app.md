# Backup Status app

A WebView of about 60 lines pointed at `http://127.0.0.1:8099/`, so the dashboard opens like any other app.
The phone builds it itself in Termux, so you don't need Android Studio or a computer.

```bash
pkg install openjdk-17 aapt d8 apksigner zipalign
cd android
mkdir -p sdk && curl -L -o /tmp/p.zip https://dl.google.com/android/repository/platform-31_r01.zip \
  && unzip -j /tmp/p.zip '*/android.jar' -d sdk/
./build.sh                 # → out/backup-status.apk (signing key generated on first build)
adb install -r out/backup-status.apk    # via adb loopback, or copy the APK and open it in a file manager
```

- `targetSdk 29` with `usesCleartextTraffic`, because the dashboard is plain HTTP on loopback.
- If the dashboard is down, the app shows an offline page with a **Retry** button and the `sv up backup-dash` hint.
- The keystore (`keystore.jks`) and its password (`keystore.pass`) are gitignored. Keep them if you want
  to install updates over the existing app without uninstalling it first.
