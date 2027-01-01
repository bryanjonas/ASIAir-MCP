# How we got shell access to our ASIAir Mini

This describes the exact path we used on **our own device on our own LAN**.
It contains no passwords, tokens, or private keys. It also contains no
exploit code. The device was ASIAir Mini firmware 3.1 (15.71), model
`Rockchip RV1126 AirMini Board`.

## 1. Reconnaissance

We scanned the device from a Linux host on the same subnet:

- ICMP replied. ARP showed the ZWO MAC address.
- Port 22: `OpenSSH_7.9p1 Raspbian-10+deb10u2`, advertising `publickey,password`.
- Port 80: custom HTTP file server (`Access forbidden` at `/`).
- Ports 139/445: Samba 4.9.5-Debian. Guest share `EMMC Images` was writable.
  We created one probe file and deleted it.
- Ports 4030/4040/4400/4500: `zwoair_guider`.
- Ports 4350/4360: `zwoair_updater`.
- Ports 4700/4800/4801/4900: `zwoair_imager`.
- Port 7624 was closed. No INDI server was running.

A newline-delimited JSON-RPC `test_connection` on port 4700 returned a
`Version` event with `firmware_ver_string: 15.71`. `pi_get_info` returned
the board model. Default `pi`/`raspberry` and `root` SSH logins failed.

## 2. Getting the firmware package

The official Google Drive link for `ASIAIR_v3.1.apk` returned a quota
error. We downloaded the ASIAIR 3.1 XAPK from APKPure instead. The XAPK
contained:

- `asset_pack_0.apk` (963 MB) with `assets/air_pi4`, `assets/air_pi3`,
  and `assets/air_pi_camera` (bzip2-compressed tar archives).
- `config.arm64_v8a.apk` with `lib/arm64-v8a/libopenssllib.so`.

We unpacked `assets/air_pi4`, then `deb/asiair_armhf.deb`, to get
`home/pi/ASIAIR/bin/zwoair_updater`, `run_update_pack.sh`, and
`/home/pi/ASIAIR/config`. We decompiled the app DEX files with `jadx` to
read the RPC method names and parameter shapes.

## 3. What firmware 3.1 changed

Older public jailbreak tools used an unauthenticated command injection in
`zwoair_updater`: `begin_recv` spliced `file_name` into an `md5sum` shell
pipeline via `popen`. Firmware 3.1 rejects shell metacharacters in
`file_name`, so that path no longer works.

Firmware 3.1 adds a signed client handshake. Every control connection must
first send `get_verify_str`, then `verify_client` with a base64 RSA-SHA1
signature over the returned random string. `zwoair_updater` verifies that
signature against a public key it writes to `/tmp/zwo/app_publickey.pem`.

It also verifies update packages with `openssl dgst -sha1 -verify` against
a public key it writes to `/tmp/zwo/my_public.pem`.

## 4. Where the signing key comes from

`libopenssllib.so` contains a hardcoded PEM private key returned by its
`getPrivateKey()` function. The Android app uses it to sign the
`verify_client` challenge. The public half of that key is byte-for-byte
identical to `my_public.pem` embedded in `zwoair_updater`.

This is a **shared ZWO key inside the public app**. It is not the Google
Play app signing key and not a per-device secret. We recovered it from the
public APK; we did not extract anything from the ASIAir. We do not publish
the key here.

## 5. Signed update package

With the handshake key in hand, we used the normal OTA path:

1. Connect to port 4350, call `get_verify_str`, sign the returned string
   with RSA-SHA1, and call `verify_client` with
   `{"sign": <base64>, "data": <string>}`.
2. Build a small tar.bz2 containing one `update_package.sh`:
   - remount `/` read-write,
   - set the `pi` account password to a value we chose (`chpasswd`),
   - `sync`,
   - remount `/` read-only.
   No reboot and no shutdown.
3. Sign the tar.bz2 with RSA-SHA1 using the same app key. Append the raw
   128-byte signature to the file.
4. Open the binary channel on port 4360 first. Send `begin_recv` on port
   4350 with an object parameter containing `file_len`, `file_name`,
   `md5`, and `run_update: true`. Send the signed blob on port 4360.
5. `zwoair_updater` computes the md5, takes the last 128 bytes as
   `update-package.sign`, verifies the package against `my_public.pem`,
   and calls `run_update_pack.sh`. That script extracts the archive into
   `/home/pi/.ZWO/` and executes `update_package.sh`.

Result: SSH as `pi` with the password we set. The `pi` account has
passwordless `sudo`, so `sudo -s` gives a root shell.

## 6. What we did not do

- We did not open the case or touch eMMC hardware.
- We did not reboot or shut down the device. Uptime stayed continuous.
- We restored `/` to read-only after the password change.
- We did not publish credentials, tokens, or the signing key.

## 7. Security consequences

The signing key is public. Any host that can reach ports 4350 and 4360 can
reproduce this and obtain a shell on the device. This is a design
consequence of shipping a shared key in the app, not a secret we found on
the ASIAir.

Recommended mitigations:

1. Firewall ports 4350/4360 from untrusted hosts, and keep the ASIAir off
   guest Wi-Fi.
2. Change the `pi` password immediately, or switch to SSH keys only and
   disable password authentication.
3. Treat any firmware update as a potential reset of shell access and of
   the systemd unit for this MCP server.

The OTA updater is not safe to invoke casually. It expects to own the
device and can restart daemons. Our package intentionally avoided a
reboot, restored the read-only root mount, and left the stock daemons
running.
