# ASIAir-MCP

An MCP (Model Context Protocol) server that runs **on an ASIAIR Mini** and
exposes the rig — mount, main camera, focuser, filter wheel, session state —
as 40 MCP tools over streamable HTTP (`POST /mcp`, protocol 2025-06-18).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
Computation and target selection happen on a separate machine; this server
does movement and capture.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. It is a standalone hardware-control layer with
no dependency on any particular planning or reduction software.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Single file, Python standard library only (`server.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.py`).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. No pip installs.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## How it talks to the hardware

ASIAIR's own daemons already speak JSON-RPC on the device:

- **Mount** — the native guider daemon on port **4400** (`scope_goto`,
  `scope_set_track_state`, `scope_abort_slew`, …).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. It wants the device's LAN
  address, not localhost; the server auto-detects it.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
- **Camera / focuser / wheel** — the imager daemon on port **4700**
  (`get_connected_cameras`, `get_controls`, `set_control_value`,
  `start_exposure`, `stop_exposure`, …).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. It **rejects non-localhost
  clients** (client verification), which is why this server must run on the
  ASIAIR itself rather than on a workstation.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
- **INDI** (port 7624) is kept only as a fallback path.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. On a stock Mini
  there is no ZWO CCD INDI driver installed and the imager daemon holds the
  camera, so INDI is effectively dead for capture; the native path above is
  the one that works.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Capture hooks the imager's **preview page, single-capture mode** — not
Autorun/Plan programs.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. `start_exposure` is the same call the app makes for a
preview shot; the imager writes `/tmp/zwo/solvetmp.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.fit` (its
annotate/plate-solve scratch file).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Sequences copy each frame to our own
folder at the EMMC Images share root:

```
/boot/Image/MCP-Captures/<utc>[_<session_name>]/frame_NNN.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.fit
```

sibling to `Preview`/`Autorun`/`Plan`, so a companion machine can ingest
frames over SMB during the sequence and delete them after verification.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
`/tmp` is only a fallback if the EMMC root is unwritable.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. A free-space
guard refuses sequences that would overfill the eMMC.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

The capture folder is configurable: set `capture_dir` in
`controller.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.json`, or the `ASIAIR_MCP_CAPTURE_DIR` environment variable
(env wins).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. The default is `MCP-Captures`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Relative paths are taken under
the EMMC image root (`/boot/Image`); absolute paths must also be under
that root.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Path traversal outside the image root is rejected, as are the
reserved ASIAIR folders (`Autorun`, `Preview`, `Plan`, `Live`, `Video`,
`log`).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. `start_sequence` and `get_sequence_status` report the configured
`capture_dir` and the session `smb_path`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

FITS `DATE-OBS` is **exposure start**; astrometry midpoint is
`DATE-OBS + EXPTIME/2`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## How we got access to the ASIAIR (read this first)

An ASIAIR Mini is a small Linux computer (Rockchip RV1126, eMMC storage)
that you own, sitting on your LAN.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. We got a shell on **our own device**
through the signed OTA update path, using a key that ships inside the
public ASIAIR Android app.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Firmware 3.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.1 patched the older command-injection
jailbreak, so we reproduced the app's own client verification and package
signature instead.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

**Full write-up: [docs/ACCESS.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.md](docs/ACCESS.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.md).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.** It covers the port
scan, firmware unpacking, handshake, signature source, and exact
`update_package.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.sh` shape.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. No passwords, tokens, or private keys appear
here or in that document.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

What you need to replicate it on your own hardware:

1.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. **Shell access to your ASIAIR.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.** The signed-OTA path yields a
   sudo-capable `pi` account on firmware 3.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.1.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Do not invoke OTA packages
   during an imaging session.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Make a verified backup/restore plan first.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
2.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. **Change the `pi` password immediately, or go key-only.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.** A
   sudo-capable account with factory credentials on your LAN is the
   biggest risk in this whole setup — bigger than anything in this repo.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
3.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. **Firewall OTA ports 4350/4360 from untrusted hosts.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.** The app's
   signing key is shared across devices, so any host that reaches those
   ports can repeat the same signed-package path.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
4.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Copy `server.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.py` to `/home/pi/asiair-mcp/` and run it (see below).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
   Do **not** run it from `/tmp`: a reboot wipes `/tmp` and takes the
   server (and its config) with it.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. We learned that the hard way.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

You are modifying a device the vendor did not intend to be modified.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
Firmware updates may wipe the systemd unit (it lives on the root
partition, which is normally read-only) and could change or close the
daemon interfaces this server depends on.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Pin your firmware expectations
accordingly and re-verify after every update.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## Install

```bash
mkdir -p /home/pi/asiair-mcp
cp server.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.py /home/pi/asiair-mcp/
# controller.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.json is auto-generated on first run (mode 600) with a random
# operator PIN; see controller.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.example.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.json for the fields.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
python3 /home/pi/asiair-mcp/server.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.py
```

