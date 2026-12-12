#!/data/data/com.termux/files/usr/bin/bash
# Install / update pocket-vault into Termux. Idempotent; never touches sign-ins or backup data.
#   ./install.sh            copy scripts + services, keep existing config
#   ./install.sh --check    show what would change
set -euo pipefail
cd "$(dirname "$0")"
CHECK=${1:-}
SV=$PREFIX/var/service
put() {  # put SRC DST MODE
  if [ -f "$2" ] && cmp -s "$1" "$2"; then return; fi
  echo "update $2"; [ "$CHECK" = --check ] && return
  mkdir -p "$(dirname "$2")"; install -m "$3" "$1" "$2"
}
for f in termux/bin/*; do
  case $f in *.sh|*.py) m=600 ;; *) m=700 ;; esac
  put "$f" "$HOME/bin/$(basename "$f")" $m
done
put dashboard/backup-dash "$HOME/bin/backup-dash" 755
put dashboard/backup-dash.html "$HOME/bin/backup-dash.html" 600
put dashboard/backup-dash-gallery.html "$HOME/bin/backup-dash-gallery.html" 600
chmod 755 "$HOME/bin/gphotos-import" "$HOME/bin/vault-index" "$HOME/bin/tier2-sync" "$HOME/bin/icloud-prune" 2>/dev/null || true
for s in watchdog backup-dash; do
  put termux/service/$s/run "$SV/$s/run" 755
  put termux/service/$s/log/run "$SV/$s/log/run" 755
done
put termux/boot/start-server "$HOME/.termux/boot/start-server" 700
if [ ! -f "$HOME/.config/pocket-vault/vault.conf" ]; then
  echo "create ~/.config/pocket-vault/vault.conf"
  [ "$CHECK" = --check ] || { mkdir -p "$HOME/.config/pocket-vault"; cp config/vault.conf.example "$HOME/.config/pocket-vault/vault.conf"; }
fi
[ "$CHECK" = --check ] && exit 0
# photo index tools (vault-index): metadata, thumbnails, video poster frames
for t in exiftool vipsthumbnail ffmpeg; do command -v $t >/dev/null || { echo "installing exiftool libvips ffmpeg"; apt-get install -y --no-upgrade exiftool libvips ffmpeg; break; }; done
for b in backup-dash gphotos-import vault-index tier2-sync icloud-prune; do ln -sf "$HOME/bin/$b" "$PREFIX/bin/$b"; done
sv restart "$SV/backup-dash" 2>/dev/null || true
echo "done. Dashboard: http://127.0.0.1:${BACKUP_DASH_PORT:-8099}/  (next: see docs/setup.md, step 5 sign-ins)"
