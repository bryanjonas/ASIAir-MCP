#!/usr/bin/env python3
"""ASIAir MCP server: read-only by default, guarded local control, INDI hardware interface."""
import calendar
import datetime
import glob
import hmac
import json
import math
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("ASIAIR_MCP_BASE") or os.path.dirname(os.path.abspath(__file__))
TOKEN = os.environ.get("ASIAIR_MCP_TOKEN", "")
PROTOCOL = "2025-06-18"
PORT = int(os.environ.get("ASIAIR_MCP_PORT", "8765"))
# Bind all interfaces by default so a DHCP address change cannot prevent startup.
# Override with ASIAIR_MCP_BIND. (Token auth / IP allowlist: hardening step, later.)
DEVICE_IP = os.environ.get("ASIAIR_MCP_BIND", "0.0.0.0")
def _detect_lan_ip():
    # Guider daemon rejects localhost clients; it wants the LAN address.
    # UDP connect sends no packets, it just picks the egress interface.
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


GUIDER_PORT = 4400
# Guider host is detected lazily per call, never cached at import/boot:
# the service can start before Wi-Fi has a route, and a one-time cached
# address then breaks every mount call until restart. ASIAIR_GUIDER_HOST
# env still pins it explicitly. Last-known-good is only a fallback
# candidate and is invalidated on transport failure.
_GUIDER_STATE = {"last_good": None}
_GUIDER_LOCK = threading.Lock()


def _guider_candidates(detected, last_good, env_host=None):
    """Ordered unique guider host candidates (pure, unit-tested)."""
    if env_host:
        return [env_host]
    out = []
    for host in (detected, last_good):
        if host and host not in out:
            out.append(host)
    return out or ["127.0.0.1"]


def _guider_hosts():
    with _GUIDER_LOCK:
        last_good = _GUIDER_STATE["last_good"]
    return _guider_candidates(_detect_lan_ip(), last_good,
                              os.environ.get("ASIAIR_GUIDER_HOST"))
IMAGER_HOST = "127.0.0.1"  # imager daemon rejects non-localhost clients (verification)
IMAGER_PORT = 4700
SOLVETMP_FITS = "/tmp/zwo/solvetmp.fit"
# Sequence frames go to a configurable folder at the EMMC Images share root
# (/boot/Image, sibling to Preview/Autorun) so a companion machine can
# ingest them over SMB during a sequence. We hook the preview page, not
# Autorun. /tmp is only a fallback if the EMMC root is unwritable.
# Capture folder: env ASIAIR_MCP_CAPTURE_DIR overrides controller.json
# "capture_dir"; default "MCP-Captures". Relative paths are under the image
# root; absolute paths must be under the image root. Reserved ASIAIR
# folders and traversal outside the image root are rejected.
EMMC_IMAGE_ROOT = os.environ.get("ASIAIR_IMAGE_ROOT", "/boot/Image")
DEFAULT_CAPTURE_DIR = "MCP-Captures"
RESERVED_CAPTURE_DIRS = {"autorun", "preview", "plan", "live", "video",
                         "log", "batch_stack_tmp",
                         "system volume information"}
FRAMES_DIR = os.environ.get("ASIAIR_MCP_FRAMES", "/tmp/asiair-mcp/frames")
INDI_HOST = "127.0.0.1"
INDI_PORT = 7624
IMAGE_ROOT = "/boot/Image/Autorun"
LOG_DIR = "/tmp/zwo/log"
LIVE_OBSTACLES = os.path.join(BASE, "obstacles.json")
PERSIST_DIR = "/home/pi/asiair-mcp"
PERSIST_OBSTACLES = os.path.join(PERSIST_DIR, "obstacles.json")
CTRL_CONFIG = os.path.join(BASE, "controller.json")
MAX_ZONES = 50


# ---------- config and helpers ----------

def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _load_ctrl():
    if not os.path.exists(CTRL_CONFIG):
        cfg = {"live_motion_enabled": False,
               "operator_pin": secrets.token_hex(8),
               "min_altitude_deg": 15.0,
               "max_step_deg": 20.0,
               "max_sweep_minutes_real": 15.0,
               "max_sweep_hours_sim": 12.0,
               "capture_dir": DEFAULT_CAPTURE_DIR}
        _write_json(CTRL_CONFIG, cfg)
        os.chmod(CTRL_CONFIG, 0o600)
    try:
        return json.load(open(CTRL_CONFIG))
    except Exception:
        return {"live_motion_enabled": False, "operator_pin": ""}



def _resolve_capture_dir():
    """Return (absolute_dir, smb_relative_dir) for sequence frames.

    Precedence: ASIAIR_MCP_CAPTURE_DIR env, controller.json capture_dir,
    default MCP-Captures. Raises ValueError on traversal outside the image
    root or a reserved ASIAIR folder.
    """
    raw = (os.environ.get("ASIAIR_MCP_CAPTURE_DIR")
           or _load_ctrl().get("capture_dir")
           or DEFAULT_CAPTURE_DIR)
    raw = str(raw).strip()
    if not raw:
        raise ValueError("capture_dir must not be empty")
    root = os.path.realpath(EMMC_IMAGE_ROOT)
    candidate = raw if os.path.isabs(raw) else os.path.join(root, raw)
    candidate = os.path.realpath(candidate)
    if candidate == root or os.path.commonpath([candidate, root]) != root:
        raise ValueError(
            "capture_dir %r must be a subfolder of the image root %s"
            % (raw, root))
    rel = os.path.relpath(candidate, root)
    first = rel.split(os.sep)[0].lower()
    if first in RESERVED_CAPTURE_DIRS:
        raise ValueError(
            "capture_dir %r uses reserved ASIAIR folder %r; choose another"
            % (raw, rel.split(os.sep)[0]))
    return candidate, rel.replace(os.sep, "/")

CTRL = _load_ctrl()
_LEASE_LOCK = threading.Lock()
_LEASE = {"owner": None, "stop": False, "status": None, "report": None}


def _read_site():
    path = "/home/pi/.ZWO/ASIAIR_guider.xml"
    vals = {}
    try:
        with open(path) as f:
            for m in re.finditer(r"<user_location_(lat|lon)[^>]*>([^<]+)</user_location_\1>", f.read()):
                vals[m.group(1)] = float(m.group(2))
    except Exception:
        pass
    return vals


def _jd(dt):
    return (calendar.timegm(dt.utctimetuple()) + dt.microsecond / 1e6) / 86400.0 + 2440587.5


def _norm360(x):
    return x % 360.0


def _alt_az(lat, dec, ha_hours):
    ha = math.radians(ha_hours * 15.0)
    lat_r = math.radians(lat)
    dec_r = math.radians(dec)
    sin_alt = math.sin(lat_r) * math.sin(dec_r) + math.cos(lat_r) * math.cos(dec_r) * math.cos(ha)
    sin_alt = max(-1.0, min(1.0, sin_alt))
    alt = math.degrees(math.asin(sin_alt))
    denom = math.cos(math.radians(alt)) * math.cos(lat_r)
    if abs(denom) < 1e-9:
        az = 0.0
    else:
        cos_az = (math.sin(dec_r) - sin_alt * math.sin(lat_r)) / denom
        cos_az = max(-1.0, min(1.0, cos_az))
        az = math.degrees(math.acos(cos_az))
        if math.sin(ha) > 0:
            az = 360.0 - az
    return alt, az


def _lst_hours(dt, lon):
    jd = _jd(dt)
    gmst = _norm360(280.46061837 + 360.98564736629 * (jd - 2451545.0))
    return _norm360(gmst + lon) / 15.0


def _load_obstacles():
    if not os.path.exists(LIVE_OBSTACLES) and os.path.exists(PERSIST_OBSTACLES):
        try:
            _write_json(LIVE_OBSTACLES, json.load(open(PERSIST_OBSTACLES)))
        except Exception:
            pass
    if not os.path.exists(LIVE_OBSTACLES):
        return []
    try:
        data = json.load(open(LIVE_OBSTACLES))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _guider_rpc_once(host, method, params, timeout):
    s = socket.create_connection((host, GUIDER_PORT), timeout=timeout)
    try:
        s.settimeout(timeout)
        try:
            s.recv(4096)  # banner
        except socket.timeout:
            pass
        msg = {"id": 1, "method": method}
        if params is not None:
            msg["params"] = params
        s.sendall((json.dumps(msg) + "\r\n").encode())
        buf = b""
        end = time.time() + timeout
        while time.time() < end:
            d = s.recv(65536)
            if not d:
                break
            buf += d
            for line in buf.decode(errors="replace").splitlines():
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("id") == 1:
                    return obj
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def _parse_guider_rpc(method, params=None, timeout=3):
    """Guider JSON-RPC with lazy host detection and one re-detect retry.

    A guider error response (code != 0) is a valid answer and is returned
    as-is; only transport failures invalidate the cached host and retry
    with freshly detected candidates.
    """
    last_err = None
    for attempt in range(2):
        for host in _guider_hosts():
            try:
                obj = _guider_rpc_once(host, method, params, timeout)
            except Exception as e:
                last_err = "%s: %s" % (host, e)
                continue
            if obj is not None:
                with _GUIDER_LOCK:
                    _GUIDER_STATE["last_good"] = host
                return obj
            last_err = "%s: no response" % host
        with _GUIDER_LOCK:
            _GUIDER_STATE["last_good"] = None
    return {"error": last_err or "guider unreachable"}


def _clock_sane():
    return datetime.datetime.utcnow().year >= 2025


# ---------- read-only device tools ----------

def get_device_info(args=None):
    info = {"name": "asiair", "checks": {}}
    try:
        cfg = {}
        for line in open("/home/pi/ASIAIR/config"):
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip().strip('"')
        for key in ("version_int", "version_string", "version_remark"):
            if key in cfg:
                info[key] = cfg[key]
        info["checks"]["config"] = "ok"
    except Exception as e:
        info["checks"]["config"] = "error: " + str(e)
    try:
        info["model"] = open("/proc/device-tree/model", "rb").read().decode(errors="replace").rstrip("\x00").strip()
        info["checks"]["model"] = "ok"
    except Exception as e:
        info["checks"]["model"] = "error: " + str(e)
    try:
        info["uptime_seconds"] = float(open("/proc/uptime").read().split()[0])
        info["checks"]["uptime"] = "ok"
    except Exception as e:
        info["checks"]["uptime"] = "error: " + str(e)
    try:
        for line in open("/proc/mounts"):
            parts = line.split()
            if len(parts) >= 4 and parts[1] == "/":
                info["root_mount_options"] = parts[3].split(",")[0]
                break
        info["checks"]["mounts"] = "ok"
    except Exception as e:
        info["checks"]["mounts"] = "error: " + str(e)
    r = _parse_guider_rpc("get_app_state")
    info["guider"] = {"app_state": r.get("result", r.get("error"))}
    info["checks"]["guider_4400"] = "ok" if "result" in r else "error: " + str(r.get("error"))
    return info


def get_health(args=None):
    d = get_device_info()
    indi = INDIClient()
    indi_ok = indi.is_available()
    with _LEASE_LOCK:
        lease = {"owner": _LEASE["owner"], "active": _LEASE["status"] is not None}
    try:
        conns = _device_connections()
        conn_summary = {k: conns[k]["connected"] for k in
                        ("camera", "mount", "focuser", "guide_camera", "wheel")}
    except Exception as e:
        conns, conn_summary = {"error": str(e)}, {}
    return {"device": d,
            "indi_available": indi_ok,
            "native_mount_available": GuiderMount().available(),
            "native_imager_available": ImagerClient().available(),
            "connections": conn_summary,
            "connection_details": conns,
            "sequence_state": get_sequence_status().get("state"),
            "live_motion_enabled": bool(_load_ctrl().get("live_motion_enabled")),
            "lease": lease,
            "clock_sane": _clock_sane(),
            "clock_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")}


