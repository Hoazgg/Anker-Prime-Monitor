#!/usr/bin/env python3
"""
Anker Prime Monitor — Standalone Web + Cloud MQTT Backend Server (Zero pip dependencies)
- Serves web-app/index.html at "/" so users can open a single HTTPS URL without downloading HTML.
- Bridges browser HTTP/JSON <-> Anker Cloud REST (ECDH P-256) <-> AWS IoT MQTT mTLS (port 8883).
- Enables full 1Hz Live Dashboard + Remote Control for A2345 / A91B2 / A1903 / A25X7 on Web!
Made by Hoazg · © 2026
"""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

WEB_HTML_CANDIDATES = [
    os.path.join(BASE_DIR, "index.html"),
    os.path.join(PROJECT_ROOT, "web-app", "AnkerPrimeMonitor-Web.html"),
    os.path.join(PROJECT_ROOT, "web-app", "index.html"),
]
BRIDGE_CANDIDATES = [
    os.path.join(BASE_DIR, "anker_mqtt_bridge.py"),
    os.path.join(PROJECT_ROOT, "macos-app", "Resources", "anker_mqtt_bridge.py"),
]

REGIONS = {
    "us": ("https://ankerpower-api.anker.com", "US"),
    "eu": ("https://ankerpower-api-eu.anker.com", "DE"),
    "cn": ("https://aiot-api-cn.anker.com.cn", "CN"),
}

SERVER_PUB_KEY_HEX = (
    "04c5c00c4f8d1197cc7c3167c52bf7acb054d722f0ef08dcd7e0883236e0d72a"
    "3868d9750cb47fa4619248f3d83f0f662671dadc6e2d31c2f41db0161651c7c076"
)


def find_first(paths):
    for p in paths:
        if os.path.isfile(p):
            return p
    return None


def encrypt_password_ecdh_openssl(password: str):
    """ECDH P-256 + AES-256-CBC password encryption using system OpenSSL (zero pip deps)."""
    # SubjectPublicKeyInfo DER header for uncompressed 65-byte P-256 public key
    spki_prefix = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
    srv_der = spki_prefix + bytes.fromhex(SERVER_PUB_KEY_HEX)

    with tempfile.TemporaryDirectory(prefix="anker_ecdh_") as td:
        priv_pem = os.path.join(td, "priv.pem")
        pub_der = os.path.join(td, "pub.der")
        srv_pub_der = os.path.join(td, "srv.der")
        secret_bin = os.path.join(td, "secret.bin")

        with open(srv_pub_der, "wb") as f:
            f.write(srv_der)

        subprocess.run(
            ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", priv_pem],
            check=True, capture_output=True
        )
        subprocess.run(
            ["openssl", "pkey", "-in", priv_pem, "-pubout", "-outform", "DER", "-out", pub_der],
            check=True, capture_output=True
        )
        subprocess.run(
            ["openssl", "pkeyutl", "-derive", "-inkey", priv_pem, "-peerkey", srv_pub_der, "-peerform", "DER", "-out", secret_bin],
            check=True, capture_output=True
        )

        pub_bytes = open(pub_der, "rb").read()
        raw_pub = pub_bytes[-65:]
        assert len(raw_pub) == 65 and raw_pub[0] == 0x04, "Invalid P-256 public key"
        pub_hex = raw_pub.hex()

        secret = open(secret_bin, "rb").read()
        assert len(secret) == 32, f"Expected 32B ECDH secret, got {len(secret)}B"

        enc = subprocess.run(
            ["openssl", "enc", "-aes-256-cbc", "-K", secret.hex(), "-iv", secret[:16].hex()],
            input=password.encode("utf-8"),
            check=True,
            capture_output=True,
        )
        return pub_hex, base64.b64encode(enc.stdout).decode("ascii")


