# ASIAir-MCP

An MCP (Model Context Protocol) server that runs **on an ASIAIR Mini** and
exposes the rig — mount, main camera, focuser, filter wheel, session state —
as 40 MCP tools over streamable HTTP (`POST /mcp`, protocol 2025-06-18).
Computation and target selection happen on a separate machine; this server
does movement and capture. It is a standalone hardware-control layer with
no dependency on any particular planning or reduction software.

Single file, Python standard library only (`server.py`). No pip installs.

## How it talks to the hardware

ASIAIR's own daemons already speak JSON-RPC on the device:

- **Mount** — the native guider daemon on port **4400** (`scope_goto`,
  `scope_set_track_state`, `scope_abort_slew`, …). It wants the device's LAN
  address, not localhost; the server auto-detects it.
- **Camera / focuser / wheel** — the imager daemon on port **4700**
  (`get_connected_cameras`, `get_controls`, `set_control_value`,
  `start_exposure`, `stop_exposure`, …). It **rejects non-localhost
  clients** (client verification), which is why this server must run on the
  ASIAIR itself rather than on a workstation.
- **INDI** (port 7624) is kept only as a fallback path. On a stock Mini
  there is no ZWO CCD INDI driver installed and the imager daemon holds the
  camera, so INDI is effectively dead for capture; the native path above is
  the one that works.

Capture hooks the imager's **preview page, single-capture mode** — not
Autorun/Plan programs. `start_exposure` is the same call the app makes for a
preview shot; the imager writes `/tmp/zwo/solvetmp.fit` (its
annotate/plate-solve scratch file). Sequences copy each frame to our own
folder at the EMMC Images share root:

```
/boot/Image/MCP-Captures/<utc>[_<session_name>]/frame_NNN.fit
```

sibling to `Preview`/`Autorun`/`Plan`, so a companion machine can ingest
frames over SMB during the sequence and delete them after verification.
`/tmp` is only a fallback if the EMMC root is unwritable. A free-space
guard refuses sequences that would overfill the eMMC.

The capture folder is configurable: set `capture_dir` in
`controller.json`, or the `ASIAIR_MCP_CAPTURE_DIR` environment variable
(env wins). The default is `MCP-Captures`. Relative paths are taken under
the EMMC image root (`/boot/Image`); absolute paths must also be under
that root. Path traversal outside the image root is rejected, as are the
reserved ASIAIR folders (`Autorun`, `Preview`, `Plan`, `Live`, `Video`,
`log`). `start_sequence` and `get_sequence_status` report the configured
`capture_dir` and the session `smb_path`.

FITS `DATE-OBS` is **exposure start**; astrometry midpoint is
`DATE-OBS + EXPTIME/2`.

## How we got access to the ASIAIR (read this first)

An ASIAIR Mini is a small Linux computer (Rockchip RV1126, eMMC storage)
that you own, sitting on your LAN. We got a shell on **our own device**
through the signed OTA update path, using a key that ships inside the
public ASIAIR Android app. Firmware 3.1 patched the older command-injection
jailbreak, so we reproduced the app's own client verification and package
signature instead.

**Full write-up: [docs/ACCESS.md](docs/ACCESS.md).** It covers the port
scan, firmware unpacking, handshake, signature source, and exact
`update_package.sh` shape. No passwords, tokens, or private keys appear
here or in that document.

What you need to replicate it on your own hardware:

1. **Shell access to your ASIAIR.** The signed-OTA path yields a
   sudo-capable `pi` account on firmware 3.1. Do not invoke OTA packages
   during an imaging session. Make a verified backup/restore plan first.
2. **Change the `pi` password immediately, or go key-only.** A
   sudo-capable account with factory credentials on your LAN is the
   biggest risk in this whole setup — bigger than anything in this repo.
3. **Firewall OTA ports 4350/4360 from untrusted hosts.** The app's
   signing key is shared across devices, so any host that reaches those
   ports can repeat the same signed-package path.
4. Copy `server.py` to `/home/pi/asiair-mcp/` and run it (see below).
   Do **not** run it from `/tmp`: a reboot wipes `/tmp` and takes the
   server (and its config) with it. We learned that the hard way.

You are modifying a device the vendor did not intend to be modified.
Firmware updates may wipe the systemd unit (it lives on the root
partition, which is normally read-only) and could change or close the
daemon interfaces this server depends on. Pin your firmware expectations
accordingly and re-verify after every update.

## Install

```bash
mkdir -p /home/pi/asiair-mcp
cp server.py /home/pi/asiair-mcp/
# controller.json is auto-generated on first run (mode 600) with a random
# operator PIN; see controller.example.json for the fields.
python3 /home/pi/asiair-mcp/server.py
```

Persistent install with systemd — see `asiair-mcp.service.example`. The
root filesystem is read-only; installing the unit requires a temporary
remount read-write, write, remount read-only (the same pattern ASIAIR's
own boot script uses):