def get_site_and_time(args=None):
    site = _read_site()
    return {"latitude_deg": site.get("lat"), "longitude_deg": site.get("lon"),
            "source": "ASIAIR_guider.xml", "device_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "clock_sane": _clock_sane(),
            "warning": None if _clock_sane() else "Device clock appears stale; pass start_utc explicitly"}


def get_disk_usage(args=None):
    out = {}
    for name, path in (("root", "/"), ("tmp", "/tmp"), ("images", "/boot/Image")):
        try:
            st = os.statvfs(path)
            out[name] = {"total_MB": round(st.f_blocks * st.f_frsize / 1048576.0, 1),
                         "free_MB": round(st.f_bavail * st.f_frsize / 1048576.0, 1)}
        except Exception as e:
            out[name] = {"error": str(e)}
    return out


def get_app_state(args=None):
    return {"guider_4400": _parse_guider_rpc("get_app_state"),
            "config_files": [os.path.basename(p) for p in sorted(glob.glob("/home/pi/.ZWO/*.xml"))]}


def get_plan(args=None):
    path = "/home/pi/.ZWO/plan.json"
    if not os.path.exists(path):
        return {"plan": [], "path": path, "exists": False}
    try:
        data = json.load(open(path))
        return {"plan": data, "path": path, "exists": True}
    except Exception as e:
        return {"plan": [], "path": path, "exists": True, "error": str(e)}


def get_recent_logs(args=None):
    n = int(args.get("lines", 40))
    n = max(1, min(n, 200))
    pattern = args.get("pattern", "log_*.txt")
    files = sorted(glob.glob(os.path.join(LOG_DIR, pattern)),
                   key=os.path.getmtime, reverse=True)
    if not files:
        return {"file": None, "lines": []}
    path = files[0]
    try:
        with open(path, errors="replace") as f:
            lines = f.readlines()[-n:]
        return {"file": os.path.basename(path), "lines": [x.rstrip() for x in lines]}
    except Exception as e:
        return {"file": os.path.basename(path), "error": str(e), "lines": []}


def list_recent_images(args=None):
    limit = int(args.get("limit", 20))
    limit = max(1, min(limit, 100))
    files = []
    for root, _, names in os.walk(IMAGE_ROOT):
        for name in names:
            if name.lower().endswith((".fit", ".fits")):
                p = os.path.join(root, name)
                try:
                    files.append((os.path.getmtime(p), os.path.relpath(p, IMAGE_ROOT),
                                  os.path.getsize(p)))
                except Exception:
                    pass
    files.sort(reverse=True)
    return {"count": len(files),
            "images": [{"path": r, "size_bytes": s,
                        "mtime_utc": datetime.datetime.utcfromtimestamp(t).strftime("%Y-%m-%dT%H:%M:%SZ")}
                       for t, r, s in files[:limit]]}


def get_image_metadata(args=None):
    rel = str(args.get("path", ""))
    if not rel or ".." in rel or os.path.isabs(rel):
        raise ValueError("path must be a relative image path")
    full = os.path.abspath(os.path.join(IMAGE_ROOT, rel))
    if not full.startswith(os.path.abspath(IMAGE_ROOT) + os.sep):
        raise ValueError("path outside image root")
    if not os.path.exists(full):
        raise ValueError("image not found")
    header = {}
    with open(full, "rb") as f:
        for i in range(36):
            block = f.read(2880)
            if len(block) < 2880 or (i == 0 and not block.startswith(b"SIMPLE")):
                break
            for i in range(0, 2880, 80):
                card = block[i:i + 80].decode("ascii", errors="replace")
                if card.startswith("END"):
                    return {"path": rel, "header": header}
                m = re.match(r"^([A-Z0-9_]+)\s*=\s*(.+)$", card)
                if m:
                    key = m.group(1).strip()
                    raw = m.group(2).split("/", 1)[0].strip()
                    if raw.startswith("'") and raw.endswith("'"):
                        raw = raw[1:-1].strip()
                    header[key] = raw
    return {"path": rel, "header": header}


# ---------- obstacle tools ----------

def list_obstacle_zones(args=None):
    return {"zones": _load_obstacles(), "live_path": LIVE_OBSTACLES,
            "persistent_path": PERSIST_OBSTACLES}


def set_obstacle_zone(args):
    name = str(args.get("name", "")).strip()
    if not name or len(name) > 60:
        raise ValueError("name must be 1-60 characters")
    min_alt, max_alt, min_az, max_az = (float(args[k]) for k in ("min_alt", "max_alt", "min_az", "max_az"))
    if not (0 <= min_alt <= max_alt <= 90):
        raise ValueError("altitude bounds must satisfy 0 <= min_alt <= max_alt <= 90")
    if not (0 <= min_az <= max_az <= 360):
        raise ValueError("azimuth bounds must satisfy 0 <= min_az <= max_az <= 360")
    zones = _load_obstacles()
    zone = {"name": name, "min_alt": min_alt, "max_alt": max_alt,
            "min_az": min_az, "max_az": max_az}
    replaced = False
    for i, z in enumerate(zones):
        if z.get("name") == name:
            zones[i] = zone
            replaced = True
            break
    if not replaced:
        if len(zones) >= MAX_ZONES:
            raise ValueError("maximum of %d obstacle zones reached" % MAX_ZONES)
        zones.append(zone)
    _write_json(LIVE_OBSTACLES, zones)
    return {"replaced": replaced, "zone": zone, "zones": zones}


def delete_obstacle_zone(args):
    name = str(args.get("name", "")).strip()
    zones = _load_obstacles()
    remaining = [z for z in zones if z.get("name") != name]
    removed = len(remaining) != len(zones)
    if removed:
        _write_json(LIVE_OBSTACLES, remaining)
    return {"removed": removed, "name": name, "zones": remaining}