class CloudSessionState:
    def __init__(self, sid: str):
        self.sid = sid
        self.last_seen = time.time()
        self.lock = threading.Lock()
        self.logged_in = False
        self.region = "us"
        self.email = ""
        self.user_id = ""
        self.auth_token = ""
        self.gtoken = ""
        self.mqtt_connected = False
        self.mqtt_state = "Chưa kết nối Cloud"
        self.packet_count = 0
        self.devices = {}  # sn -> dict
        self.logs = []
        self.bridge_proc = None

    def log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        with self.lock:
            self.logs.append(f"[{ts}] {msg}")
            if len(self.logs) > 200:
                self.logs = self.logs[-200:]

    def _api_post(self, region_key: str, path: str, body: dict, authed: bool = False):
        base_url, country = REGIONS.get(region_key, REGIONS["us"])
        headers = {
            "Content-Type": "application/json",
            "App-Name": "anker_power",
            "Model-Type": "DESKTOP",
            "Os-Type": "android",
            "Country": country,
            "Timezone": "GMT+07:00",
        }
        if authed:
            headers["X-Auth-Token"] = self.auth_token
            headers["Gtoken"] = self.gtoken
        req = urllib.request.Request(
            base_url + path,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=18) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def login(self, region_key: str, email: str, password: str):
        self.logout()
        region_key = region_key if region_key in REGIONS else "us"
        _, country = REGIONS[region_key]
        self.log(f"Logging in to Anker Cloud ({region_key.upper()}) as {email}...")
        pub_hex, enc_pwd = encrypt_password_ecdh_openssl(password)
        res = self._api_post(region_key, "/passport/login", {
            "ab": country,
            "client_secret_info": {"public_key": pub_hex},
            "enc": 0,
            "email": email,
            "password": enc_pwd,
            "time_zone": 25200000,
            "transaction": str(int(time.time() * 1000)),
        }, authed=False)
        if res.get("code") != 0 or not isinstance(res.get("data"), dict):
            msg = res.get("msg") or f"Login failed (code={res.get('code')})"
            self.log(f"ERROR: {msg}")
            raise RuntimeError(msg)

        d = res["data"]
        self.region = region_key
        self.email = email
        self.auth_token = d["auth_token"]
        self.user_id = d["user_id"]
        self.gtoken = hashlib.md5(self.user_id.encode("utf-8")).hexdigest()
        self.logged_in = True
        self.log(f"Login OK! user_id={self.user_id[:8]}...")

        self._fetch_devices()
        self._start_mqtt_bridge()
        return self.snapshot()

    def _infer_pn(self, raw_pn: str, name: str, sn: str):
        if raw_pn:
            return raw_pn
        nl = (name or "").lower()
        if "250w" in nl or sn.upper().startswith("ASH"):
            return "A2345"
        if "240w" in nl or "8-in-1" in nl:
            return "A91B2"
        if "150w" in nl or "base" in nl:
            return "A1903"
        if "wireless" in nl or "qi2" in nl or "maggo" in nl:
            return "A25X7"
        return "A2345"

    def _fetch_devices(self):
        res = self._api_post(self.region, "/power_service/v1/app/get_relate_and_bind_devices", {}, authed=True)
        items = (res.get("data") or {}).get("data") or []
        devs = {}
        for it in items:
            sn = it.get("device_sn") or ""
            if not sn:
                continue
            raw_pn = it.get("device_pn") or it.get("product_code") or it.get("device_model") or ""
            name = it.get("device_name") or raw_pn or sn
            pn = self._infer_pn(raw_pn, name, sn)
            online = str(it.get("wifi_online", "")).lower() in ("1", "true") or str(it.get("status", "")) == "1"
            devs[sn] = {
                "sn": sn,
                "pn": pn,
                "name": name,
                "wifiOnline": online,
                "bleMac": it.get("bt_ble_mac") or "",
                "ownerUserId": it.get("owner_user_id") or it.get("user_id") or self.user_id,
                "totalWatts": 0.0,
                "tempC": None,
                "batteryPercent": None,
                "ports": [],
                "lastUpdate": None,
            }
        with self.lock:
            self.devices = devs
        self.log(f"Found {len(devs)} Cloud device(s): " + ", ".join(f"{v['pn']}({k})" for k, v in devs.items()))

    def _start_mqtt_bridge(self):
        bridge_path = find_first(BRIDGE_CANDIDATES)
        if not bridge_path:
            self.mqtt_state = "Thiếu anker_mqtt_bridge.py"
            self.log("ERROR: anker_mqtt_bridge.py not found!")
            return

        mqtt_info = None
        for p in ("/app/devicemanage/get_user_mqtt_info", "/power_service/v1/app/get_user_mqtt_info"):
            try:
                res = self._api_post(self.region, p, {}, authed=True)
                if res.get("code") == 0 and isinstance(res.get("data"), dict) and res["data"].get("endpoint_addr"):
                    mqtt_info = res["data"]
                    break
            except Exception:
                pass
        if not mqtt_info:
            self.mqtt_state = "Không lấy được chứng chỉ AWS IoT MQTT"
            self.log("Warning: get_user_mqtt_info returned no cert")
            return

        thing = mqtt_info.get("thing_name") or ""
        cert_id = mqtt_info.get("certificate_id") or thing
        cfg = {
            "endpoint_addr": mqtt_info["endpoint_addr"],
            "port": 8883,
            "client_id": thing or f"anker_web_{int(time.time())}",
            "thing_name": thing,
            "certificate_id": cert_id,
            "app_name": mqtt_info.get("app_name") or "anker_power",
            "user_id": self.user_id,
            "certificate_pem": mqtt_info.get("certificate_pem") or mqtt_info.get("aws_cert"),
            "private_key": mqtt_info.get("private_key"),
            "devices": [
                {"pn": d["pn"], "sn": d["sn"], "owner_user_id": d["ownerUserId"]}
                for d in self.devices.values()
            ],
        }
        proc = subprocess.Popen(
            [sys.executable, bridge_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.bridge_proc = proc
        proc.stdin.write(json.dumps(cfg) + "\n")
        proc.stdin.flush()
        self.log(f"Started AWS IoT MQTT bridge -> {cfg['endpoint_addr']}:8883")
        threading.Thread(target=self._read_bridge_stdout, args=(proc,), daemon=True).start()

    def _read_bridge_stdout(self, proc):
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                self.log(f"MQTT: {line}")
                continue
            t = obj.get("type")
            if t == "status":
                with self.lock:
                    self.mqtt_connected = (obj.get("state") == "connected")
                    self.mqtt_state = obj.get("msg", "")
                self.log(obj.get("msg", ""))
            elif t == "log":
                self.log(obj.get("msg", ""))
            elif t == "error":
                self.log("ERR: " + obj.get("msg", ""))
            elif t == "cmd_ack":
                self.log(f"Cloud Remote ACK [{obj.get('sn')}] cmd=0x{int(obj.get('cmd',0)):04X} status=0x{int(obj.get('status',0)):02X}")
            elif t == "telemetry":
                d = obj.get("data") or {}
                sn = d.get("sn")
                with self.lock:
                    self.packet_count += 1
                    if sn in self.devices:
                        dev = self.devices[sn]
                        dev["wifiOnline"] = True
                        dev["lastUpdate"] = int(time.time() * 1000)
                        if d.get("totalW") is not None:
                            dev["totalWatts"] = float(d["totalW"])
                        if d.get("tempC") is not None:
                            dev["tempC"] = float(d["tempC"])
                        if d.get("batPct") is not None:
                            dev["batteryPercent"] = float(d["batPct"])
                        if d.get("ports"):
                            dev["ports"] = d["ports"]
                        if isinstance(d.get("a2345State"), dict) and d["a2345State"]:
                            cur = dev.get("a2345State") or {}
                            inc = d["a2345State"]
                            cur.update({k: v for k, v in inc.items() if k not in ("portSwitchEvent", "portTimerEvent")})
                            if isinstance(inc.get("portSwitchEvent"), dict):
                                ev = inc["portSwitchEvent"]
                                p = ev.get("port")
                                if isinstance(p, int) and 0 <= p < 5:
                                    sw = cur.get("portSwitches") or [True] * 5
                                    sw[p] = bool(ev.get("on"))
                                    cur["portSwitches"] = sw
                                    pcs = cur.get("portControls") or [{"isOn": True} for _ in range(5)]
                                    pcs[p]["isOn"] = bool(ev.get("on"))
                                    cur["portControls"] = pcs
                            if isinstance(inc.get("portTimerEvent"), dict):
                                ev = inc["portTimerEvent"]
                                p = ev.get("port")
                                if isinstance(p, int) and 0 <= p < 5:
                                    pcs = cur.get("portControls") or [{"isOn": True} for _ in range(5)]
                                    pcs[p]["timerEnabled"] = bool(ev.get("enabled"))
                                    pcs[p]["timerSeconds"] = int(ev.get("seconds") or 0)
                                    pcs[p]["timerRemainingSeconds"] = int(ev.get("remaining") or 0)
                                    cur["portControls"] = pcs
                            dev["a2345State"] = cur

    def trigger_realtime(self, pn: str, sn: str):
        if self.bridge_proc and self.bridge_proc.stdin:
            self.bridge_proc.stdin.write(json.dumps({"action": "trigger_realtime", "pn": pn, "sn": sn}) + "\n")
            self.bridge_proc.stdin.flush()

    def send_cmd(self, pn: str, sn: str, cmd: int, tlv_hex: str, group: int = 0x0F):
        if not (self.bridge_proc and self.bridge_proc.stdin):
            raise RuntimeError("MQTT chưa kết nối")
        payload = {"action": "send_cmd", "pn": pn, "sn": sn, "cmd": int(cmd), "group": int(group), "tlv_hex": tlv_hex}
        self.bridge_proc.stdin.write(json.dumps(payload) + "\n")
        self.bridge_proc.stdin.flush()

    def logout(self):
        if self.bridge_proc:
            try:
                self.bridge_proc.terminate()
            except Exception:
                pass
            self.bridge_proc = None
        with self.lock:
            self.logged_in = False
            self.mqtt_connected = False
            self.mqtt_state = "Chưa kết nối Cloud"
            self.auth_token = ""
            self.user_id = ""
            self.gtoken = ""
            self.devices = {}

    def snapshot(self):
        with self.lock:
            return {
                "loggedIn": self.logged_in,
                "region": self.region,
                "email": self.email,
                "mqttConnected": self.mqtt_connected,
                "mqttState": self.mqtt_state,
                "packetCount": self.packet_count,
                "devices": list(self.devices.values()),
                "logs": self.logs[-60:],
            }


SESSIONS = {}  # sid -> CloudSessionState
SESSIONS_LOCK = threading.Lock()
MAX_SESSIONS = 25
SESSION_IDLE_TTL_SEC = 900  # Auto-close idle MQTT bridge after 15 minutes to keep Render Free tier fast


def get_or_create_session(sid: str, create: bool = True):
    sid = (sid or "").strip()
    if len(sid) < 12 or len(sid) > 64:
        sid = secrets.token_hex(16)
    with SESSIONS_LOCK:
        st = SESSIONS.get(sid)
        if st is None:
            if not create:
                return sid, None
            # Evict oldest idle session if at capacity
            if len(SESSIONS) >= MAX_SESSIONS:
                oldest_sid = min(SESSIONS, key=lambda k: SESSIONS[k].last_seen)
                SESSIONS[oldest_sid].logout()
                del SESSIONS[oldest_sid]
            st = CloudSessionState(sid)
            SESSIONS[sid] = st
        st.last_seen = time.time()
        return sid, st


def remove_session(sid: str):
    with SESSIONS_LOCK:
        st = SESSIONS.pop(sid, None)
    if st:
        st.logout()


def _session_reaper_loop():
    while True:
        time.sleep(60)
        now = time.time()
        expired = []
        with SESSIONS_LOCK:
            for sid, st in list(SESSIONS.items()):
                if now - st.last_seen > SESSION_IDLE_TTL_SEC:
                    expired.append(SESSIONS.pop(sid))
        for st in expired:
            try:
                st.logout()
            except Exception:
                pass


threading.Thread(target=_session_reaper_loop, daemon=True).start()


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


DEBUG_LOGS = []
DEBUG_LOGS_LOCK = threading.Lock()
DEBUG_LOG_SEQ = 0
DEBUG_LOG_KEY = os.environ.get("DEBUG_LOG_KEY", "").strip()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Session-ID, X-Debug-Key")

    def _check_debug_key(self):
        if not DEBUG_LOG_KEY:
            return True
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        provided = (self.headers.get("X-Debug-Key", "").strip() or (qs.get("key", [""])[0] or "").strip())
        return provided == DEBUG_LOG_KEY

    def _get_sid(self, body=None):
        hdr = self.headers.get("X-Session-ID", "").strip()
        if hdr:
            return hdr
        if isinstance(body, dict) and body.get("sid"):
            return str(body["sid"]).strip()
        return ""

    def _json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            html_path = find_first(WEB_HTML_CANDIDATES)
            if not html_path:
                self._json(404, {"ok": False, "error": "index.html not found"})
                return
            data = open(html_path, "rb").read()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/health":
            with SESSIONS_LOCK:
                active_cnt = len(SESSIONS)
            with DEBUG_LOGS_LOCK:
                dbg_cnt = len(DEBUG_LOGS)
            self._json(200, {"ok": True, "service": "AnkerPrimeMonitor-CloudBackend", "version": "2.4.0-multiuser", "activeSessions": active_cnt, "debugLogs": dbg_cnt})
        elif path == "/api/debug-log/latest":
            if not self._check_debug_key():
                self._json(403, {"ok": False, "error": "Invalid debug key"})
                return
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            with DEBUG_LOGS_LOCK:
                item = DEBUG_LOGS[-1] if DEBUG_LOGS else None
            if not item:
                self._json(404, {"ok": False, "error": "Chưa có log nào được gửi lên server."})
                return
            if qs.get("raw", [""])[0] == "1":
                data = item["content"].encode("utf-8")
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self._json(200, {"ok": True, "log": item})
        elif path == "/api/debug-log/list":
            if not self._check_debug_key():
                self._json(403, {"ok": False, "error": "Invalid debug key"})
                return
            with DEBUG_LOGS_LOCK:
                items = [{k: v for k, v in x.items() if k != "content"} for x in reversed(DEBUG_LOGS)]
            self._json(200, {"ok": True, "logs": items})
        elif path == "/api/cloud/state":
            sid, st = get_or_create_session(self._get_sid(), create=False)
            if st is None:
                self._json(200, {
                    "ok": True, "sid": sid, "loggedIn": False, "region": "us", "email": "",
                    "mqttConnected": False, "mqttState": "Chưa kết nối Cloud",
                    "packetCount": 0, "devices": [], "logs": []
                })
            else:
                self._json(200, {"ok": True, "sid": sid, **st.snapshot()})
        else:
            self._json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            body = {}

        try:
            if path == "/api/cloud/login":
                sid, st = get_or_create_session(self._get_sid(body), create=True)
                snap = st.login(body.get("region", "us"), body.get("email", "").strip(), body.get("password", ""))
                self._json(200, {"ok": True, "sid": sid, **snap})
            elif path == "/api/cloud/refresh":
                sid, st = get_or_create_session(self._get_sid(body), create=False)
                if st is None:
                    self._json(401, {"ok": False, "error": "Phiên Cloud đã hết hạn, vui lòng đăng nhập lại."})
                    return
                if body.get("pn") and body.get("sn"):
                    st.trigger_realtime(body["pn"], body["sn"])
                else:
                    for d in st.snapshot()["devices"]:
                        st.trigger_realtime(d["pn"], d["sn"])
                self._json(200, {"ok": True, "sid": sid, **st.snapshot()})
            elif path == "/api/cloud/cmd":
                sid, st = get_or_create_session(self._get_sid(body), create=False)
                if st is None:
                    self._json(401, {"ok": False, "error": "Phiên Cloud đã hết hạn, vui lòng đăng nhập lại."})
                    return
                st.send_cmd(
                    body["pn"],
                    body["sn"],
                    int(body["cmd"]),
                    body.get("tlv_hex", ""),
                    int(body.get("group", 0x0F)),
                )
                self._json(200, {"ok": True, "sid": sid})
            elif path == "/api/cloud/a2345/port_remarks":
                sid, st = get_or_create_session(self._get_sid(body), create=False)
                if st is None or not st.logged_in:
                    self._json(401, {"ok": False, "error": "Phiên Cloud đã hết hạn."})
                    return
                sn = str(body.get("sn", "")).strip()
                res = st._api_post(st.region, "/mini_power/v1/app/setting/get_port_remarks", {"device_sn": sn}, authed=True)
                remarks = {}
                for it in ((res.get("data") or {}).get("port_remarks") or []):
                    if isinstance(it, dict) and it.get("port_name"):
                        remarks[str(it["port_name"]).upper()] = str(it.get("remark") or "")
                self._json(200, {"ok": True, "sid": sid, "remarks": remarks})
            elif path == "/api/cloud/a2345/set_port_remark":
                sid, st = get_or_create_session(self._get_sid(body), create=False)
                if st is None or not st.logged_in:
                    self._json(401, {"ok": False, "error": "Phiên Cloud đã hết hạn."})
                    return
                sn = str(body.get("sn", "")).strip()
                port_name = str(body.get("port_name", "")).strip().upper()
                remark = str(body.get("remark", "")).strip()[:40]
                if port_name not in ("C1", "C2", "C3", "C4", "A1", "A2"):
                    self._json(400, {"ok": False, "error": "port_name must be C1..C4, A1, or A2"})
                    return
                res = st._api_post(st.region, "/mini_power/v1/app/setting/set_port_remark", {"device_sn": sn, "port_name": port_name, "remark": remark}, authed=True)
                if res.get("code") != 0:
                    self._json(400, {"ok": False, "error": res.get("msg") or f"code={res.get('code')}"})
                    return
                self._json(200, {"ok": True, "sid": sid, "port_name": port_name, "remark": remark})
            elif path == "/api/cloud/a2345/manual_screensavers":
                sid, st = get_or_create_session(self._get_sid(body), create=False)
                if st is None or not st.logged_in:
                    self._json(401, {"ok": False, "error": "Phiên Cloud đã hết hạn."})
                    return
                sn = str(body.get("sn", "")).strip()
                res = st._api_post(st.region, "/mini_power/v1/app/style/get_manual_clock_screensavers", {"sn": sn}, authed=True)
                items = (res.get("data") or {}).get("list") or []
                self._json(200, {"ok": True, "sid": sid, "list": items})
            elif path == "/api/debug-log":
                global DEBUG_LOG_SEQ
                content = str(body.get("content", ""))[:262144]
                if not content.strip():
                    self._json(400, {"ok": False, "error": "Empty log content"})
                    return
                filename = str(body.get("filename", f"AnkerLog_{int(time.time())}.txt"))[:160]
                caption = str(body.get("caption", ""))[:500]
                with DEBUG_LOGS_LOCK:
                    DEBUG_LOG_SEQ += 1
                    entry = {
                        "id": DEBUG_LOG_SEQ,
                        "ts": int(time.time()),
                        "filename": filename,
                        "caption": caption,
                        "size": len(content.encode("utf-8")),
                        "content": content,
                    }
                    DEBUG_LOGS.append(entry)
                    if len(DEBUG_LOGS) > 20:
                        del DEBUG_LOGS[:-20]
                self._json(200, {"ok": True, "id": entry["id"], "filename": filename, "size": entry["size"]})
            elif path == "/api/cloud/logout":
                sid = self._get_sid(body)
                remove_session(sid)
                self._json(200, {
                    "ok": True, "loggedIn": False, "mqttConnected": False,
                    "mqttState": "Đã đăng xuất Cloud", "devices": [], "logs": []
                })
            else:
                self._json(404, {"ok": False, "error": "Unknown endpoint"})
        except Exception as e:
            self._json(400, {"ok": False, "error": str(e)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8787"))
    srv = ThreadedHTTPServer(("0.0.0.0", port), Handler)
    print(f"Anker Prime Monitor Multi-User Web + Cloud MQTT Server running at http://localhost:{port}")
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        with SESSIONS_LOCK:
            for st in list(SESSIONS.values()):
                st.logout()