Persistent install with systemd — see `asiair-mcp.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.service.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.example`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. The
root filesystem is read-only; installing the unit requires a temporary
remount read-write, write, remount read-only (the same pattern ASIAIR's
own boot script uses):

```bash
sudo mount -o remount,rw /
sudo cp asiair-mcp.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.service.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.example /etc/systemd/system/asiair-mcp.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.service
sudo systemctl daemon-reload
sudo systemctl enable --now asiair-mcp.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.service
sudo mount -o remount,ro /
```

Environment overrides: `ASIAIR_MCP_BASE` (config/frames directory, default
the script's directory), `ASIAIR_MCP_BIND` (default `0.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.0.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.0.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.0`),
`ASIAIR_MCP_PORT` (default `8765`), `ASIAIR_MCP_TOKEN` (bearer token for
`require_token` mode), `ASIAIR_GUIDER_HOST`, `ASIAIR_IMAGE_ROOT`
(default `/boot/Image`), `ASIAIR_MCP_CAPTURE_DIR` (sequence frame folder,
default `MCP-Captures` under the image root).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## Configuration and safety model

`controller.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.json` (auto-generated, mode 600, **never commit it**):

| Field | Meaning |
|---|---|
| `live_motion_enabled` | Master switch.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. `false` = all motion/exposure tools refuse.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `operator_pin` | Random PIN required by every motion/exposure tool.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `require_token` | If `true`, every MCP request needs `Authorization: Bearer $ASIAIR_MCP_TOKEN`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `min_altitude_deg` | Slew floor.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `max_step_deg` | Maximum single slew step.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `max_sweep_minutes_real` / `max_sweep_hours_sim` | Clearance-sweep limits.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |
| `capture_dir` | Sequence frame folder under the EMMC image root (default `MCP-Captures`; env `ASIAIR_MCP_CAPTURE_DIR` overrides).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Reserved ASIAIR folders and paths outside the image root are rejected.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. |

Guarded tools (slew, tracking, exposure, sequence, focuser, filter,
sweep) require `live_motion_enabled=true` **and** the operator PIN, and
hold an in-memory lease so two clients cannot drive the mount at once.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
`emergency_stop`, `stop_exposure`, and `cancel_sequence` are deliberately
unguarded — stopping must never need a credential.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

**Security warnings, plainly:**

- By default (`require_token=false`) the MCP endpoint is **unauthenticated
  to your LAN**.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Anyone on the network can read state and hit the
  unguarded stop tools; motion still needs the PIN.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Enable `require_token`
  with a real `ASIAIR_MCP_TOKEN`, and/or firewall port 8765 to your
  control machine only.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. **Never expose this port to the internet.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.**
- A slew auto-enables tracking on the mount; turn it back off explicitly
  if you parked.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
- Sequence dither offsets are clamped to 120 arcsec.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. The clearance sweep
  does real hour-angle waypoint slews — supervise it, know your cable
  slack and pier clearance, keep a hand on a stop.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
- The eMMC fills up.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Watch free space; ingest-and-delete from the
  companion machine is the intended pattern.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## Tools (40)

State/read-only: `get_device_info`, `get_health`, `get_site_and_time`,
`get_disk_usage`, `get_app_state`, `get_plan`, `get_recent_logs`,
`list_recent_images`, `get_image_metadata`, `preview_session_arc`
(moves no hardware), `select_target`, `list_obstacle_zones`,
`list_indi_devices`, `get_mount_state`, `run_session_preflight`,
`get_session_report`, `get_sweep_status`, `camera_state`,
`get_last_frame`, `get_sequence_status`, `get_focuser_position`,
`get_filter_wheel_state`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Guarded control: `slew_to_target`, `set_tracking`,
`start_clearance_sweep`, `set_camera`, `start_exposure`,
`start_sequence`, `move_focuser`, `set_filter`, `check_far_side`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Unguarded stop/obstacle writes: `emergency_stop`, `stop_exposure`,
`cancel_sequence`, `cancel_sweep`, `set_obstacle_zone`,
`delete_obstacle_zone`, `persist_obstacle_zones`.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Plus 6 resources (`asiair://status|mount|plan|obstacles|events|logs`) and
4 prompts (`pre_session_preflight`, `plan_clearance_sweep`,
`explain_mount_state`, `troubleshoot_connection`).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

## Status

Working on ASIAIR Mini firmware 15.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.71 with a ZWO AM3N mount, ASI585MC Pro
main camera, ASI220MM Mini guide camera, and EAF focuser.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Mount movement,
native exposure, binning/gain control, and dithered sequences verified
end-to-end.

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address. Licensed under the [MIT License](LICENSE).

Device reconnect:  /  — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (), focuser (), wheel
(), mount (guider ), and guide camera
( + ).  and 
report per-device connection states; /
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.