def persist_obstacle_zones(args=None):
    zones = _load_obstacles()
    cmds = [
        ["sudo", "mount", "-o", "remount,rw", "/"],
        ["sudo", "mkdir", "-p", PERSIST_DIR],
        ["sudo", "cp", LIVE_OBSTACLES, PERSIST_OBSTACLES],
        ["sudo", "chown", "pi:pi", PERSIST_OBSTACLES],
    ]
    try:
        for cmd in cmds:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
            if r.returncode != 0:
                raise RuntimeError(" ".join(cmd) + ": " + r.stderr.decode(errors="replace").strip())
    finally:
        subprocess.run(["sudo", "mount", "-o", "remount,ro", "/"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
    return {"persisted": True, "count": len(zones), "path": PERSIST_OBSTACLES}


# ---------- arc preview ----------

def _arc_samples(args):
    ra_hours = float(args.get("ra_hours", 0.0))
    dec_deg = float(args.get("dec_deg", 0.0))
    duration_hours = float(args.get("duration_hours", 6.0))
    step_minutes = float(args.get("step_minutes", 15.0))
    min_alt = float(args.get("min_altitude_deg", CTRL.get("min_altitude_deg", 15.0)))
    pre_hold_minutes = float(args.get("pre_meridian_hold_minutes", 20.0))
    post_flip_minutes = float(args.get("post_meridian_flip_minutes", 20.0))
    if not (0 <= pre_hold_minutes <= 60):
        raise ValueError("pre_meridian_hold_minutes must be in [0, 60]")
    if not (0 <= post_flip_minutes <= 60):
        raise ValueError("post_meridian_flip_minutes must be in [0, 60]")
    start_str = args.get("start_utc")
    if not (0 <= ra_hours < 24):
        raise ValueError("ra_hours must be in [0, 24)")
    if not (-90 <= dec_deg <= 90):
        raise ValueError("dec_deg must be in [-90, 90]")
    if not (0.25 <= duration_hours <= 12):
        raise ValueError("duration_hours must be in [0.25, 12]")
    if not (1 <= step_minutes <= 60):
        raise ValueError("step_minutes must be in [1, 60]")
    if not (0 <= min_alt <= 90):
        raise ValueError("min_altitude_deg must be in [0, 90]")
    site = _read_site()
    lat = float(args["latitude_deg"]) if "latitude_deg" in args else site.get("lat")
    lon = float(args["longitude_deg"]) if "longitude_deg" in args else site.get("lon")
    site_source = "override" if ("latitude_deg" in args or "longitude_deg" in args) else "ASIAIR_guider.xml"
    if lat is None or lon is None:
        raise ValueError("site coordinates unavailable")
    if start_str:
        start = datetime.datetime.strptime(start_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    else:
        start = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)
    total_minutes = int(round(duration_hours * 60))
    n = min(120, max(1, int(math.floor(total_minutes / step_minutes))))
    obstacles = _load_obstacles()
    ra_deg = ra_hours * 15.0
    samples, below, hits, meridian = [], [], [], None
    prev_ha, prev_t = None, None
    for i in range(n + 1):
        t = start + datetime.timedelta(minutes=i * step_minutes)
        lst = _lst_hours(t, lon)
        ha = ((lst - ra_hours) + 12.0) % 24.0 - 12.0
        alt, az = _alt_az(lat, dec_deg, ha)
        side = "East" if ha < 0 else "West"
        stamp = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        samples.append({"t_utc": stamp, "ha_hours": round(ha, 2),
                        "alt_deg": round(alt, 2), "az_deg": round(az, 2), "pier_side": side})
        if alt < min_alt:
            below.append(stamp)
        for z in obstacles:
            if (z.get("min_alt", -90) <= alt <= z.get("max_alt", 90)
                    and z.get("min_az", 0) <= az <= z.get("max_az", 360)):
                hits.append({"zone": z.get("name"), "t_utc": stamp})
        if prev_ha is not None and prev_ha < 0 <= ha and meridian is None:
            frac = -prev_ha / (ha - prev_ha)
            meridian = (prev_t + datetime.timedelta(minutes=frac * step_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        prev_ha, prev_t = ha, t
    meridian_plan = None
    if meridian is not None:
        m0 = datetime.datetime.strptime(meridian, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        hold_start = m0 - datetime.timedelta(minutes=pre_hold_minutes)
        flip_at = m0 + datetime.timedelta(minutes=post_flip_minutes)
        flip_end = flip_at + datetime.timedelta(minutes=post_flip_minutes)
        fmt = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
        meridian_plan = {
            "hold_start_utc": fmt(hold_start), "meridian_utc": meridian,
            "hold_end_utc": meridian, "pre_hold_minutes": pre_hold_minutes,
            "flip_at_utc": fmt(flip_at), "flip_window_minutes": post_flip_minutes,
            "flip_end_utc": fmt(flip_end),
            "instruction": "Stop motion 20 minutes before the meridian; flip 20 minutes after"
        }
        for s in samples:
            ts = datetime.datetime.strptime(s["t_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            if hold_start <= ts < m0:
                s["phase"] = "pre_meridian_hold"
            elif flip_at <= ts < flip_end:
                s["phase"] = "meridian_flip"
            else:
                s["phase"] = "track"
    else:
        for s in samples:
            s["phase"] = "track"
    alts = [s["alt_deg"] for s in samples]
    return {
        "target": {"ra_hours": ra_hours, "dec_deg": dec_deg},
        "site": {"latitude_deg": round(lat, 4), "longitude_deg": round(lon, 4), "source": site_source},
        "window": {"start_utc": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "duration_hours": duration_hours, "step_minutes": step_minutes,
                   "min_altitude_deg": min_alt,
                   "pre_meridian_hold_minutes": pre_hold_minutes,
                   "post_meridian_flip_minutes": post_flip_minutes},
        "meridian_plan": meridian_plan,
        "summary": {"min_altitude_deg": min(alts), "max_altitude_deg": max(alts),
                    "meridian_crossing_utc": meridian, "below_min_altitude": below,
                    "obstacle_hits": hits, "pier_sides": sorted(set(s["pier_side"] for s in samples)),
                    "sample_count": len(samples)},
        "samples": samples,
    }


def preview_session_arc(args):
    return _arc_samples(args)


def select_target(args):
    """Find a target in the saved ASIAir plan and return its RA and Dec."""
    data = json.load(open("/home/pi/.ZWO/plan.json"))
    name = args.get("target_name")
    plan_idx = int(args.get("plan_index", 0))
    targets = []
    for plan in data:
        for t in plan.get("targets", []):
            coord = t.get("target_coord") or [None, None]
            targets.append({"target_name": t.get("target_name"),
                            "plan_name": plan.get("plan_name"),
                            "ra_hours": coord[0], "dec_deg": coord[1],
                            "merid_flip": plan.get("merid_flip")})
    if name:
        matches = [t for t in targets if t["target_name"] == name]
        if not matches:
            raise ValueError("target not found: " + str(name))
        chosen = matches[0]
    else:
        if not (0 <= plan_idx < len(data)):
            raise ValueError("plan_index out of range")
        t = data[plan_idx].get("targets", [None])[0]
        if not t:
            raise ValueError("no targets in plan")
        coord = t.get("target_coord") or [None, None]
        chosen = {"target_name": t.get("target_name"),
                  "plan_name": data[plan_idx].get("plan_name"),
                  "ra_hours": coord[0], "dec_deg": coord[1],
                  "merid_flip": data[plan_idx].get("merid_flip")}
    out = {"target": chosen, "target_count": len(targets)}
    if args.get("preview", False):
        out["arc"] = _arc_samples({"ra_hours": chosen["ra_hours"], "dec_deg": chosen["dec_deg"],
                                   "duration_hours": args.get("duration_hours", 6),
                                   "start_utc": args.get("start_utc")})
    return out


# ---------- INDI client ----------

class INDIClient(object):
    def __init__(self, host=INDI_HOST, port=INDI_PORT, timeout=2.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = None
        self.vectors = {}
        self.buf = b""

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)
        return True

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def is_available(self):
        try:
            self.connect()
            self.close()
            return True
        except Exception:
            return False

    def _read(self, wait=0.4):
        self.sock.settimeout(0.15)
        end = time.time() + wait
        while time.time() < end:
            try:
                d = self.sock.recv(65536)
                if not d:
                    break
                self.buf += d
            except socket.timeout:
                if self.buf.strip():
                    break
        text = self.buf.decode("utf-8", errors="replace")
        self.buf = b""
        text = re.sub(r"<\?xml[^>]*\?>", "", text).strip()
        if not text:
            return []
        try:
            root = ET.fromstring("<root>" + text + "</root>")
        except Exception:
            return []
        out = []
        for vec in root:
            tag = vec.tag
            dev = vec.attrib.get("device", "")
            name = vec.attrib.get("name", "")
            if not dev or not name:
                continue
            kind = tag[3:] if tag.startswith("def") else (tag[3:] if tag.startswith("set") else "")
            vals = {}
            children = list(vec)
            if children and children[0].tag.startswith("one"):
                for child in children:
                    cn = child.attrib.get("name")
                    if cn:
                        vals[cn] = (child.text or child.attrib.get("value", "")).strip()
            else:
                vals["_state"] = vec.attrib.get("state", "")
            key = (dev, name)
            if tag.startswith("def"):
                self.vectors[key] = {"device": dev, "name": name, "type": kind,
                                     "state": vec.attrib.get("state", ""), "values": vals}
            out.append({"tag": tag, "device": dev, "name": name, "state": vec.attrib.get("state", ""),
                        "values": vals})
        return out

    def get_properties(self):
        self.connect()
        try:
            self.sock.sendall(b"<getProperties version='1.7'/>\n")
            return self._read(0.6)
        finally:
            self.close()

    def send_vector(self, tag, device, name, items):
        self.connect()
        try:
            parts = ["<%s device='%s' name='%s'>" % (tag, device, name)]
            for k, v in items.items():
                parts.append("<one%s name='%s'>%s</one%s>" % (tag[3:-6], k, v, tag[3:-6]))
            parts.append("</%s>\n" % tag)
            self.sock.sendall("".join(parts).encode("utf-8"))
            return self._read(0.4)
        finally:
            self.close()

    def find(self, vector_name, device=None):
        if not self.vectors:
            self.get_properties()
        for (dev, name), vec in self.vectors.items():
            if name == vector_name and (device is None or dev == device):
                return vec
        return None

    def devices(self):
        self.get_properties()
        return sorted(set(dev for dev, _ in self.vectors.keys()))

    def mount_state(self):
        msgs = self.get_properties()
        return {"available": bool(self.vectors),
                "devices": sorted(set(dev for dev, _ in self.vectors.keys())),
                "equatorial_eod_coord": self.find("EQUATORIAL_EOD_COORD"),
                "horizontal_coord": self.find("HORIZONTAL_COORD"),
                "pier_side": self.find("TELESCOPE_PIER_SIDE"),
                "track_state": self.find("TELESCOPE_TRACK_STATE"),
                "park": self.find("TELESCOPE_PARK"),
                "updates": len(msgs)}

    def set_on_coord_set(self, switch):
        vec = self.find("ON_COORD_SET")
        if not vec:
            raise RuntimeError("ON_COORD_SET vector not found")
        return self.send_vector("newSwitchVector", vec["device"], vec["name"], {switch: "On"})

    def slew(self, ra_hours, dec_deg):
        vec = self.find("EQUATORIAL_EOD_COORD")
        if not vec:
            raise RuntimeError("EQUATORIAL_EOD_COORD vector not found")
        self.set_on_coord_set("SLEW")
        return self.send_vector("newNumberVector", vec["device"], vec["name"],
                                {"RA": "%.6f" % ra_hours, "DEC": "%.6f" % dec_deg})

    def abort(self):
        if not self.vectors:
            self.get_properties()
        vec = self.find("TELESCOPE_ABORT_MOTION")
        if not vec:
            return {"aborted": False, "reason": "TELESCOPE_ABORT_MOTION not found"}
        self.send_vector("newSwitchVector", vec["device"], vec["name"], {"ABORT": "On"})
        return {"aborted": True}


# ---------- native guider mount interface (port 4400, no signing key) ----------

class GuiderMount(object):
    """Control the ZWO mount through the ASIAir guider JSON-RPC on port 4400."""

    def name(self):
        return "guider_4400"

    def available(self):
        r = _parse_guider_rpc("get_connected_mount_info", timeout=2)
        return r.get("code") == 0 and isinstance(r.get("result"), dict)

    def state(self):
        out = {"interface": self.name(), "available": True}
        for method in ("get_connected", "get_connected_mount_info", "scope_get_info",
                       "scope_get_ra_dec", "scope_get_horiz_coord",
                       "scope_get_track_state", "scope_get_cap"):
            r = _parse_guider_rpc(method, timeout=2)
            out[method] = r.get("result", r.get("error"))
        return out

    def slew(self, ra_hours, dec_deg):
        return _parse_guider_rpc("scope_goto",
                                 {"ra": ra_hours, "dec": dec_deg, "need_play_sound": False},
                                 timeout=5)

    def abort(self):
        return _parse_guider_rpc("scope_abort_slew", timeout=3)

    def set_track(self, on):
        return _parse_guider_rpc("scope_set_track_state", [bool(on)], timeout=3)


def _active_mount():
    g = GuiderMount()
    if g.available():
        return g
    i = INDIClient()
    if i.is_available():
        return i
    return None


# ---------- guard and controller ----------

def _require_motion(args, label):
    ctrl = _load_ctrl()
    if not ctrl.get("live_motion_enabled"):
        raise ValueError(label + " blocked: live_motion_enabled is false in controller.json")
    pin = str(args.get("operator_pin", ""))
    if not hmac.compare_digest(pin, str(ctrl.get("operator_pin", ""))):
        raise ValueError(label + " blocked: invalid operator_pin")
    return True


def _acquire_lease(owner):
    with _LEASE_LOCK:
        if _LEASE["owner"] is not None:
            raise ValueError("motion lease held by " + str(_LEASE["owner"]))
        _LEASE["owner"] = owner
        _LEASE["stop"] = False
        _LEASE["status"] = {"state": "starting", "owner": owner,
                            "started_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")}
        _LEASE["report"] = None


def _release_lease():
    with _LEASE_LOCK:
        _LEASE["owner"] = None
        _LEASE["stop"] = False


def _check_path(arc):
    hits = arc["summary"]["obstacle_hits"]
    below = arc["summary"]["below_min_altitude"]
    if below:
        raise ValueError("path drops below altitude limit at " + below[0])
    if hits:
        raise ValueError("path enters obstacle zone '%s' at %s" % (hits[0]["zone"], hits[0]["t_utc"]))
    samples = arc["samples"]
    max_step = float(CTRL.get("max_step_deg", 20.0))
    for a, b in zip(samples, samples[1:]):
        d = math.sqrt((a["alt_deg"] - b["alt_deg"]) ** 2 + (a["az_deg"] - b["az_deg"]) ** 2)
        if d > max_step:
            raise ValueError("step too large: %.1f deg > %.1f deg" % (d, max_step))
    return True


def list_indi_devices(args=None):
    c = INDIClient()
    if not c.is_available():
        return {"available": False, "devices": [], "reason": "indiserver not listening on 127.0.0.1:7624"}
    devices = c.devices()
    return {"available": True, "devices": devices, "vector_count": len(c.vectors),
            "vectors": [{"device": d, "name": n, "type": v["type"]}
                        for (d, n), v in sorted(c.vectors.items())]}


def get_mount_state(args=None):
    m = _active_mount()
    if m is None:
        return {"available": False,
                "reason": "no mount interface: guider_4400 and INDI 7624 unavailable"}
    if isinstance(m, GuiderMount):
        return m.state()
    return m.mount_state()


def _restore_track(mount):
    try:
        if isinstance(mount, GuiderMount):
            return mount.set_track(True)
        vec = mount.find("TELESCOPE_TRACK_STATE")
        if vec:
            return mount.send_vector("newSwitchVector", vec["device"], vec["name"], {"TRACK_ON": "On"})
        return {"error": "TRACK_ON vector not found"}
    except Exception as e:
        return {"error": "restore failed: " + str(e)}


def slew_to_target(args):
    _require_motion(args, "slew_to_target")
    ra = float(args.get("ra_hours"))
    dec = float(args.get("dec_deg"))
    if not (0 <= ra < 24 and -90 <= dec <= 90):
        raise ValueError("invalid coordinates")
    _acquire_lease("slew_to_target")
    try:
        m = _active_mount()
        if m is None:
            raise RuntimeError("no mount interface available")
        res = m.slew(ra, dec)
        if isinstance(m, GuiderMount) and res.get("code") != 0:
            raise RuntimeError("scope_goto failed: " + str(res.get("error")))
        return {"slewed": True, "interface": m.name(), "ra_hours": ra, "dec_deg": dec,
                "response": res.get("code") if isinstance(m, GuiderMount) else len(res)}
    finally:
        _release_lease()


def set_tracking(args):
    _require_motion(args, "set_tracking")
    on = bool(args.get("track", True))
    _acquire_lease("set_tracking")
    try:
        m = _active_mount()
        if m is None:
            raise RuntimeError("no mount interface available")
        if isinstance(m, GuiderMount):
            res = m.set_track(on)
            if res.get("code") != 0:
                raise RuntimeError("scope_set_track_state failed: " + str(res.get("error")))
            return {"track": on, "interface": m.name(), "code": res.get("code")}
        vec = m.find("TELESCOPE_TRACK_STATE")
        if not vec:
            raise RuntimeError("TELESCOPE_TRACK_STATE not found")
        switch = "TRACK_ON" if on else "TRACK_OFF"
        res = m.send_vector("newSwitchVector", vec["device"], vec["name"], {switch: "On"})
        return {"track": on, "updates": len(res)}
    finally:
        _release_lease()


def emergency_stop(args=None):
    _SEQ_CANCEL.set()
    with _LEASE_LOCK:
        _LEASE["stop"] = True
    m = _active_mount()
    result = {"stop_requested": True}
    try:
        if m is not None:
            res = m.abort()
            result["abort"] = res if isinstance(m, GuiderMount) else res.get("indi", res)
        else:
            result["abort"] = {"aborted": False, "reason": "no mount interface available"}
    except Exception as e:
        result["abort"] = {"aborted": False, "error": str(e)}
    _release_lease()
    return result


def get_sweep_status(args=None):
    with _LEASE_LOCK:
        return {"lease_owner": _LEASE["owner"], "status": _LEASE["status"],
                "report": _LEASE["report"]}


def cancel_sweep(args=None):
    return emergency_stop()


def _wait_mount_idle(mount, timeout=30.0):
    if not isinstance(mount, GuiderMount):
        return True
    end = time.time() + timeout
    while time.time() < end:
        if _LEASE["stop"]:
            return False
        info = _parse_guider_rpc("scope_get_info", timeout=2).get("result") or {}
        ms = info.get("move_status")
        if ms in ("none", None):
            return True
        time.sleep(0.5)
    return False


def _read_horizon():
    """Read real mount horizon coordinates and pier side."""
    out = {"utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")}
    for method, label in (("scope_get_horiz_coord", "horiz"),
                          ("scope_get_ra_dec", "radec"),
                          ("scope_get_info", "info")):
        r = _parse_guider_rpc(method, timeout=2).get("result")
        if isinstance(r, dict):
            if label == "horiz":
                out["alt_deg"], out["az_deg"] = r[0], r[1]
            elif label == "radec":
                out["ra_hours"], out["dec_deg"] = r[0], r[1]
            else:
                out["pier_side"] = r.get("pier_side")
                out["move_status"] = r.get("move_status")
    return out


def _sweep_worker(arc, real_minutes, hold_real_s=8.0, flip_real_s=8.0):
    sim_hours = arc["window"]["duration_hours"]
    samples = arc["samples"]
    if len(samples) < 2:
        _LEASE["status"] = {"state": "error", "reason": "too few waypoints"}
        return
    sleep_s = max(0.2, (real_minutes * 60.0) / (len(samples) - 1))
    site = arc["site"]
    dec = arc["target"]["dec_deg"]
    done = []
    hold_done = False
    flip_done = False
    flip_check = {}
    c = None
    max_ha_step = 0.25  # 15 minutes of hour angle per relative step on the far side
    try:
        c = _active_mount()
        if c is None:
            raise RuntimeError("no mount interface available")
        if not isinstance(c, GuiderMount):
            c.get_properties()
        for idx, s in enumerate(samples):
            with _LEASE_LOCK:
                if _LEASE["stop"]:
                    _LEASE["status"] = {"state": "cancelled", "completed": len(done)}
                    return
            phase = s.get("phase", "track")
            if phase == "pre_meridian_hold":
                if not hold_done:
                    hold_done = True
                    if isinstance(c, GuiderMount):
                        c.set_track(False)
                    flip_check["before"] = _read_horizon()
                    with _LEASE_LOCK:
                        _LEASE["status"] = {"state": "meridian_hold", "completed": len(done),
                                            "hold_real_s": round(hold_real_s, 1),
                                            "plan": arc.get("meridian_plan"),
                                            "before": flip_check["before"]}
                    time.sleep(hold_real_s)
                    if isinstance(c, GuiderMount):
                        c.set_track(True)
                    with _LEASE_LOCK:
                        if _LEASE["stop"]:
                            _LEASE["status"] = {"state": "cancelled", "completed": len(done)}
                            return
                continue
            if phase == "meridian_flip" and not flip_done:
                flip_done = True
                # Wait for the mount to complete its own meridian flip to the West side
                deadline = time.time() + 40.0
                while time.time() < deadline:
                    h = _read_horizon()
                    if str(h.get("pier_side", "")).lower().startswith("west"):
                        break
                    time.sleep(1.0)
                flip_check["after"] = _read_horizon()
                with _LEASE_LOCK:
                    _LEASE["status"] = {"state": "meridian_flip", "completed": len(done),
                                        "flip_real_s": round(flip_real_s, 1),
                                        "after": flip_check["after"]}
                time.sleep(flip_real_s)
            if not _wait_mount_idle(c, timeout=30.0):
                with _LEASE_LOCK:
                    _LEASE["status"] = {"state": "cancelled", "completed": len(done),
                                        "reason": "stop requested or mount busy timeout"}
                return
            now = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)
            lst = _lst_hours(now, site["longitude_deg"])
            if flip_done and s["ha_hours"] >= 0:
                # Far side: step relative to the mount's current HA to respect meridian limits
                cur = _read_horizon()
                cur_ha = ((lst - cur.get("ra_hours", lst)) + 12.0) % 24.0 - 12.0
                delta = s["ha_hours"] - cur_ha
                if abs(delta) < 0.02:
                    done.append(s)
                    continue
                step = max(-max_ha_step, min(max_ha_step, delta))
                target_ha = cur_ha + step
                t_ra = (lst - target_ha) % 24.0
            else:
                t_ra = (lst - s["ha_hours"]) % 24.0
            res = c.slew(t_ra, dec)
            if isinstance(c, GuiderMount) and res.get("code") != 0:
                raise RuntimeError("scope_goto failed: " + str(res.get("error")))
            done.append(s)
            if not _wait_mount_idle(c, timeout=30.0):
                with _LEASE_LOCK:
                    _LEASE["status"] = {"state": "cancelled", "completed": len(done),
                                        "reason": "stop requested or mount busy timeout"}
                return
            with _LEASE_LOCK:
                _LEASE["status"] = {"state": "running", "completed": len(done),
                                    "total": len(samples), "current": s,
                                    "elapsed_real_s": round(idx * sleep_s, 1),
                                    "simulated_hours": round(sim_hours * idx / (len(samples) - 1), 2),
                                    "hold_done": hold_done, "flip_done": flip_done,
                                    "flip_check": flip_check}
            time.sleep(sleep_s)
        flip_check["final"] = _read_horizon()
        with _LEASE_LOCK:
            _LEASE["status"] = {"state": "complete", "completed": len(done)}
            _LEASE["report"] = {"arc": arc, "waypoints_reached": len(done),
                                "hold_real_s": round(hold_real_s, 1),
                                "flip_real_s": round(flip_real_s, 1),
                                "hold_done": hold_done, "flip_done": flip_done,
                                "flip_check": flip_check,
                                "finished_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")}
    except Exception as e:
        emergency_stop()
        with _LEASE_LOCK:
            _LEASE["status"] = {"state": "error", "reason": str(e), "completed": len(done)}
    finally:
        if c is not None:
            _restore_track(c)
        _release_lease()


def start_clearance_sweep(args):
    _require_motion(args, "start_clearance_sweep")
    if not args.get("polar_aligned", False):
        raise ValueError("polar_aligned must be true before a live sweep")
    real_minutes = float(args.get("real_minutes", 3.0))
    if not (0.2 <= real_minutes <= float(CTRL.get("max_sweep_minutes_real", 15.0))):
        raise ValueError("real_minutes out of allowed range")
    arc = _arc_samples(args)
    _check_path(arc)
    real_per_sim = (real_minutes * 60.0) / (arc["window"]["duration_hours"] * 60.0)
    pre_hold_min = arc["window"]["pre_meridian_hold_minutes"]
    post_flip_min = arc["window"]["post_meridian_flip_minutes"]
    default_pause = min(8.0, max(3.0, pre_hold_min * real_per_sim))
    hold_real_s = float(args.get("hold_real_s", default_pause)) if arc["meridian_plan"] else 0.0
    flip_real_s = float(args.get("flip_real_s", default_pause)) if arc["meridian_plan"] else 0.0
    hold_real_s = max(1.0, min(hold_real_s, 120.0))
    flip_real_s = max(1.0, min(flip_real_s, 120.0))
    _acquire_lease("start_clearance_sweep")
    try:
        m = _active_mount()
        if m is None:
            raise RuntimeError("no mount interface available")
        if isinstance(m, GuiderMount):
            info = m.state().get("scope_get_info") or {}
            if info.get("move_status") not in (None, "none"):
                raise RuntimeError("mount already moving: " + str(info.get("move_status")))
        t = threading.Thread(target=_sweep_worker,
                             args=(arc, real_minutes, hold_real_s, flip_real_s))
        t.daemon = True
        t.start()
        return {"started": True, "waypoints": len(arc["samples"]),
                "real_minutes": real_minutes, "simulated_hours": arc["window"]["duration_hours"],
                "pre_meridian_hold_minutes": pre_hold_min,
                "post_meridian_flip_minutes": post_flip_min,
                "hold_real_s": round(hold_real_s, 1), "flip_real_s": round(flip_real_s, 1),
                "meridian_plan": arc["meridian_plan"], "status": get_sweep_status()}
    except Exception:
        _release_lease()
        raise


def check_far_side(args):
    """Step the mount forward in small hour-angle increments from its current position."""
    _require_motion(args, "check_far_side")
    duration_hours = float(args.get("duration_hours", 2.0))
    step_minutes = float(args.get("step_minutes", 10.0))
    real_minutes = float(args.get("real_minutes", 2.0))
    min_alt = float(args.get("min_altitude_deg", CTRL.get("min_altitude_deg", 15.0)))
    if not (0.25 <= duration_hours <= 4):
        raise ValueError("duration_hours must be in [0.25, 4]")
    if not (2 <= step_minutes <= 30):
        raise ValueError("step_minutes must be in [2, 30]")
    if not (0.2 <= real_minutes <= 10):
        raise ValueError("real_minutes must be in [0.2, 10]")
    site = _read_site()
    lon = float(args["longitude_deg"]) if "longitude_deg" in args else site.get("lon")
    if lon is None:
        raise ValueError("longitude unavailable")
    obstacles = _load_obstacles()
    app_state = _parse_guider_rpc("get_app_state", timeout=2).get("result")
    if app_state != "Stopped":
        raise ValueError("ASIAir app is active (%s); stop app motion first" % app_state)
    _acquire_lease("check_far_side")
    records, violations = [], []
    c = None
    try:
        c = _active_mount()
        if c is None:
            raise RuntimeError("no mount interface available")
        if not isinstance(c, GuiderMount):
            raise RuntimeError("far-side sweep requires the native guider mount interface")
        if not _wait_mount_idle(c, timeout=10.0):
            raise RuntimeError("mount busy; ASIAir app or another client is commanding it")
        start_h = _read_horizon()
        now = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)
        ha0 = ((_lst_hours(now, lon) - start_h["ra_hours"]) + 12.0) % 24.0 - 12.0
        n = int(round(duration_hours * 60 / step_minutes))
        sleep_s = max(0.2, (real_minutes * 60.0) / max(1, n))
        for i in range(1, n + 1):
            with _LEASE_LOCK:
                if _LEASE["stop"]:
                    _LEASE["status"] = {"state": "cancelled", "completed": len(records)}
                    return {"cancelled": True, "records": records, "violations": violations}
            target_ha = ha0 + i * step_minutes / 60.0
            now = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)
            lst = _lst_hours(now, lon)
            t_ra = (lst - target_ha) % 24.0
            res = c.slew(t_ra, start_h["dec_deg"])
            if res.get("code") != 0:
                raise RuntimeError("scope_goto failed: " + str(res.get("error")))
            if not _wait_mount_idle(c, timeout=30.0):
                raise RuntimeError("mount did not finish GoTo")
            h = _read_horizon()
            rec = {"step": i, "sim_minutes": i * step_minutes,
                   "alt_deg": h.get("alt_deg"), "az_deg": h.get("az_deg"),
                   "pier_side": h.get("pier_side"), "ra_hours": h.get("ra_hours")}
            records.append(rec)
            if h.get("alt_deg") is not None and h["alt_deg"] < min_alt:
                violations.append({"step": i, "reason": "below altitude floor", "alt_deg": h["alt_deg"]})
            for z in obstacles:
                if (z.get("min_alt", -90) <= h.get("alt_deg", -999) <= z.get("max_alt", 90)
                        and z.get("min_az", 0) <= h.get("az_deg", -999) <= z.get("max_az", 360)):
                    violations.append({"step": i, "reason": "obstacle " + str(z.get("name")),
                                       "alt_deg": h.get("alt_deg"), "az_deg": h.get("az_deg")})
            with _LEASE_LOCK:
                _LEASE["status"] = {"state": "running", "completed": i, "total": n, "current": rec}
            time.sleep(sleep_s)
        with _LEASE_LOCK:
            _LEASE["status"] = {"state": "complete", "completed": n}
            _LEASE["report"] = {"start": start_h, "records": records, "violations": violations}
        return {"start": start_h, "records": records, "violations": violations}
    except Exception as e:
        emergency_stop()
        with _LEASE_LOCK:
            _LEASE["status"] = {"state": "error", "reason": str(e), "completed": len(records)}
        raise
    finally:
        _restore_track(c)
        _release_lease()


def run_session_preflight(args=None):
    checks = []
    site = get_site_and_time()
    checks.append({"name": "clock", "ok": site["clock_sane"], "detail": site["warning"]})
    disk = get_disk_usage()
    free = disk.get("root", {}).get("free_MB", 0)
    checks.append({"name": "disk", "ok": free >= 200, "detail": "%.1f MB free on /" % free})
    mount = get_mount_state()
    checks.append({"name": "mount", "ok": mount.get("available", False),
                   "detail": mount.get("interface", mount.get("reason", "unavailable"))})
    guider = _parse_guider_rpc("get_app_state")
    checks.append({"name": "guider_idle", "ok": guider.get("result") == "Stopped",
                   "detail": str(guider.get("result", guider.get("error")))})
    zones = list_obstacle_zones()
    checks.append({"name": "obstacles", "ok": True, "detail": "%d zones" % len(zones["zones"])})
    checks.append({"name": "live_motion", "ok": bool(CTRL.get("live_motion_enabled")),
                   "detail": "disabled by default" if not CTRL.get("live_motion_enabled") else "enabled"})
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def get_session_report(args=None):
    with _LEASE_LOCK:
        return {"status": _LEASE["status"], "report": _LEASE["report"]}


# ---------- native imager interface (port 4700, localhost only) ----------

class ImagerClient(object):
    """JSON-RPC client for zwoair_imager. External clients fail verification;
    localhost connections bypass it, so this must run on the Mini itself.
    One connection per call: banner/event tolerant, reconnects every time."""

    _id_lock = threading.Lock()
    _next_id = [1000]

    def rpc(self, method, params=None, timeout=6):
        with ImagerClient._id_lock:
            ImagerClient._next_id[0] += 1
            my_id = ImagerClient._next_id[0]
        msg = {"id": my_id, "method": method}
        if params is not None:
            msg["params"] = params
        s = socket.create_connection((IMAGER_HOST, IMAGER_PORT), timeout=timeout)
        try:
            s.settimeout(0.5)
            s.sendall((json.dumps(msg) + "\r\n").encode())
            buf = b""
            end = time.time() + timeout
            while time.time() < end:
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line.decode(errors="replace"))
                    except Exception:
                        continue  # banner or partial event noise
                    if obj.get("id") == my_id:
                        return obj
                    # else: unsolicited Event (PiStatus, Temperature, ...) - ignore
                try:
                    d = s.recv(65536)
                    if d:
                        buf += d
                    else:
                        break
                except socket.timeout:
                    pass
            return {"error": "no response", "method": method}
        finally:
            try:
                s.close()
            except Exception:
                pass

    def result(self, method, params=None, timeout=6):
        r = self.rpc(method, params, timeout=timeout)
        if r.get("code") != 0:
            raise RuntimeError("imager %s failed: %s" % (method, r.get("error", r)))
        return r.get("result")

    def available(self):
        try:
            return self.rpc("get_camera_state", timeout=3).get("code") == 0
        except Exception:
            return False

    def control(self, name):
        r = self.result("get_control_value", [name])
        return r.get("value") if isinstance(r, dict) else r

    def set_control(self, name, value):
        return self.result("set_control_value", [name, value])


