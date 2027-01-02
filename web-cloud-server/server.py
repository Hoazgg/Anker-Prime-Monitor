#!/usr/bin/env python3
"""
Anker Prime Monitor — Standalone Web + Cloud MQTT Backend Server
- Serves github-deploy/index.html at "/" so users can open a single HTTPS URL without downloading HTML.
- Bridges browser HTTP/JSON <-> Anker Cloud REST (ECDH P-256) <-> AWS IoT MQTT mTLS (port 8883).
- Enables full 1Hz Live Dashboard + Remote Control for A2345 / A91B2 / A1903 / A25X7 on Web!
Made by Hoazg · © 2026
"""
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import os
import secrets
import select
import subprocess
import sys
import math
import re
import urllib.parse
import threading
import time
import urllib.request
import urllib.error
from http.server import HTTPServer, BaseHTTPRequestHandler
from cryptography.hazmat.primitives import padding, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

WEB_HTML_CANDIDATES = [
    os.path.join(PROJECT_ROOT, "github-deploy", "index.html"),
    os.path.join(BASE_DIR, "index.html"),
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


HTML_PATH = find_first(WEB_HTML_CANDIDATES)
HTML_BYTES = None
if HTML_PATH:
    with open(HTML_PATH, "rb") as html:
        HTML_BYTES = html.read()


def encrypt_password_ecdh(password: str):
    private_key = ec.generate_private_key(ec.SECP256R1())
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(SERVER_PUB_KEY_HEX))
    secret = private_key.exchange(ec.ECDH(), peer)
    public = private_key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    padder = padding.PKCS7(128).padder()
    padded = padder.update(password.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(secret), modes.CBC(secret[:16])).encryptor()
    encrypted = encryptor.update(padded) + encryptor.finalize()
    return public.hex(), base64.b64encode(encrypted).decode("ascii")


