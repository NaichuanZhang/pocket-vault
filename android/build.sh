#!/data/data/com.termux/files/usr/bin/bash
# Build Backup Status APK on the phone (Termux: openjdk-17 aapt d8 apksigner). Output: out/backup-status.apk
# Needs sdk/android.jar (API 31+), see docs/android-app.md. Keystore password: $KS_PASS or keystore.pass (generated).
set -euo pipefail
cd "$(dirname "$0")"
J=sdk/android.jar
[ -f "$J" ] || { echo "missing $J (see docs/android-app.md)"; exit 1; }
if [ -z "${KS_PASS:-}" ]; then [ -f keystore.pass ] || head -c 18 /dev/urandom | base64 > keystore.pass; KS_PASS=$(cat keystore.pass); fi
rm -rf out obj && mkdir -p out obj
aapt package -f -M AndroidManifest.xml -S res -I "$J" -F out/unsigned.apk
javac -source 8 -target 8 -bootclasspath "$J" -Xlint:-options -d obj $(find src -name '*.java')
d8 --lib "$J" --min-api 26 --output out $(find obj -name '*.class')
(cd out && aapt add unsigned.apk classes.dex >/dev/null)
[ -f keystore.jks ] || keytool -genkeypair -keystore keystore.jks -storepass "$KS_PASS" -keypass "$KS_PASS" \
  -alias app -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Backup Status" >/dev/null 2>&1
if command -v zipalign >/dev/null; then zipalign -f 4 out/unsigned.apk out/aligned.apk; else cp out/unsigned.apk out/aligned.apk; fi
apksigner sign --ks keystore.jks --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" --out out/backup-status.apk out/aligned.apk
apksigner verify out/backup-status.apk && ls -la out/backup-status.apk