def _pick_main_camera(cameras):
    """Main camera = largest chip area (pure, unit-tested)."""
    cams = [c for c in (cameras or []) if isinstance(c, dict)]
    if not cams:
        return None
    def area(c):
        size = c.get("chip_size") or [0, 0]
        try:
            return int(size[0]) * int(size[1])
        except Exception:
            return 0
    return max(cams, key=area)


def _pick_guide_camera(cameras, main=None):
    """Guide camera = a connected camera that is not the main (pure)."""
    cams = [c for c in (cameras or []) if isinstance(c, dict)]
    main_id = (main or {}).get("id")
    others = [c for c in cams if c.get("id") != main_id]
    return others[0] if others else None


def _device_connections():
    """Connection states for camera/focuser/guide/mount/wheel.

    Device connections do not auto-restore after a reboot: the imager
    lists cameras/focuser but they stay closed until opened, and the
    guider needs mount/camera reconnected explicitly.
    """
    c = ImagerClient()
    out = {}
    cameras = []
    try:
        cameras = c.result("get_connected_cameras") or []
    except Exception as e:
        out["cameras_error"] = str(e)
    main = _pick_main_camera(cameras)
    guide = _pick_guide_camera(cameras, main)
    out["cameras"] = cameras
    try:
        st = c.result("get_camera_state") or {}
        out["camera"] = {"connected": st.get("state") not in (None, "close"),
                         "state": st.get("state"), "name": st.get("name"),
                         "expected": (main or {}).get("name")}
    except Exception as e:
        out["camera"] = {"connected": False, "error": str(e),
                         "expected": (main or {}).get("name")}
    try:
        focusers = c.result("get_connected_focuser") or []
        fst = c.result("get_focuser_state") or {}
        entry = {"connected": fst.get("state") not in (None, "close"),
                 "state": fst.get("state"), "name": fst.get("name"),
                 "available": focusers}
        if entry["connected"]:
            try:
                entry["position"] = c.result("get_focuser_position")
            except Exception as e:
                entry["position_error"] = str(e)
        out["focuser"] = entry
    except Exception as e:
        out["focuser"] = {"connected": False, "error": str(e)}
    try:
        wheels = c.result("get_connected_wheels") or []
        wst = c.result("get_wheel_state") or {}
        out["wheel"] = {"connected": wst.get("state") not in (None, "close"),
                        "state": wst.get("state"), "available": wheels}
    except Exception as e:
        out["wheel"] = {"connected": False, "error": str(e)}
    g = _parse_guider_rpc("get_connected", timeout=3)
    gres = g.get("result") if isinstance(g, dict) else None
    if isinstance(gres, dict):
        out["mount"] = {"connected": bool(gres.get("mount")),
                        "name": gres.get("mount_specify_name") or gres.get("mount_name")}
        gcam = gres.get("camera")
        out["guide_camera"] = {
            "connected": bool(gcam),
            "name": (gcam or {}).get("name") if isinstance(gcam, dict) else None,
            "expected": (guide or {}).get("name")}
    else:
        err = g.get("error") if isinstance(g, dict) else str(g)
        out["mount"] = {"connected": False, "error": err}
        out["guide_camera"] = {"connected": False, "error": err,
                               "expected": (guide or {}).get("name")}
    with _GUIDER_LOCK:
        out["guider_host_last_good"] = _GUIDER_STATE["last_good"]
    out["guider_host_candidates"] = _guider_hosts()
    return out