```bash
sudo mount -o remount,rw /
sudo cp asiair-mcp.service.example /etc/systemd/system/asiair-mcp.service
sudo systemctl daemon-reload
sudo systemctl enable --now asiair-mcp.service
sudo mount -o remount,ro /
```

Environment overrides: `ASIAIR_MCP_BASE` (config/frames directory, default
the script's directory), `ASIAIR_MCP_BIND` (default `0.0.0.0`),
`ASIAIR_MCP_PORT` (default `8765`), `ASIAIR_MCP_TOKEN` (bearer token for
`require_token` mode), `ASIAIR_GUIDER_HOST`, `ASIAIR_IMAGE_ROOT`
(default `/boot/Image`), `ASIAIR_MCP_CAPTURE_DIR` (sequence frame folder,
default `MCP-Captures` under the image root).

## Configuration and safety model

`controller.json` (auto-generated, mode 600, **never commit it**):

| Field | Meaning |
|---|---|
| `live_motion_enabled` | Master switch. `false` = all motion/exposure tools refuse. |
| `operator_pin` | Random PIN required by every motion/exposure tool. |
| `require_token` | If `true`, every MCP request needs `Authorization: Bearer $ASIAIR_MCP_TOKEN`. |
| `min_altitude_deg` | Slew floor. |
| `max_step_deg` | Maximum single slew step. |
| `max_sweep_minutes_real` / `max_sweep_hours_sim` | Clearance-sweep limits. |
| `capture_dir` | Sequence frame folder under the EMMC image root (default `MCP-Captures`; env `ASIAIR_MCP_CAPTURE_DIR` overrides). Reserved ASIAIR folders and paths outside the image root are rejected. |

Guarded tools (slew, tracking, exposure, sequence, focuser, filter,
sweep) require `live_motion_enabled=true` **and** the operator PIN, and
hold an in-memory lease so two clients cannot drive the mount at once.
`emergency_stop`, `stop_exposure`, and `cancel_sequence` are deliberately
unguarded — stopping must never need a credential.

**Security warnings, plainly:**

- By default (`require_token=false`) the MCP endpoint is **unauthenticated
  to your LAN**. Anyone on the network can read state and hit the
  unguarded stop tools; motion still needs the PIN. Enable `require_token`
  with a real `ASIAIR_MCP_TOKEN`, and/or firewall port 8765 to your
  control machine only. **Never expose this port to the internet.**
- A slew auto-enables tracking on the mount; turn it back off explicitly
  if you parked.
- Sequence dither offsets are clamped to 120 arcsec. The clearance sweep
  does real hour-angle waypoint slews — supervise it, know your cable
  slack and pier clearance, keep a hand on a stop.
- The eMMC fills up. Watch free space; ingest-and-delete from the
  companion machine is the intended pattern.

## Tools (40)

State/read-only: `get_device_info`, `get_health`, `get_site_and_time`,
`get_disk_usage`, `get_app_state`, `get_plan`, `get_recent_logs`,
`list_recent_images`, `get_image_metadata`, `preview_session_arc`
(moves no hardware), `select_target`, `list_obstacle_zones`,
`list_indi_devices`, `get_mount_state`, `run_session_preflight`,
`get_session_report`, `get_sweep_status`, `camera_state`,
`get_last_frame`, `get_sequence_status`, `get_focuser_position`,
`get_filter_wheel_state`.

Device reconnect: `connect_devices` / `ensure_connected` — device
connections do not auto-restore after a reboot, so this idempotently
reopens the main camera (`open_camera`), focuser (`open_focuser`), wheel
(`open_wheel`), mount (guider `set_all_connected`), and guide camera
(`set_camera_idx` + `set_connected`). `get_health` and `camera_state`
report per-device connection states; `start_exposure`/`start_sequence`
run a one-shot reconnect preflight. Guider host is detected lazily per
call with retry, so the service starting before Wi-Fi is up no longer
caches a wrong address.

Guarded control: `slew_to_target`, `set_tracking`,
`start_clearance_sweep`, `set_camera`, `start_exposure`,
`start_sequence`, `move_focuser`, `set_filter`, `check_far_side`.

Unguarded stop/obstacle writes: `emergency_stop`, `stop_exposure`,
`cancel_sequence`, `cancel_sweep`, `set_obstacle_zone`,
`delete_obstacle_zone`, `persist_obstacle_zones`.

Plus 6 resources (`asiair://status|mount|plan|obstacles|events|logs`) and
4 prompts (`pre_session_preflight`, `plan_clearance_sweep`,
`explain_mount_state`, `troubleshoot_connection`).

## Status

Working on ASIAIR Mini firmware 15.71 with a ZWO AM3N mount, ASI585MC Pro
main camera, ASI220MM Mini guide camera, and EAF focuser. Mount movement,
native exposure, binning/gain control, and dithered sequences verified
end-to-end. Licensed under the [MIT License](LICENSE).
