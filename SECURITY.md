# Security

The phone holds the keys to your iCloud account. Treat it like a password manager.

## Secrets on the phone (never commit, print or copy these)

| File | What it grants |
|---|---|
| `~/.icloudpd/cookies/`, `~/.icloudpd/pyicloud-session/` | Live iCloud web sessions. Broader than Photos: Drive, Contacts, Calendar, Notes, Find My |
| `~/.config/rclone/rclone.conf` | The iCloud Drive trust token and your Apple ID password, only *obscured* (reversible), not encrypted. With tier 2: the AWS key and crypt passwords |
| `~/.ssh/authorized_keys` | Who can log in |

`.gitignore` excludes these patterns, but the repo never needs them in the first place.

## Built-in protections

- **Network:** sshd on port 8022 is key-only. The dashboard refuses any client outside loopback and the
  Tailscale ranges (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`), so another device on the same Wi-Fi gets `403`.
- **CSRF:** every POST needs an `X-Backup-Dash: 1` header, which a browser won't send cross-origin without a
  CORS preflight, and the server doesn't answer preflights.
- **Least privilege in the cloud:** the tools only *read* from iCloud and Google. The tier-2 IAM user has no
  `DeleteObject` permission.
- **The dashboard reads logs and file metadata only.** It never opens cookie files or `rclone.conf`.

## Trade-offs to know about

- Removing the lock-screen PIN (needed on some ROMs for Termux:Boot to start after a reboot) means someone
  with physical access to the phone has your iCloud sessions. Keep the phone somewhere safe and keep Find
  Device on.
- Advanced Data Protection must be **off** for iCloud web access to work.

## Reporting

Please open a GitHub security advisory, not a public issue, for anything that leaks credentials or allows
remote access.