def connect_devices(args=None):
    """Reconnect devices that do not auto-restore after reboot.

    Args (all default true): camera, mount, focuser, guide_camera, wheel.
    Idempotent: already-connected devices are left alone. No motion and
    no exposure; safe to call from preflight.
    """
    args = args or {}
    want = {k: bool(args.get(k, True))
            for k in ("camera", "mount", "focuser", "guide_camera", "wheel")}
    before = _device_connections()
    actions = []
    c = ImagerClient()
    cameras = before.get("cameras") or []
    main = _pick_main_camera(cameras)
    guide = _pick_guide_camera(cameras, main)

    def act(label, fn):
        try:
            r = fn()
            actions.append({"device": label, "ok": True, "result": r})
        except Exception as e:
            actions.append({"device": label, "ok": False, "error": str(e)})

    if want["camera"] and not before["camera"]["connected"]:
        if main is None:
            actions.append({"device": "camera", "ok": False,
                            "error": "no camera listed by imager"})
        else:
            act("camera", lambda: c.result("open_camera", [main.get("id", 0)]))
    if want["focuser"] and not before["focuser"]["connected"]:
        avail = before["focuser"].get("available") or []
        if not avail:
            actions.append({"device": "focuser", "ok": False,
                            "error": "no focuser listed by imager"})
        else:
            fid = avail[0].get("id", 0) if isinstance(avail[0], dict) else 0
            act("focuser", lambda: c.result("open_focuser", [fid]))
    if want["wheel"] and not before["wheel"]["connected"]:
        avail = before["wheel"].get("available") or []
        if avail:
            wid = avail[0].get("id", 0) if isinstance(avail[0], dict) else 0
            act("wheel", lambda: c.result("open_wheel", [wid]))
    if want["mount"] and not before["mount"]["connected"]:
        def _mount():
            r = _parse_guider_rpc("set_all_connected", [True], timeout=10)
            if r.get("code") != 0:
                r2 = _parse_guider_rpc("set_connected", [{"mount": True}], timeout=10)
                if r2.get("code") != 0:
                    raise RuntimeError("set_all_connected: %s; set_connected: %s"
                                       % (r.get("error"), r2.get("error")))
                return r2.get("result")
            return r.get("result")
        act("mount", _mount)
    if want["guide_camera"] and not before["guide_camera"]["connected"]:
        if guide is None:
            actions.append({"device": "guide_camera", "ok": False,
                            "error": "no second camera listed for guiding"})
        else:
            def _guide():
                r = _parse_guider_rpc("set_camera_idx", [guide.get("id", 0)], timeout=5)
                if r.get("code") != 0:
                    raise RuntimeError("set_camera_idx: %s" % r.get("error"))
                r = _parse_guider_rpc("set_connected", [{"camera": True}], timeout=10)
                if r.get("code") != 0:
                    raise RuntimeError("set_connected camera: %s" % r.get("error"))
                return r.get("result")
            act("guide_camera", _guide)
    if actions:
        time.sleep(1.0)
    after = _device_connections()
    return {"before": before, "actions": actions, "after": after,
            "all_connected": all(after[k]["connected"] for k in
                                 ("camera", "mount", "focuser", "guide_camera")
                                 if want[k])}


# Alias: preflight-style name for the same idempotent reconnect.
ensure_connected = connect_devices


def _fits_header(path):
    header = {}
    with open(path, "rb") as f:
        for _ in range(36):
            block = f.read(2880)
            if len(block) < 2880 or not block.startswith(b"SIMPLE") and not header:
                if len(block) < 2880:
                    break
            done = False
            for i in range(0, 2880, 80):
                card = block[i:i + 80].decode("ascii", errors="replace")
                if card[:3] == "END" and card[3:].strip() == "":
                    done = True
                    break
                m = re.match(r"^([A-Z0-9_\-]+)\s*=\s*(.+)$", card)
                if m:
                    raw = m.group(2).split("/", 1)[0].strip()
                    if raw.startswith("'") and raw.endswith("'"):
                        raw = raw[1:-1].strip()
                    header[m.group(1).strip()] = raw
            if done:
                break
    return header