class CloudSessionState:
    def __init__(self, sid: str):
        self.sid = sid
        self.last_seen = time.time()
        self.lock = threading.RLock()
        self.generation = 0
        self.retired = False
        self.acks = deque(maxlen=32)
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
            return json.loads(resp.read(2_000_000).decode("utf-8"))

    def login(self, region_key: str, email: str, password: str):
        region_key = region_key if region_key in REGIONS else "us"
        _, country = REGIONS[region_key]
        self.log(f"Logging in to Anker Cloud ({region_key.upper()})...")
        pub_hex, enc_pwd = encrypt_password_ecdh(password)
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
            raise ApiError(401, str(msg))

        d = res["data"]
        self.region = region_key
        self.email = email
        self.auth_token = d["auth_token"]
        self.user_id = d["user_id"]
        self.gtoken = hashlib.md5(self.user_id.encode("utf-8")).hexdigest()
        self.logged_in = True
        self.log("Login OK")

        self._fetch_devices()

    def login_with_token(self, region_key: str, auth_token: str, user_id: str, email: str = ''):
        if (not isinstance(region_key, str) or region_key not in REGIONS or
                not isinstance(auth_token, str) or not auth_token.strip() or len(auth_token) > 4096 or
                not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 128 or
                not isinstance(email, str) or len(email) > 320):
            raise ApiError(400, "Thông tin Token Auth không hợp lệ")

        self.region = region_key
        self.email = email.strip()
        self.auth_token = auth_token
        self.user_id = user_id
        self.gtoken = hashlib.md5(user_id.encode("utf-8")).hexdigest()
        try:
            self._fetch_devices()
        except (ApiError, urllib.error.URLError) as e:
            if isinstance(e, ApiError) and e.status not in (401, 403, 502):
                raise
            raise ApiError(401, "Không xác thực được token Anker Cloud") from e
        self.logged_in = True


    def _infer_pn(self, raw_pn: str, name: str, sn: str):
        raw_pn = (raw_pn or "").strip()
        known = r"A110[ABGWY]|A13(?:36|40|41)|A19(?:02|03)|A2345|A25X7|A26(?:87|93|97)|A91B2"
        pattern = rf"(?<![A-Z0-9])(?:{known})(?![A-Z0-9])"
        if raw_pn:
            match = re.search(pattern, raw_pn.upper())
            return match.group() if match else raw_pn
        match = re.search(pattern, f"{name or ''} {sn or ''}".upper())
        if match:
            return "A1903" if match.group() == "A1902" else match.group()
        nl = (name or "").lower()
        serial = (sn or "").upper()
        if serial.startswith("AFY"):
            return "A110A"
        if serial.startswith("AJ7"):
            return "A110B"
        if "160w" in nl:
            return "A2687"
        if "250w" in nl or serial.startswith("ASH"):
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
        require_upstream_success(res)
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
                "onlineSince": int(time.time() * 1000),
            }
        with self.lock:
            self.devices = devs
        self.log(f"Found {len(devs)} Cloud device(s)")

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

        with self.lock:
            if self.retired:
                return
        thing = mqtt_info.get("thing_name") or ""
        cert_id = mqtt_info.get("certificate_id") or thing
        with self.lock:
            devices = list(self.devices.values())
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
                for d in devices
            ],
        }
        with self.lock:
            if self.retired:
                return
            proc = subprocess.Popen(
                [sys.executable, bridge_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
            )
            self.bridge_proc = proc
            generation = self.generation
        try:
            fd = proc.stdin.fileno()
            os.set_blocking(fd, False)
            remaining = memoryview((json.dumps(cfg, separators=(",", ":")) + "\n").encode())
            deadline = time.monotonic() + 5
            while remaining:
                try:
                    with self.lock:
                        if proc is not self.bridge_proc or generation != self.generation:
                            raise OSError("MQTT session closed")
                        written = os.write(fd, remaining)
                    remaining = remaining[written:]
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("MQTT bridge configuration timed out")
                    select.select([], [fd], [], 0.1)
            threading.Thread(target=self._read_bridge_stdout, args=(proc, generation), daemon=True).start()
        except (OSError, ValueError):
            self._bridge_ended(proc, generation)
            if proc.stdout:
                proc.stdout.close()

    def _read_bridge_stdout(self, proc, generation):
        try:
            for line in proc.stdout:
                with self.lock:
                    if proc is not self.bridge_proc or generation != self.generation:
                        break
                    try:
                        self._handle_bridge_packet(json.loads(line))
                    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
                        self.log("Ignored malformed MQTT bridge packet")
        finally:
            proc.stdout.close()
            self._bridge_ended(proc, generation)

    def _handle_bridge_packet(self, obj):
        kind = obj.get("type")
        if kind == "status":
            self.mqtt_connected = obj.get("state") == "connected"
            self.mqtt_state = str(obj.get("msg", ""))
            self.log(self.mqtt_state)
        elif kind in ("log", "error"):
            self.log(str(obj.get("msg", "")))
        elif kind == "cmd_ack":
            sn, cmd, status = obj["sn"], int(obj["cmd"]), int(obj["status"])
            if sn in self.devices and 0 <= cmd <= 0xFFFF and 0 <= status <= 0xFF:
                self.acks.append({"sn": sn, "cmd": cmd, "status": status, "receivedAt": int(time.time() * 1000)})
                self.log(f"Cloud Remote ACK cmd=0x{cmd:04X} status=0x{status:02X}")
        elif kind == "telemetry":
            data = obj.get("data") or {}
            dev = self.devices.get(data.get("sn"))
            if dev is None or not any(data.get(key) is not None for key in
                                      ("totalW", "tempC", "batPct", "ports", "a2345State")):
                return
            values = {}
            for source, dest in (("totalW", "totalWatts"), ("tempC", "tempC"), ("batPct", "batteryPercent")):
                if data.get(source) is not None:
                    value = float(data[source])
                    if math.isfinite(value):
                        values[dest] = value
            if isinstance(data.get("ports"), list) and data["ports"]:
                values["ports"] = data["ports"]
            settings = data.get("a2345State")
            if isinstance(settings, dict) and settings:
                current = deepcopy(dev.get("a2345State") or {})
                current.update({k: v for k, v in settings.items() if k not in ("portSwitchEvent", "portTimerEvent")})
                switches = current.get("portSwitches")
                controls = current.get("portControls")
                switches = [bool(switches[i]) if isinstance(switches, list) and i < len(switches) else True for i in range(5)]
                controls = [controls[i] if isinstance(controls, list) and i < len(controls) and isinstance(controls[i], dict)
                            else {"isOn": switches[i]} for i in range(5)]
                for key in ("portSwitchEvent", "portTimerEvent"):
                    event = settings.get(key)
                    if not isinstance(event, dict):
                        continue
                    port = event.get("port")
                    if type(port) is not int or not 0 <= port < len(controls):
                        continue
                    if key == "portSwitchEvent":
                        switches[port] = controls[port]["isOn"] = bool(event.get("on"))
                    else:
                        controls[port].update(timerEnabled=bool(event.get("enabled")),
                                              timerSeconds=int(event.get("seconds") or 0),
                                              timerRemainingSeconds=int(event.get("remaining") or 0))
                current.update(portControls=controls, portSwitches=switches)
                values["a2345State"] = current
            dev.update(values, wifiOnline=True, lastUpdate=int(time.time() * 1000))
            self.packet_count += 1

    def _bridge_ended(self, proc, generation):
        with self.lock:
            if proc is not self.bridge_proc or generation != self.generation:
                return
            self.bridge_proc = None
            self.mqtt_connected = False
            self.mqtt_state = "MQTT bridge đã ngắt kết nối"
        stop_bridge(proc)

    def require_device(self, sn, pn=None):
        with self.lock:
            if self.retired or not self.logged_in:
                raise ApiError(401, "Phiên Cloud đã hết hạn")
            device = self.devices.get(sn) if isinstance(sn, str) else None
            if not device or (pn is not None and device["pn"] != pn):
                raise ApiError(403, "Thiết bị không thuộc phiên Cloud này")
            return device

    def _bridge_request(self, payloads):
        failure = None
        with self.lock:
            proc = self.bridge_proc
            if self.retired or not self.mqtt_connected or not proc or proc.poll() is not None:
                raise ApiError(503, "MQTT chưa kết nối")
            for payload in payloads:
                self.require_device(payload["sn"], payload["pn"])
            fd = proc.stdin.fileno()
            generation = self.generation
            for payload in payloads:
                data = (json.dumps(payload, separators=(",", ":")) + "\n").encode()
                if len(data) > os.fpathconf(fd, "PC_PIPE_BUF"):
                    raise ApiError(413, "MQTT command exceeds the bridge message limit")
                try:
                    os.write(fd, data)
                except BlockingIOError:
                    raise ApiError(503, "Hàng đợi MQTT đang đầy") from None
                except OSError as error:
                    failure = error
                    break
        if failure:
            self._bridge_ended(proc, generation)
            raise ApiError(503, "MQTT bridge đã ngắt kết nối") from None

    def refresh(self, pn=None, sn=None):
        with self.lock:
            if pn is None and sn is None:
                targets = [(d["pn"], d["sn"]) for d in self.devices.values()]
            elif not isinstance(pn, str) or not isinstance(sn, str):
                raise ApiError(400, "Cần cung cấp cả pn và sn")
            else:
                targets = [(pn, sn)]
        self._bridge_request([{"action": "trigger_realtime", "pn": p, "sn": s} for p, s in targets])

    def send_cmd(self, pn, sn, cmd, tlv_hex, group):
        if (not isinstance(pn, str) or not isinstance(sn, str) or
                type(cmd) is not int or not 0 <= cmd <= 0xFFFF or
                type(group) is not int or not 0 <= group <= 255 or
                not isinstance(tlv_hex, str) or len(tlv_hex) > 4096 or
                not re.fullmatch(r"(?:[0-9a-fA-F]{2})*", tlv_hex)):
            raise ApiError(400, "Lệnh Cloud không hợp lệ")
        self._bridge_request([{"action": "send_cmd", "pn": pn, "sn": sn,
                               "cmd": cmd, "group": group, "tlv_hex": tlv_hex}])
        # Bridge ACK events carry the command and SN, without a request identifier.
        return {"status": "queued"}

    def logout(self):
        with self.lock:
            self.generation += 1
            self.retired = True
            proc, self.bridge_proc = self.bridge_proc, None
            self.logged_in = self.mqtt_connected = False
            self.mqtt_state = "Chưa kết nối Cloud"
            self.auth_token = self.user_id = self.gtoken = self.email = ""
            self.devices.clear()
            self.acks.clear()
        if proc:
            stop_bridge(proc)

    def snapshot(self):
        with self.lock:
            devices = deepcopy(list(self.devices.values()))
            cutoff = int(time.time() * 1000) - 30_000
            for device in devices:
                observed = device.pop("onlineSince")
                device["wifiOnline"] &= (device["lastUpdate"] or observed) >= cutoff
            return {
                "loggedIn": self.logged_in,
                "region": self.region,
                "email": self.email,
                "mqttConnected": self.mqtt_connected,
                "mqttState": self.mqtt_state,
                "packetCount": self.packet_count,
                "devices": devices,
                "acks": deepcopy(list(self.acks)),
                "logs": self.logs[-60:],
            }


def stop_bridge(proc):
    try:
        proc.terminate()
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    finally:
        # The reader owns stdout and closes it after EOF.
        if proc.stdin:
            try:
                proc.stdin.close()
            except OSError:
                pass


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require_upstream_success(response):
    if response.get("code") != 0:
        raise ApiError(502, response.get("msg") or "Anker API request failed")


SESSIONS = {}  # sid -> CloudSessionState
SESSIONS_LOCK = threading.Lock()
MAX_SESSIONS = 25
SESSION_IDLE_TTL_SEC = 900  # Auto-close idle MQTT bridge after 15 minutes to keep Render Free tier fast


def get_session(sid):
    with SESSIONS_LOCK:
        session = SESSIONS.get(sid)
        if session:
            session.last_seen = time.time()
        return session


def login_session(old_sid, region, email, password):
    if (not isinstance(region, str) or region not in REGIONS or
            not isinstance(email, str) or not email.strip() or len(email) > 320 or
            not isinstance(password, str) or not password or len(password) > 1024):
        raise ApiError(400, "Thông tin đăng nhập không hợp lệ")
    return _open_login_session(old_sid, CloudSessionState.login, region, email.strip(), password)


def login_token_session(old_sid, region, auth_token, user_id, email=''):
    return _open_login_session(old_sid, CloudSessionState.login_with_token, region, auth_token, user_id, email)


def _open_login_session(old_sid, authenticate, *credentials):
    with SESSIONS_LOCK:
        previous = SESSIONS.get(old_sid)
        if old_sid and previous is None:
            raise ApiError(409, "Phiên Cloud cũ đã hết hạn. Hãy thử đăng nhập lại.")
    session = CloudSessionState(secrets.token_hex(32))
    try:
        authenticate(session, *credentials)
        with SESSIONS_LOCK:
            check_login_capacity(old_sid, previous)
        session._start_mqtt_bridge()
        with SESSIONS_LOCK:
            check_login_capacity(old_sid, previous)
            if previous:
                del SESSIONS[old_sid]
            SESSIONS[session.sid] = session
            session.last_seen = time.time()
        if previous:
            previous.logout()
        if session.retired:
            raise ApiError(409, "Phiên Cloud đã kết thúc")
        return session
    except Exception:
        remove_session(session.sid)
        session.logout()
        raise


def check_login_capacity(old_sid, previous):
    # Called with SESSIONS_LOCK held both before startup and before publication.
    if previous and SESSIONS.get(old_sid) is not previous:
        raise ApiError(409, "Phiên Cloud đã thay đổi")
    if not previous and len(SESSIONS) >= MAX_SESSIONS:
        raise ApiError(503, "Cloud đang đạt giới hạn phiên")


def remove_session(sid):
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


class ThreadedHTTPServer(HTTPServer):
    def __init__(self, *args):
        self.workers = ThreadPoolExecutor(max_workers=16)
        self.worker_slots = threading.BoundedSemaphore(16)
        super().__init__(*args)

    def get_request(self):
        request, address = super().get_request()
        request.settimeout(8)
        return request, address

    def process_request(self, request, address):
        if not self.worker_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        self.workers.submit(self._handle_request, request, address)

    def _handle_request(self, request, address):
        try:
            self.finish_request(request, address)
        except (OSError, TimeoutError):
            pass
        finally:
            self.shutdown_request(request)
            self.worker_slots.release()

    def server_close(self):
        super().server_close()
        self.workers.shutdown()


MAX_BODY = 512 * 1024
RATE_LOCK = threading.Lock()
LOGIN_SLOTS = threading.BoundedSemaphore(4)
RATE_EVENTS = {}


def check_rate(action, ip, per_ip, total):
    now = time.monotonic()
    with RATE_LOCK:
        events = RATE_EVENTS.setdefault(action, deque())
        while events and now - events[0][0] >= 60:
            events.popleft()
        if len(events) >= total or sum(addr == ip for _, addr in events) >= per_ip:
            raise ApiError(429, "Quá nhiều yêu cầu, vui lòng thử lại sau")
        events.append((now, ip))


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
        return bool(DEBUG_LOG_KEY) and secrets.compare_digest(
            self.headers.get("X-Debug-Key", "").encode(), DEBUG_LOG_KEY.encode()
        )

    def _get_sid(self):
        return self.headers.get("X-Session-ID", "").strip()

    def _json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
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
            if HTML_BYTES is None:
                self._json(404, {"ok": False, "error": "index.html not found"})
                return
            data = HTML_BYTES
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
            sid = self._get_sid()
            st = get_session(sid)
            if st is None:
                self._json(200, {
                    "ok": True, "loggedIn": False, "region": "us", "email": "",
                    "mqttConnected": False, "mqttState": "Chưa kết nối Cloud",
                    "packetCount": 0, "devices": [], "logs": []
                })
            else:
                self._json(200, {"ok": True, "sid": sid, **st.snapshot()})
        else:
            self._json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        is_login = path in ("/api/cloud/login", "/api/cloud/token-login")
        try:
            if path == "/api/debug-log":
                if not self._check_debug_key():
                    raise ApiError(403, "Invalid debug key")
                check_rate("debug", self.client_address[0], 6, 30)
            if is_login:
                check_rate("login", self.client_address[0], 6, 24)
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) > 1:
                raise ApiError(400, "Invalid request framing")
            if lengths and not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
                raise ApiError(400, "Invalid Content-Length")
            length = int(lengths[0]) if lengths else 0
            if length > MAX_BODY:
                raise ApiError(413, "Request body too large")
            raw = self.rfile.read(length) if length else b"{}"
            if length and len(raw) != length:
                raise ApiError(400, "Incomplete request body")
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ApiError(400, "Expected a JSON object")
            sid = self._get_sid()
            if is_login:
                if not LOGIN_SLOTS.acquire(blocking=False):
                    raise ApiError(503, "Cloud đang xử lý nhiều yêu cầu đăng nhập")
                try:
                    region = body.get("region", "us")
                    if "auth_token" in body or path == "/api/cloud/token-login":
                        st = login_token_session(sid, region, body.get("auth_token"),
                                                 body.get("user_id"), body.get("email", ""))
                    else:
                        st = login_session(sid, region, body.get("email"), body.get("password"))
                finally:
                    LOGIN_SLOTS.release()
                self._json(200, {"ok": True, "sid": st.sid, **st.snapshot()})
            elif path == "/api/cloud/logout":
                remove_session(sid)
                self._json(200, {"ok": True, "loggedIn": False, "devices": []})
            elif path.startswith("/api/cloud/"):
                st = get_session(sid)
                if not st:
                    raise ApiError(401, "Phiên Cloud đã hết hạn, vui lòng đăng nhập lại.")
                if path == "/api/cloud/refresh":
                    st.refresh(body.get("pn"), body.get("sn"))
                    self._json(200, {"ok": True, **st.snapshot()})
                elif path == "/api/cloud/cmd":
                    result = st.send_cmd(body.get("pn"), body.get("sn"), body.get("cmd"),
                                         body.get("tlv_hex", ""), body.get("group", 0x0F))
                    self._json(202, {"ok": True, **result})
                elif path == "/api/cloud/a1903-group":
                    self._json(200, {"ok": True, "members": self._a1903_group(st, body.get("sn"))})
                elif path in A2345_SETTINGS:
                    self._json(200, {"ok": True, **self._a2345_settings(st, path, body)})
                else:
                    raise ApiError(404, "Unknown endpoint")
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
            else:
                raise ApiError(404, "Unknown endpoint")
        except ApiError as e:
            self._json(e.status, {"ok": False, "error": str(e)})
        except TimeoutError:
            self._json(408, {"ok": False, "error": "Request timed out"})
        except (ValueError, TypeError, KeyError, RecursionError):
            self._json(400, {"ok": False, "error": "Invalid request"})
        except (RuntimeError, urllib.error.URLError):
            self._json(502, {"ok": False, "error": "Anker Cloud request failed"})
        except OSError:
            self._json(503, {"ok": False, "error": "Cloud service unavailable"})

    def _a1903_group(self, st, sn):
        device = st.require_device(sn)
        if device["pn"] not in ("A1903", "A1902"):
            raise ApiError(403, "Thiết bị phải là đế sạc A1903")
        result = st._api_post(st.region, "/mini_power/v1/app/group/get_group_devices",
                              {"device_sn": sn}, authed=True)
        require_upstream_success(result)
        st.require_device(sn, device["pn"])
        payload = result.get("data")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (ValueError, RecursionError) as error:
                raise ApiError(502, "Phản hồi nhóm A1903 không hợp lệ") from error
        members = payload.get("sub_device_list") if isinstance(payload, dict) else None
        if not isinstance(members, list):
            raise ApiError(502, "Phản hồi nhóm A1903 không hợp lệ")
        unique = {}
        for member in members:
            serial = member.get("sub_sn") if isinstance(member, dict) else None
            pn = member.get("sub_pn") if isinstance(member, dict) else None
            if isinstance(serial, str) and serial and isinstance(pn, str) and pn:
                unique.setdefault(serial, {"sub_sn": serial, "sub_pn": pn})
        return list(unique.values())

    def _a2345_settings(self, st, path, body):
        sn = body.get("sn")
        st.require_device(sn, "A2345")
        suffix, sn_key = A2345_SETTINGS[path]
        args = {sn_key: sn}
        if suffix == "set_port_remark":
            port = str(body.get("port_name", "")).strip().upper()
            if port not in ("C1", "C2", "C3", "C4", "A1", "A2"):
                raise ApiError(400, "port_name must be C1..C4, A1, or A2")
            args.update(port_name=port, remark=str(body.get("remark", "")).strip()[:40])
        namespace = "style" if suffix == "get_manual_clock_screensavers" else "setting"
        result = st._api_post(st.region, f"/mini_power/v1/app/{namespace}/{suffix}", args, authed=True)
        require_upstream_success(result)
        st.require_device(sn, "A2345")
        data = result.get("data") or {}
        if suffix == "get_port_remarks":
            return {"remarks": {str(item["port_name"]).upper(): str(item.get("remark") or "")
                                for item in data.get("port_remarks") or []
                                if isinstance(item, dict) and item.get("port_name")}}
        if suffix == "get_manual_clock_screensavers":
            if not isinstance(data, dict) or not isinstance(data.get("list"), list):
                raise ApiError(502, "Phản hồi danh sách ảnh A2345 không hợp lệ")
            return {"list": data["list"]}
        return {"port_name": args["port_name"], "remark": args["remark"]}


A2345_SETTINGS = {
    "/api/cloud/a2345/port_remarks": ("get_port_remarks", "device_sn"),
    "/api/cloud/a2345/set_port_remark": ("set_port_remark", "device_sn"),
    "/api/cloud/a2345/manual_screensavers": ("get_manual_clock_screensavers", "sn"),
}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8787"))
    srv = ThreadedHTTPServer(("0.0.0.0", port), Handler)
    print(f"Anker Prime Monitor Multi-User Web + Cloud MQTT Server running at http://localhost:{port}")
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        with SESSIONS_LOCK:
            sessions = list(SESSIONS.values())
            SESSIONS.clear()
        for st in sessions:
            st.logout()
    finally:
        srv.server_close()
