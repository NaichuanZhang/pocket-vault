# Shared settings for the iCloud Photos backup (sourced by the other scripts).
# Override any of these in ~/.config/pocket-vault/vault.conf
[ -f "$HOME/.config/pocket-vault/vault.conf" ] && . "$HOME/.config/pocket-vault/vault.conf"
BACKUP_ROOT=${BACKUP_ROOT:-/storage/emulated/0/Backup}
PHOTOS=$BACKUP_ROOT/iCloud-Photos
STATE=$HOME/.icloudpd
CONF=$STATE/config.env          # APPLE_ID=... and DOMAIN=com|cn
LOG=$STATE/logs
mkdir -p "$PHOTOS" "$STATE/cookies" "$LOG"
[ -f "$CONF" ] && . "$CONF"
DOMAIN=${DOMAIN:-com}
# icloudpd is a PyInstaller one-file binary; under proot its self-extraction into
# a temp dir occasionally fails ("Standard library module ... was not found").
# Give each run a fresh private temp dir and retry those startup failures.
run_icloudpd_raw() {
  local t="$STATE/tmp/run.$$.$RANDOM"; mkdir -p "$t"
  proot-distro login ubuntu \
    --bind "$PHOTOS:/photos" --bind "$STATE/cookies:/cookies" --bind "$t:/icloudpd-tmp" -- \
    env TMPDIR=/icloudpd-tmp icloudpd --username "$APPLE_ID" --domain "$DOMAIN" \
      --cookie-directory /cookies --directory /photos "$@"
  local rc=$?; rm -rf "$t"; return $rc
}
run_icloudpd() {
  local i out rc
  for i in 1 2 3 4 5; do
    out=$(mktemp "$STATE/tmp/out.XXXXXX")
    run_icloudpd_raw "$@" 2>&1 | tee "$out"; rc=${PIPESTATUS[0]}
    if grep -q -E "Failed to execute script .icloudpd.|Standard library module .* was not found|base_library.zip" "$out"; then
      rm -f "$out"; echo "[icloud-common] icloudpd startup failed, retry $i/5" >&2; sleep $((i * 5)); continue
    fi
    rm -f "$out"; return $rc
  done
  return 99
}