def _frame_metadata(path):
    st = os.stat(path)
    header = {}
    try:
        header = _fits_header(path)
    except Exception as e:
        header = {"_parse_error": str(e)}
    keys = ("DATE-OBS", "EXPOSURE", "EXPTIME", "GAIN", "CCD-TEMP", "FOCALLEN",
            "INSTRUME", "FOCUSPOS", "NAXIS1", "NAXIS2", "XBINNING", "YBINNING",
            "RA", "DEC", "OBJCTRA", "OBJCTDEC", "SITELAT", "SITELONG")
    return {"path": path, "size_bytes": st.st_size,
            "mtime_utc": datetime.datetime.utcfromtimestamp(st.st_mtime).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "header": {k: header[k] for k in keys if k in header}}


def camera_state(args=None):
    c = ImagerClient()
    out = {"interface": "imager_4700_localhost", "available": False}
    try:
        out["connected_cameras"] = c.result("get_connected_cameras")
        out["available"] = True
    except Exception as e:
        out["error"] = str(e)
        return out
    for label, method, params in (
            ("app_state", "get_app_state", None),
            ("camera_state", "get_camera_state", None),
            ("camera_info", "get_camera_info", None),
            ("binning", "get_camera_bin", None),
            ("focal_length_mm", "get_focal_length", None),
            ("subframe", "get_subframe", None),
            ("focuser_position", "get_focuser_position", None),
            ("wheel_state", "get_wheel_state", None),
            ("last_solve_result", "get_last_solve_result", None),
            ("image_save_path", "get_image_save_path", None)):
        try:
            out[label] = c.result(method, params)
        except Exception as e:
            out[label] = {"error": str(e)}
    controls = {}
    try:
        for ctl in c.result("get_controls") or []:
            name = ctl.get("name")
            entry = dict(ctl)
            try:
                entry["value"] = c.control(name)
            except Exception as e:
                entry["value_error"] = str(e)
            controls[name] = entry
    except Exception as e:
        controls = {"error": str(e)}
    out["controls"] = controls
    # Temperature control is in tenths of a degree C (e.g. -200 = -20.0C).
    temp = controls.get("Temperature", {}).get("value") if isinstance(controls, dict) else None
    out["sensor_temp_c"] = (temp / 10.0) if isinstance(temp, (int, float)) else None
    try:
        out["connections"] = _device_connections()
    except Exception as e:
        out["connections"] = {"error": str(e)}
    out["sequence"] = get_sequence_status()
    return out


def _validate_camera_params(args):
    exp = args.get("exposure_seconds", args.get("seconds"))
    gain = args.get("gain")
    binning = args.get("binning", args.get("bin"))
    if exp is not None:
        exp = float(exp)
        if not (0.001 <= exp <= 600):
            raise ValueError("exposure_seconds must be in [0.001, 600]")
    if gain is not None:
        gain = int(gain)
        if not (0 <= gain <= 450):
            raise ValueError("gain must be in [0, 450]")
    if binning is not None:
        binning = int(binning)
        if binning not in (1, 2, 3, 4):
            raise ValueError("binning must be 1, 2, 3 or 4")
    return exp, gain, binning


def _apply_camera_params(c, exp, gain, binning):
    applied = {}
    if gain is not None:
        c.set_control("Gain", gain)
        applied["gain"] = c.control("Gain")
    if binning is not None:
        c.result("set_camera_bin", [binning])
        applied["binning"] = c.result("get_camera_bin")
    if exp is not None:
        c.set_control("Exposure", int(round(exp * 1000000)))
        applied["exposure_us"] = c.control("Exposure")
        applied["exposure_seconds"] = applied["exposure_us"] / 1000000.0
    return applied


def set_camera(args):
    _require_motion(args, "set_camera")
    exp, gain, binning = _validate_camera_params(args)
    if exp is None and gain is None and binning is None:
        raise ValueError("nothing to set: pass exposure_seconds, gain and/or binning")
    _acquire_lease("set_camera")
    try:
        return {"applied": _apply_camera_params(ImagerClient(), exp, gain, binning)}
    finally:
        _release_lease()


def _capture_idle(c):
    st = c.result("get_app_state") or {}
    cap = st.get("capture") or {}
    return (not cap.get("is_working")) and cap.get("state") in ("idle", None), cap


def _expose_once(c, seconds, cancel_event=None):
    """Start one preview exposure and wait for solvetmp.fit to be rewritten.
    Returns frame record. DATE-OBS in the FITS header is exposure start."""
    before_mtime = os.path.getmtime(SOLVETMP_FITS) if os.path.exists(SOLVETMP_FITS) else 0
    started = datetime.datetime.utcnow()
    started_epoch = time.time()
    r = c.rpc("start_exposure", {"keep_autosave_dev": True}, timeout=10)
    if r.get("code") != 0:
        raise RuntimeError("start_exposure failed: %s" % r.get("error", r))
    deadline = time.time() + seconds + 90
    saw_working = False
    while time.time() < deadline:
        if cancel_event is not None and cancel_event.is_set():
            try:
                c.rpc("stop_exposure", timeout=5)
            except Exception:
                pass
            raise RuntimeError("exposure cancelled")
        if _LEASE.get("stop"):
            raise RuntimeError("exposure stopped by emergency_stop")
        idle, cap = _capture_idle(c)
        if not idle:
            saw_working = True
        # solvetmp.fit briefly disappears while annotate/solve runs, then returns.
        mtime = os.path.getmtime(SOLVETMP_FITS) if os.path.exists(SOLVETMP_FITS) else 0
        if mtime > before_mtime and idle and time.time() > started_epoch + min(seconds, 1.0):
            # Let the writer finish flushing before stat/copy.
            size1 = os.path.getsize(SOLVETMP_FITS)
            time.sleep(0.5)
            if os.path.exists(SOLVETMP_FITS) and os.path.getsize(SOLVETMP_FITS) == size1 \
                    and os.path.getmtime(SOLVETMP_FITS) == mtime:
                break
        time.sleep(0.25)
    else:
        raise RuntimeError("exposure did not complete within %.0fs (saw_working=%s)"
                           % (seconds + 90, saw_working))
    ended = datetime.datetime.utcnow()
    rec = {"started_utc": started.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
           "ended_utc": ended.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
           "exposure_seconds": seconds}
    rec.update(_frame_metadata(SOLVETMP_FITS))
    return rec


def start_exposure(args):
    _require_motion(args, "start_exposure")
    exp, gain, binning = _validate_camera_params(args)
    if exp is None:
        exp = 1.0
    wait = args.get("wait", True)
    _acquire_lease("start_exposure")
    try:
        # Preflight: camera connection does not auto-restore after reboot.
        conn = connect_devices({"camera": True, "mount": False,
                                "focuser": False, "guide_camera": False,
                                "wheel": False})
        if not conn["after"]["camera"]["connected"]:
            raise RuntimeError("camera not connected and reconnect failed: %s"
                               % conn["actions"])
        c = ImagerClient()
        applied = _apply_camera_params(c, exp, gain, binning)
        if not wait:
            r = c.rpc("start_exposure", {"keep_autosave_dev": True}, timeout=10)
            if r.get("code") != 0:
                raise RuntimeError("start_exposure failed: %s" % r.get("error", r))
            return {"started": True, "applied": applied,
                    "note": "poll get_last_frame / camera_state for completion"}
        rec = _expose_once(c, exp)
        rec["applied"] = applied
        return rec
    finally:
        _release_lease()


def stop_exposure(args=None):
    _SEQ_CANCEL.set()
    try:
        r = ImagerClient().rpc("stop_exposure", timeout=5)
        return {"aborted": r.get("code") == 0, "interface": "imager_4700_localhost",
                "code": r.get("code"), "error": r.get("error"),
                "sequence_cancel_requested": True}
    except Exception as e:
        return {"aborted": False, "interface": "imager_4700_localhost", "error": str(e)}


def get_last_frame(args=None):
    if not os.path.exists(SOLVETMP_FITS):
        return {"available": False, "path": SOLVETMP_FITS}
    out = {"available": True}
    out.update(_frame_metadata(SOLVETMP_FITS))
    return out


# ---------- sequence ----------

_SEQ_LOCK = threading.Lock()
_SEQ_CANCEL = threading.Event()
_SEQ = {"state": "idle", "frames": []}


def get_sequence_status(args=None):
    with _SEQ_LOCK:
        status = json.loads(json.dumps(_SEQ))
    try:
        cap_abs, cap_rel = _resolve_capture_dir()
        status["capture_dir"] = cap_abs
        status["capture_smb_path"] = cap_rel
    except Exception as e:
        status["capture_dir_error"] = str(e)
    return status


def _sanitize_session_name(raw):
    if raw is None:
        return None
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(raw)).strip("-_")[:40].strip("-_")
    if not name:
        raise ValueError("session_name must contain [A-Za-z0-9_-] characters")
    return name


def _prepare_sequence_output(session_name, count, binning):
    """Create the session output dir and enforce the free-space guard.

    Primary: <capture_dir>/<session>/ under the EMMC image root
    (SMB-visible; default MCP-Captures). Falls back to /tmp only if the
    EMMC root is unwritable. Invalid capture_dir config raises ValueError
    (no silent fallback). Raises ValueError if free space cannot hold
    count frames plus a 200MB margin.
    """
    capture_abs, capture_rel = _resolve_capture_dir()
    stamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    session = stamp + ("_" + session_name if session_name else "")
    b = binning or 1
    frame_bytes = int(math.ceil(3840 / b) * math.ceil(2160 / b) * 2 + 100000)
    estimate = count * frame_bytes + 200 * 1024 * 1024
    candidates = [(os.path.join(capture_abs, session),
                   capture_rel + "/" + session, "emmc"),
                  (os.path.join(FRAMES_DIR, session), None, "tmpfs_fallback")]
    last_err = None
    for out_dir, smb_path, storage in candidates:
        try:
            os.makedirs(out_dir, exist_ok=True)
            if not os.access(out_dir, os.W_OK):
                raise OSError("not writable: %s" % out_dir)
        except OSError as e:
            last_err = e
            continue
        st = os.statvfs(out_dir)
        free = st.f_bavail * st.f_frsize
        if free < estimate:
            try:
                os.rmdir(out_dir)
            except OSError:
                pass
            raise ValueError(
                "insufficient free space on %s (%s): need ~%.0f MB "
                "(%d frames x ~%.1f MB + 200 MB margin), have %.0f MB"
                % (storage, out_dir, estimate / 1e6, count,
                   frame_bytes / 1e6, free / 1e6))
        return {"session": session, "output_dir": out_dir,
                "capture_dir": capture_abs, "capture_smb_path": capture_rel,
                "smb_path": smb_path, "storage": storage,
                "estimated_bytes": estimate, "free_bytes_before": free}
    raise RuntimeError("no writable sequence output dir (EMMC or /tmp): %s" % last_err)


