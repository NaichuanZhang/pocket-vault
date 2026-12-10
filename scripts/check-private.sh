#!/usr/bin/env bash
# Fail if tracked/staged files contain personal data or secrets. Run before every commit
# (the pre-commit hook does it for you: git config core.hooksPath .githooks).
#   scripts/check-private.sh            scan files staged for commit (or all tracked files if none staged)
#   scripts/check-private.sh --all      scan every tracked file
# Extra, never-committed patterns (your own names, emails, hostnames, IPs) go one regex per line
# in .private-patterns at the repo root (gitignored).
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
if [ "${1:-}" = --all ] || [ -z "$(git diff --cached --name-only)" ]; then
  files=$(git ls-files); else files=$(git diff --cached --name-only --diff-filter=ACMR); fi
[ -n "$files" ] || exit 0
txt=$(echo "$files" | while read -r f; do [ -f "$f" ] && grep -Iq . "$f" 2>/dev/null && echo "$f"; done | grep -v '^scripts/check-private.sh$')
fail=0
check() {  # check LABEL REGEX [grep-flags]
  local hits
  hits=$(echo "$txt" | xargs -r grep -HnE ${3:-} -- "$2" 2>/dev/null | grep -v 'allow-private' | grep -vE "${SKIP:-^$}" || true)
  if [ -n "$hits" ]; then echo "✗ $1:"; echo "$hits" | head -20 | sed 's/^/    /'; fail=1; fi
}
# Tailscale/CGNAT host addresses (the 100.64.0.0/10 range literal itself is fine)
SKIP='100\.64\.0\.0/10' check "tailnet / CGNAT host IP"   '\b100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b' 
check "private LAN IP"            '\b(192\.168|10\.[0-9]{1,3})\.[0-9]{1,3}\.[0-9]{1,3}\b'
check "email address"             '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(com|net|org|io|me|cn|dev|edu)\b'
check "Termux app user (u0_aNN)"  '\bu0_a[0-9]+\b'
check "*.ts.net tailnet name"     '[a-z0-9-]+\.ts\.net\b' -i
check "SSH public/private key"    '(ssh-(ed25519|rsa) AAAA|BEGIN [A-Z ]*PRIVATE KEY)'
check "AWS access key"            '\b(AKIA|ASIA)[0-9A-Z]{16}\b'
check "hard-coded password"       '(passw(or)?d|storepass|keypass|secret(_access_key)?)[ ]*=[ ]*[A-Za-z0-9/+]{6,}|pass:[A-Za-z0-9]{4,}' -i
if [ -f .private-patterns ]; then
  while IFS= read -r p; do [ -n "$p" ] && [ "${p#\#}" = "$p" ] && check "personal pattern /$p/" "$p" -i; done < .private-patterns
fi
# images must carry no EXIF (camera, GPS, serial): PNG eXIf chunk or JPEG APP1 Exif
for f in $(echo "$files" | grep -iE '\.(jpe?g|png|heic|webp)$'); do
  if python3 -c 'import sys; d=open(sys.argv[1],"rb").read(); sys.exit(0 if (b"eXIf" in d or b"Exif\x00\x00" in d) else 1)' "$f"; then
    echo "✗ EXIF metadata in $f (strip it, e.g. exiftool -all= $f)"; fail=1; fi
done
[ $fail = 0 ] && echo "✓ no personal data found ($(echo "$files" | wc -l | tr -d ' ') files)"
exit $fail
