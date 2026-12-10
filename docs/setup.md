# Setup

Tested on a Huawei Mate 60 Pro (HarmonyOS 4.2, Android 12 base). Should work on any Android 10+ phone that
Termux supports. Plan on about an hour of hands-on work, plus however long the first photo download takes
(roughly 30 GB takes a few hours over Wi-Fi).

## 0. Pick the phone

- Enough storage for the whole library plus about 30% headroom. Check iCloud's size in *Settings → Apple ID → iCloud*.
- It stays **plugged in and on Wi-Fi at home**. Turn on the OEM's battery-protection or smart-charging mode
  if it has one.
- Don't let the phone update itself into an OS where Termux stops working. On Huawei, that means staying on
  HarmonyOS 4.x and never moving to 5.x/NEXT.

## 1. Keep the phone alive

Aggressive OEM ROMs kill background apps. This matters more than any other step: if Termux gets killed, nothing
runs.

1. Install **Termux**, **Termux:API** and **Termux:Boot** from F-Droid or GitHub (not the Play Store build),
   plus **Tailscale**.
2. Open Termux:Boot once so it registers.
3. Battery and launch management: set Termux, Termux:API, Termux:Boot and Tailscale to **manual** and allow
   auto-start, secondary launch and background activity. Add them to the battery-optimization whitelist.
4. Keep battery saver **off**.
5. Optional, but needed for Termux:Boot after a reboot on some ROMs: remove the lock-screen PIN. This is a
   trade-off. Keep Find Device on.
6. Optional: from a computer, run `adb tcpip 5555` once after each reboot. The watchdog then uses adb over
   loopback to reconnect Tailscale when its tunnel drops.

## 2. Termux packages and SSH

```bash
pkg update
pkg install git python rclone proot-distro termux-services openssh android-tools
sv-enable sshd                         # sshd on port 8022, key auth only:
mkdir -p ~/.ssh && echo "<your computer's public key>" >> ~/.ssh/authorized_keys
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' $PREFIX/etc/ssh/sshd_config
termux-setup-storage                   # grants /storage/emulated/0 access
```

On your computer, add this to `~/.ssh/config` so the commands in these docs work as written:

```
Host phone
  HostName <phone's tailnet IP>
  Port 8022
  User <output of `whoami` in Termux>
```

## 3. proot Ubuntu with icloudpd and pyicloud

`icloudpd` and `pyicloud` need glibc, so they run inside a proot Ubuntu:

```bash
proot-distro install ubuntu
proot-distro login ubuntu -- bash -lc '
  apt update && apt install -y python3-venv
  python3 -m venv /opt/icloudpd && /opt/icloudpd/bin/pip install icloudpd
  ln -sf /opt/icloudpd/bin/icloudpd /usr/local/bin/icloudpd
  python3 -m venv /opt/pyicloud && /opt/pyicloud/bin/pip install "pyicloud[cli]"
'
```

## 4. Install pocket-vault

```bash
git clone https://github.com/<you>/pocket-vault && cd pocket-vault
./install.sh --check     # dry run
./install.sh
nano ~/.config/pocket-vault/vault.conf   # BACKUP_ROOT, port
```

This installs the scripts into `~/bin`, the `watchdog` and `backup-dash` runit services, and the Termux:Boot
entry. It never touches sign-ins or backup data, so re-running it is how you update.

## 5. Sign in (you type the password and the 2FA code)

In your iCloud settings, keep **Access iCloud Data on the Web** on and **Advanced Data Protection** off.
Without web access none of the tools can reach iCloud.

```bash
ssh -t phone icloud-login     # icloudpd: Apple ID, password, 2FA. Asks once whether it's a China-mainland account
ssh -t phone drive-login      # rclone iCloud Drive: password + 2FA (trust token lasts 30 days)
```

pyicloud (contacts, calendars, reminders, notes) reuses the icloudpd session. Copy the cookies once:

```bash
mkdir -p ~/.icloudpd/pyicloud-session && chmod 700 ~/.icloudpd/pyicloud-session
for f in ~/.icloudpd/cookies/*; do cp "$f" ~/.icloudpd/pyicloud-session/"$(basename "$f").cookiejar"; done
```

## 6. First full copy

```bash
icloud-sync start     # photos, resumable; the watchdog restarts it until it completes once
drive-sync start      # iCloud Drive
icloud-sync status; drive-sync status
```

From then on the nightly job runs at 03:00 every day.

## 7. Dashboard and app

- On the phone: `http://127.0.0.1:8099/`. From your laptop on the tailnet: `http://<phone tailnet IP>:8099/`.
- Optional home-screen app: [android-app.md](android-app.md).

## 8. Check that it survives a reboot

Reboot the phone, wait 2 minutes, and don't unlock it. Then from your computer:

```bash
ssh phone 'sv status $PREFIX/var/service/*; tail -2 $PREFIX/var/log/sv/watchdog/current'
```

All services should show `run` and the watchdog should be printing a line every 2 minutes.