def _dither_offset(mount, index, dither_arcsec):
    """Small deterministic spiral offset slew from current position."""
    pos = _parse_guider_rpc("scope_get_ra_dec", timeout=3).get("result")
    if not (isinstance(pos, list) and len(pos) >= 2):
        raise RuntimeError("cannot read mount position for dither: %s" % pos)
    ra_h, dec_deg = float(pos[0]), float(pos[1])
    ang = index * 2.399963  # golden angle spiral
    dx = dither_arcsec * math.cos(ang)   # arcsec on sky, east
    dy = dither_arcsec * math.sin(ang)   # arcsec, north
    cos_dec = max(0.02, abs(math.cos(math.radians(dec_deg))))
    new_ra = (ra_h + dx / (3600.0 * 15.0 * cos_dec)) % 24.0
    new_dec = max(-90.0, min(90.0, dec_deg + dy / 3600.0))
    res = mount.slew(new_ra, new_dec)
    if isinstance(mount, GuiderMount) and res.get("code") != 0:
        raise RuntimeError("dither slew failed: %s" % res.get("error"))
    _wait_mount_idle(mount, timeout=60)
    return {"from_ra_hours": ra_h, "from_dec_deg": dec_deg,
            "to_ra_hours": new_ra, "to_dec_deg": new_dec,
            "dx_arcsec": round(dx, 2), "dy_arcsec": round(dy, 2),
            "note": "slew auto-enables tracking"}


def _sequence_worker(cfg):
    frames = []
    try:
        c = ImagerClient()
        applied = _apply_camera_params(c, cfg["exposure_seconds"], cfg["gain"], cfg["binning"])
        with _SEQ_LOCK:
            _SEQ["applied"] = applied
        out_dir = cfg["output_dir"]
        os.makedirs(out_dir, exist_ok=True)
        mount = _active_mount() if cfg["dither_arcsec"] > 0 else None
        if cfg["dither_arcsec"] > 0 and mount is None:
            raise RuntimeError("dither requested but no mount interface available")
        for i in range(1, cfg["count"] + 1):
            if _SEQ_CANCEL.is_set() or _LEASE.get("stop"):
                raise RuntimeError("sequence cancelled")
            rec = {"index": i}
            if mount is not None and i > 1:
                rec["dither"] = _dither_offset(mount, i, cfg["dither_arcsec"])
            frame = _expose_once(c, cfg["exposure_seconds"], cancel_event=_SEQ_CANCEL)
            dest = os.path.join(out_dir, "frame_%03d.fit" % i)
            shutil.copyfile(SOLVETMP_FITS, dest)
            frame["saved_path"] = dest
            if cfg.get("smb_path"):
                frame["smb_path"] = cfg["smb_path"] + "/frame_%03d.fit" % i
            frame["saved_size_bytes"] = os.path.getsize(dest)
            rec.update(frame)
            frames.append(rec)
            with _SEQ_LOCK:
                _SEQ["frames"] = list(frames)
                _SEQ["completed"] = len(frames)
            if i < cfg["count"] and cfg["interval_seconds"] > 0:
                if _SEQ_CANCEL.wait(cfg["interval_seconds"]):
                    raise RuntimeError("sequence cancelled")
        with _SEQ_LOCK:
            _SEQ["state"] = "complete"
            _SEQ["ended_utc"] = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception as e:
        with _SEQ_LOCK:
            _SEQ["state"] = "cancelled" if "cancel" in str(e) or "stopped" in str(e) else "error"
            _SEQ["error"] = str(e)
            _SEQ["ended_utc"] = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    finally:
        _release_lease()


def start_sequence(args):
    _require_motion(args, "start_sequence")
    exp, gain, binning = _validate_camera_params(args)
    count = int(args.get("count", 1))
    if not (1 <= count <= 1000):
        raise ValueError("count must be in [1, 1000]")
    dither = float(args.get("dither_arcsec", 0))
    if not (0 <= dither <= 120):
        raise ValueError("dither_arcsec must be in [0, 120] (clamped for safety)")
    interval = float(args.get("interval_seconds", 0))
    if not (0 <= interval <= 3600):
        raise ValueError("interval_seconds must be in [0, 3600]")
    session_name = _sanitize_session_name(args.get("session_name"))
    # Preflight reconnect (once): device connections do not auto-restore
    # after reboot. Camera always; mount only when dithering needs it.
    conn = connect_devices({"camera": True, "mount": dither > 0,
                            "focuser": True, "guide_camera": False,
                            "wheel": False})
    if not conn["after"]["camera"]["connected"]:
        raise RuntimeError("camera not connected and reconnect failed: %s"
                           % conn["actions"])
    if dither > 0 and not conn["after"]["mount"]["connected"]:
        raise RuntimeError("mount not connected and reconnect failed: %s"
                           % conn["actions"])
    cfg = {"count": count, "preflight_connections": conn,
           "exposure_seconds": exp if exp is not None else 1.0,
           "gain": gain, "binning": binning,
           "dither_arcsec": dither, "interval_seconds": interval,
           "session_name": session_name}
    # Create output dir + free-space guard before taking the lease, so a
    # refused sequence leaves no state behind.
    out = _prepare_sequence_output(session_name, count, binning)
    cfg.update(out)
    try:
        _acquire_lease("start_sequence")
    except Exception:
        try:
            os.rmdir(out["output_dir"])
        except OSError:
            pass
        raise
    _SEQ_CANCEL.clear()
    with _LEASE_LOCK:
        _LEASE["stop"] = False
    with _SEQ_LOCK:
        _SEQ.clear()
        _SEQ.update({"state": "running", "config": cfg, "frames": [], "completed": 0,
                     "session": out["session"], "output_dir": out["output_dir"],
                     "capture_dir": out["capture_dir"],
                     "capture_smb_path": out["capture_smb_path"],
                     "smb_path": out["smb_path"], "storage": out["storage"],
                     "estimated_bytes": out["estimated_bytes"],
                     "free_bytes_before": out["free_bytes_before"],
                     "started_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "saved_fits_note": "preview frames copied from %s to %s "
                                        "(storage=%s); not Autorun"
                                        % (SOLVETMP_FITS, out["output_dir"], out["storage"])})
    t = threading.Thread(target=_sequence_worker, args=(cfg,), daemon=True)
    t.start()
    return {"started": True, "config": cfg, "output_dir": out["output_dir"],
            "capture_dir": out["capture_dir"],
            "capture_smb_path": out["capture_smb_path"],
            "smb_path": out["smb_path"], "storage": out["storage"],
            "note": "poll get_sequence_status; cancel_sequence or emergency_stop to abort"}


def cancel_sequence(args=None):
    _SEQ_CANCEL.set()
    result = {"cancel_requested": True}
    try:
        r = ImagerClient().rpc("stop_exposure", timeout=5)
        result["stop_exposure_code"] = r.get("code")
    except Exception as e:
        result["stop_exposure_error"] = str(e)
    result["sequence"] = get_sequence_status()
    return result


def get_focuser_position(args=None):
    try:
        return {"available": True, "interface": "imager_4700_localhost",
                "position": ImagerClient().result("get_focuser_position")}
    except Exception:
        pass
    c = INDIClient()
    if not c.is_available():
        return {"available": False}
    vec = c.find("FOCUS_POSITION")
    return {"available": vec is not None, "vector": vec}


def move_focuser(args):
    _require_motion(args, "move_focuser")
    pos = float(args.get("position"))
    c = INDIClient()
    if not c.is_available():
        raise RuntimeError("INDI not available")
    vec = c.find("FOCUS_POSITION")
    if not vec:
        raise RuntimeError("FOCUS_POSITION not found")
    c.send_vector("newNumberVector", vec["device"], vec["name"], {"FOCUS_ABSOLUTE_POSITION": str(pos)})
    return {"requested_position": pos}


def get_filter_wheel_state(args=None):
    try:
        return {"available": True, "interface": "imager_4700_localhost",
                "wheel_state": ImagerClient().result("get_wheel_state")}
    except Exception:
        pass
    c = INDIClient()
    if not c.is_available():
        return {"available": False}
    vec = c.find("FILTER_SLOT")
    return {"available": vec is not None, "vector": vec}


def set_filter(args):
    _require_motion(args, "set_filter")
    slot = int(args.get("slot"))
    if slot < 1:
        raise ValueError("slot must be >= 1")
    c = INDIClient()
    if not c.is_available():
        raise RuntimeError("INDI not available")
    vec = c.find("FILTER_SLOT")
    if not vec:
        raise RuntimeError("FILTER_SLOT not found")
    c.send_vector("newNumberVector", vec["device"], vec["name"], {"FILTER_SLOT_VALUE": str(slot)})
    return {"requested_slot": slot}


# ---------- MCP declarations ----------

def _obj(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or [],
            "additionalProperties": False}


NUM = {"type": "number"}
STR = {"type": "string"}
BOOL = {"type": "boolean"}
INT = {"type": "integer"}

ARC_PROPS = {"ra_hours": NUM, "dec_deg": NUM, "start_utc": STR,
             "duration_hours": NUM, "step_minutes": NUM, "min_altitude_deg": NUM,
             "pre_meridian_hold_minutes": NUM, "post_meridian_flip_minutes": NUM,
             "latitude_deg": NUM, "longitude_deg": NUM}
MOTION_PROPS = {"operator_pin": STR}
PIN_GATE = "Set live_motion_enabled=true and supply operator_pin from controller.json"

TOOLS = [
    {"name": "get_device_info", "description": "Return read-only device facts.", "inputSchema": _obj()},
    {"name": "get_health", "description": "Return device, INDI, lease, and safety status.", "inputSchema": _obj()},
    {"name": "get_site_and_time", "description": "Return site coordinates and device clock.", "inputSchema": _obj()},
    {"name": "get_disk_usage", "description": "Return free disk space.", "inputSchema": _obj()},
    {"name": "get_app_state", "description": "Return guider app state and config files.", "inputSchema": _obj()},
    {"name": "get_plan", "description": "Return the saved imaging plan.", "inputSchema": _obj()},
    {"name": "get_recent_logs", "description": "Return recent lines from a device log.",
     "inputSchema": _obj({"lines": INT, "pattern": STR})},
    {"name": "list_recent_images", "description": "List recent FITS images.",
     "inputSchema": _obj({"limit": INT})},
    {"name": "get_image_metadata", "description": "Read the FITS header of one image.",
     "inputSchema": _obj({"path": STR}, ["path"])},
    {"name": "preview_session_arc", "description": "Compute the hour-angle arc and clearance report. Moves no hardware.",
     "inputSchema": _obj(ARC_PROPS, ["ra_hours", "dec_deg"])},
    {"name": "select_target", "description": "Read a target from the saved ASIAir plan. Optionally preview its arc.",
     "inputSchema": _obj({"target_name": STR, "plan_index": INT, "preview": BOOL,
                          "duration_hours": NUM, "start_utc": STR})},
    {"name": "list_obstacle_zones", "description": "List saved obstacle zones.", "inputSchema": _obj()},
    {"name": "set_obstacle_zone", "description": "Create or replace an obstacle zone.",
     "inputSchema": _obj({"name": STR, "min_alt": NUM, "max_alt": NUM, "min_az": NUM, "max_az": NUM},
                         ["name", "min_alt", "max_alt", "min_az", "max_az"])},
    {"name": "delete_obstacle_zone", "description": "Delete an obstacle zone.",
     "inputSchema": _obj({"name": STR}, ["name"])},
    {"name": "persist_obstacle_zones", "description": "Save obstacle zones to persistent storage.", "inputSchema": _obj()},
    {"name": "list_indi_devices", "description": "List INDI devices and vectors.", "inputSchema": _obj()},
    {"name": "get_mount_state", "description": "Read mount coordinates, pier side, and tracking state.", "inputSchema": _obj()},
    {"name": "run_session_preflight", "description": "Run read-only safety checks.", "inputSchema": _obj()},
    {"name": "get_session_report", "description": "Return sweep status and last report.", "inputSchema": _obj()},
    {"name": "check_far_side", "description": "Guarded relative hour-angle sweep from the current mount position. Checks far-side clearance. " + PIN_GATE,
     "inputSchema": _obj(dict(MOTION_PROPS, duration_hours=NUM, step_minutes=NUM,
                              real_minutes=NUM, min_altitude_deg=NUM, longitude_deg=NUM),
                         ["operator_pin"])},
    {"name": "slew_to_target", "description": "Guarded INDI GoTo. " + PIN_GATE,
     "inputSchema": _obj(dict(ARC_PROPS, **MOTION_PROPS), ["ra_hours", "dec_deg", "operator_pin"])},
    {"name": "set_tracking", "description": "Guarded tracking on or off. " + PIN_GATE,
     "inputSchema": _obj({"track": BOOL, "operator_pin": STR}, ["operator_pin"])},
    {"name": "start_clearance_sweep", "description": "Guarded time-compressed sweep. " + PIN_GATE,
     "inputSchema": _obj(dict(ARC_PROPS, **MOTION_PROPS,
                              real_minutes=NUM, polar_aligned=BOOL,
                              hold_real_s=NUM, flip_real_s=NUM),
                         ["ra_hours", "dec_deg", "operator_pin", "polar_aligned"])},
    {"name": "get_sweep_status", "description": "Return active sweep progress.", "inputSchema": _obj()},
    {"name": "cancel_sweep", "description": "Stop an active sweep and abort INDI motion.", "inputSchema": _obj()},
    {"name": "emergency_stop", "description": "Abort INDI motion without a PIN.", "inputSchema": _obj()},
    {"name": "camera_state", "description": "Native imager state: connected cameras, capture state, controls (gain/exposure/cooler), binning, focal length, focuser, wheel, device connection states, sequence status.", "inputSchema": _obj()},
    {"name": "connect_devices", "description": "Reconnect devices that do not auto-restore after reboot (main camera via open_camera, focuser via open_focuser, mount via guider set_all_connected, guide camera via set_camera_idx + set_connected, wheel via open_wheel). Idempotent, no motion/exposure. Args camera/mount/focuser/guide_camera/wheel default true.", "inputSchema": _obj({"camera": BOOL, "mount": BOOL, "focuser": BOOL, "guide_camera": BOOL, "wheel": BOOL})},
    {"name": "ensure_connected", "description": "Alias for connect_devices: idempotent reconnect of camera/mount/focuser/guide camera/wheel with before/after connection states.", "inputSchema": _obj({"camera": BOOL, "mount": BOOL, "focuser": BOOL, "guide_camera": BOOL, "wheel": BOOL})},
    {"name": "set_camera", "description": "Guarded native camera settings: exposure_seconds, gain (0-450), binning (1-4). " + PIN_GATE,
     "inputSchema": _obj({"exposure_seconds": NUM, "gain": INT, "binning": INT, "operator_pin": STR}, ["operator_pin"])},
    {"name": "start_exposure", "description": "Guarded native imager exposure (preview path, FITS at /tmp/zwo/solvetmp.fit, DATE-OBS = exposure start). Waits for completion unless wait=false. " + PIN_GATE,
     "inputSchema": _obj({"exposure_seconds": NUM, "seconds": NUM, "gain": INT, "binning": INT, "wait": BOOL, "operator_pin": STR}, ["operator_pin"])},
    {"name": "stop_exposure", "description": "Abort active native exposure and cancel any running sequence.", "inputSchema": _obj()},
    {"name": "get_last_frame", "description": "Metadata and FITS header subset of the last preview frame (/tmp/zwo/solvetmp.fit).", "inputSchema": _obj()},
    {"name": "start_sequence", "description": "Guarded background exposure sequence: count x exposure_seconds, optional gain/binning, dither_arcsec (0-120, offset slews between frames), interval_seconds, session_name [A-Za-z0-9_-]. Preview frames copied to <capture_dir>/<utc>[_<session_name>]/ under the EMMC image root (default MCP-Captures; configurable via ASIAIR_MCP_CAPTURE_DIR env or controller.json capture_dir; SMB-visible, not Autorun; /tmp fallback only if EMMC unwritable). Refuses if free space < frames + 200MB margin. " + PIN_GATE,
     "inputSchema": _obj({"count": INT, "exposure_seconds": NUM, "gain": INT, "binning": INT, "dither_arcsec": NUM, "interval_seconds": NUM, "session_name": STR, "operator_pin": STR}, ["count", "exposure_seconds", "operator_pin"])},
    {"name": "get_sequence_status", "description": "Sequence state, config, capture_dir, output_dir, smb_path, storage, per-frame records with saved paths.", "inputSchema": _obj()},
    {"name": "cancel_sequence", "description": "Cancel running sequence and stop current exposure.", "inputSchema": _obj()},
    {"name": "get_focuser_position", "description": "Read native focuser position (INDI fallback).", "inputSchema": _obj()},
    {"name": "move_focuser", "description": "Guarded INDI focuser move. " + PIN_GATE,
     "inputSchema": _obj({"position": NUM, "operator_pin": STR}, ["position", "operator_pin"])},
    {"name": "get_filter_wheel_state", "description": "Read native filter wheel state (INDI fallback).", "inputSchema": _obj()},
    {"name": "set_filter", "description": "Guarded INDI filter change. " + PIN_GATE,
     "inputSchema": _obj({"slot": INT, "operator_pin": STR}, ["slot", "operator_pin"])},
]

TOOL_FUNCS = {
    "get_device_info": get_device_info,
    "get_health": get_health,
    "get_site_and_time": get_site_and_time,
    "get_disk_usage": get_disk_usage,
    "get_app_state": get_app_state,
    "get_plan": get_plan,
    "get_recent_logs": get_recent_logs,
    "list_recent_images": list_recent_images,
    "get_image_metadata": get_image_metadata,
    "preview_session_arc": preview_session_arc,
    "select_target": select_target,
    "list_obstacle_zones": list_obstacle_zones,
    "set_obstacle_zone": set_obstacle_zone,
    "delete_obstacle_zone": delete_obstacle_zone,
    "persist_obstacle_zones": persist_obstacle_zones,
    "list_indi_devices": list_indi_devices,
    "get_mount_state": get_mount_state,
    "run_session_preflight": run_session_preflight,
    "get_session_report": get_session_report,
    "check_far_side": check_far_side,
    "slew_to_target": slew_to_target,
    "set_tracking": set_tracking,
    "start_clearance_sweep": start_clearance_sweep,
    "get_sweep_status": get_sweep_status,
    "cancel_sweep": cancel_sweep,
    "emergency_stop": emergency_stop,
    "camera_state": camera_state,
    "connect_devices": connect_devices,
    "ensure_connected": ensure_connected,
    "set_camera": set_camera,
    "start_exposure": start_exposure,
    "stop_exposure": stop_exposure,
    "get_last_frame": get_last_frame,
    "start_sequence": start_sequence,
    "get_sequence_status": get_sequence_status,
    "cancel_sequence": cancel_sequence,
    "get_focuser_position": get_focuser_position,
    "move_focuser": move_focuser,
    "get_filter_wheel_state": get_filter_wheel_state,
    "set_filter": set_filter,
}

RESOURCES = [
    {"uri": "asiair://status", "name": "Device status", "mimeType": "application/json"},
    {"uri": "asiair://mount", "name": "Mount state", "mimeType": "application/json"},
    {"uri": "asiair://plan", "name": "Imaging plan", "mimeType": "application/json"},
    {"uri": "asiair://obstacles", "name": "Obstacle zones", "mimeType": "application/json"},
    {"uri": "asiair://events", "name": "Sweep status", "mimeType": "application/json"},
    {"uri": "asiair://logs", "name": "Recent logs", "mimeType": "application/json"},
]

RESOURCE_FUNCS = {
    "asiair://status": lambda: get_health(),
    "asiair://mount": lambda: get_mount_state(),
    "asiair://plan": lambda: get_plan(),
    "asiair://obstacles": lambda: list_obstacle_zones(),
    "asiair://events": lambda: get_sweep_status(),
    "asiair://logs": lambda: get_recent_logs({"lines": 30}),
}

PROMPTS = [
    {"name": "pre_session_preflight", "description": "Run safety checks before an imaging session.",
     "arguments": []},
    {"name": "plan_clearance_sweep", "description": "Plan a time-compressed arc test for a target.",
     "arguments": [{"name": "ra_hours", "required": True}, {"name": "dec_deg", "required": True},
                   {"name": "duration_hours", "required": False}]},
    {"name": "explain_mount_state", "description": "Explain the current mount state.", "arguments": []},
    {"name": "troubleshoot_connection", "description": "Diagnose INDI and device connectivity.", "arguments": []},
]


# ---------- MCP HTTP handler ----------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[mcp] " + (fmt % args) + "\n")
        sys.stderr.flush()

    def _send(self, code, payload, raw=False):
        body = payload if raw else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("MCP-Protocol-Version", PROTOCOL)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _err(self, rid, code, msg):
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n else b""
        except Exception as e:
            self._send(400, {"error": "bad request: " + str(e)})
            return
        if _load_ctrl().get("require_token", False):
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth, "Bearer " + TOKEN):
                self._send(401, {"error": "unauthorized"})
                return
        if self.path.split("?")[0] != "/mcp":
            self._send(404, {"error": "not found"})
            return
        try:
            req = json.loads(raw.decode("utf-8"))
        except Exception as e:
            self._send(400, {"error": "bad json: " + str(e)})
            return

        rid = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if method == "initialize":
            result = {"protocolVersion": PROTOCOL,
                      "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                      "serverInfo": {"name": "asiair-mcp", "version": "1.0.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = params.get("name")
            if name not in TOOL_FUNCS:
                self._send(200, self._err(rid, -32602, "unknown tool: " + str(name)))
                return
            try:
                data = TOOL_FUNCS[name](params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                          "isError": False}
            except Exception as e:
                result = {"content": [{"type": "text",
                                       "text": json.dumps({"error": str(e), "tool": name})}],
                          "isError": True}
        elif method == "resources/list":
            result = {"resources": RESOURCES}
        elif method == "resources/read":
            uri = params.get("uri")
            if uri not in RESOURCE_FUNCS:
                self._send(200, self._err(rid, -32602, "unknown resource: " + str(uri)))
                return
            try:
                data = json.dumps(RESOURCE_FUNCS[uri](), indent=2)
                result = {"contents": [{"uri": uri, "mimeType": "application/json", "text": data}]}
            except Exception as e:
                self._send(200, self._err(rid, -32603, "resource error: " + str(e)))
                return
        elif method == "prompts/list":
            result = {"prompts": PROMPTS}
        elif method == "prompts/get":
            name = params.get("name")
            msgs = {
                "pre_session_preflight": "Call run_session_preflight and preview_session_arc, then report all failed checks.",
                "plan_clearance_sweep": "Call preview_session_arc with RA, Dec, and duration, then explain altitude, meridian crossing, pier side, and obstacle hits.",
                "explain_mount_state": "Call get_mount_state and explain coordinates, pier side, and tracking state.",
                "troubleshoot_connection": "Call get_health and list_indi_devices, then report missing services or stale clock.",
            }
            if name not in msgs:
                self._send(200, self._err(rid, -32602, "unknown prompt: " + str(name)))
                return
            result = {"description": PROMPTS[[p["name"] for p in PROMPTS].index(name)]["description"],
                      "messages": [{"role": "user", "content": {"type": "text", "text": msgs[name]}}]}
        else:
            self._send(200, self._err(rid, -32601, "method not found: " + str(method)))
            return
        self._send(200, {"jsonrpc": "2.0", "id": rid, "result": result})

    def do_GET(self):
        self._send(405, {"error": "POST required"})


if __name__ == "__main__":
    server = ThreadingHTTPServer((DEVICE_IP, PORT), Handler)
    sys.stderr.write("[mcp] listening on %s:%d with %d tools\n" % (DEVICE_IP, PORT, len(TOOLS)))
    sys.stderr.flush()
    server.serve_forever()
