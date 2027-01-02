#!/usr/bin/env python3
"""
Anker Prime Monitor - AWS IoT MQTT 3.1.1 Mutual-TLS Bridge (Zero External Dependencies)
Connects to Anker's AWS IoT Core broker on port 8883 using X.509 client certificate & key,
subscribes to dt/anker_power/<pn>/<sn>/{state_info,param_info}, sends realtime triggers,
and streams decoded telemetry as JSON lines to stdout.
"""
import atexit
import base64
import json
import os
import shutil
import signal
import socket
import ssl
import struct
import sys
import tempfile
import threading
import time


_stdout_lock = threading.Lock()


def emit(obj):
    with _stdout_lock:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def encode_remaining_length(length):
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        out.append(byte)
        if length == 0:
            break
    return bytes(out)


def encode_mqtt_str(s):
    b = s.encode("utf-8")
    return struct.pack("!H", len(b)) + b


def build_connect_packet(client_id, keepalive=45):
    var_hdr = encode_mqtt_str("MQTT") + bytes([0x04, 0x02]) + struct.pack("!H", keepalive)
    payload = encode_mqtt_str(client_id)
    body = var_hdr + payload
    return bytes([0x10]) + encode_remaining_length(len(body)) + body


def build_subscribe_packet(pkt_id, topics):
    body = struct.pack("!H", pkt_id)
    for t in topics:
        body += encode_mqtt_str(t) + bytes([0x00])
    return bytes([0x82]) + encode_remaining_length(len(body)) + body


def build_publish_packet(topic, payload_bytes):
    body = encode_mqtt_str(topic) + payload_bytes
    return bytes([0x30]) + encode_remaining_length(len(body)) + body


def read_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("EOF from MQTT broker")
        buf.extend(chunk)
    return bytes(buf)


def read_packet(sock):
    first = read_exact(sock, 1)[0]
    mult = 1
    rem_len = 0
    while True:
        b = read_exact(sock, 1)[0]
        rem_len += (b & 0x7F) * mult
        if (b & 0x80) == 0:
            break
        mult *= 128
    body = read_exact(sock, rem_len) if rem_len > 0 else b""
    return first, body


def xor_checksum(data):
    x = 0
    for b in data:
        x ^= b
    return x


def build_anker_frame(cmd_id, tlv=None, group=0x0F):
    # Anker FF 09 MQTT frame: len is little-endian (<H), cmd_id is BIG-ENDIAN (>H)!
    # DeviceHexDataTypes: ui=0x01, sile=0x02, var=0x03, bin=0x04
    ts = struct.pack("<I", int(time.time()))
    if tlv is None:
        if cmd_id == 0x0057:
            # Standard CMD_REALTIME_TRIGGER (A1903 / A25X7): A1=22, A2=[ui=0x01, 1], A3=[var=0x03, u32le(60)], FE=[var=0x03, ts]
            tlv = (
                bytes([0xA1, 0x01, 0x22, 0xA2, 0x02, 0x01, 0x01, 0xA3, 0x05, 0x03])
                + struct.pack("<I", 60)
                + bytes([0xFE, 0x05, 0x03])
                + ts
            )
        else:
            tlv = bytes([0xA1, 0x01, 0x22, 0xFE, 0x05, 0x03]) + ts
    total_len = 10 + len(tlv)
    hdr = bytes([0xFF, 0x09]) + struct.pack("<H", total_len) + bytes([0x03, 0x00, group & 0xFF]) + struct.pack(">H", cmd_id)
    raw = hdr + tlv
    return raw + bytes([xor_checksum(raw)])


# Known charger PNs use different temperature telemetry from power banks.
CHARGER_PNS = {"A1902", "A1903", "A2345", "A25X7", "A2687", "A2693", "A2697", "A91B2"}
POWER_BANK_PNS = {"A110A", "A110B", "A110G", "A110W", "A110Y", "A1336", "A1340", "A1341"}


def decode_anker_payload(topic, raw_bytes):
    parts = topic.split("/")
    pn = parts[2] if len(parts) >= 4 else ""
    if pn.upper() in CHARGER_PNS or pn.upper() in POWER_BANK_PNS:
        pn = pn.upper()
    sn = parts[3] if len(parts) >= 4 else ""
    result = {"pn": pn, "sn": sn, "topic": topic, "ports": [], "totalW": None, "tempC": None, "batPct": None}

    text = None
    try:
        text = raw_bytes.decode("utf-8", errors="ignore")
        j = json.loads(text)
    except Exception:
        j = None

    bin_data = None
    if isinstance(j, dict):
        # Extract any direct JSON telemetry fields if present
        for k in ("total_output_power", "totalOutputPower", "total_power", "ac_output_power"):
            if k in j and isinstance(j[k], (int, float)):
                result["totalW"] = float(j[k])
        for k in ("temperature", "temp", "device_temp"):
            if k in j and isinstance(j[k], (int, float)):
                result["tempC"] = float(j[k])
        for k in ("battery_soc", "soc", "battery_percent"):
            if k in j and isinstance(j[k], (int, float)):
                result["batPct"] = float(j[k])
        # Decode base64 or hex nested payload (standard Anker MQTT envelope)
        p = j.get("payload")
        if isinstance(p, str):
            try:
                inner = json.loads(p)
                if isinstance(inner, dict) and isinstance(inner.get("data"), str):
                    bin_data = base64.b64decode(inner["data"])
            except Exception:
                try:
                    bin_data = base64.b64decode(p)
                except Exception:
                    try:
                        bin_data = bytes.fromhex(p)
                    except Exception:
                        pass
        elif isinstance(j.get("data"), str):
            try:
                bin_data = base64.b64decode(j["data"])
            except Exception:
                pass
    else:
        bin_data = raw_bytes

    # Parse FF 09 binary TLV frame (including 11-byte /res ACK frames: FF 09 0B 00 03 01 0F <cmd> <status> <xor>)
    if bin_data and len(bin_data) >= 11 and bin_data[0] == 0xFF and bin_data[1] == 0x09:
        cmd_id = struct.unpack_from(">H", bin_data, 7)[0]
        result["cmd"] = f"0x{cmd_id:04X}"
        tlvs = {}
        # Optional response status byte at index 9 if it is not a TLV tag (>= 0xA0)
        i = 10 if (len(bin_data) > 10 and bin_data[9] < 0xA0) else 9
        end = len(bin_data) - 1
        while i + 2 <= end:
            t = bin_data[i]
            # Detect 2-byte LE length for long str(0x00)/bin(0x04) fields (e.g. theme URLs in 0x0A02)
            l = bin_data[i + 1]
            len_bytes = 1
            if i + 4 <= end:
                l2 = struct.unpack_from("<H", bin_data, i + 1)[0]
                if bin_data[i + 3] in (0x00, 0x04) and 255 < l2 <= (end - (i + 3)):
                    l = l2
                    len_bytes = 2
            if i + 1 + len_bytes + l > end:
                break
            tlvs[t] = bin_data[i + 1 + len_bytes : i + 1 + len_bytes + l]
            i += 1 + len_bytes + l

        def _tlv_ui(tag):
            v = tlvs.get(tag)
            if not v:
                return None
            return v[1] if (len(v) == 2 and v[0] == 0x01) else v[-1]

        def _tlv_bin(tag):
            v = tlvs.get(tag)
            if not v:
                return None
            return v[1:] if (len(v) >= 2 and v[0] == 0x04) else v

        def _tlv_u32(tag):
            v = tlvs.get(tag)
            if not v:
                return None
            raw = v[1:] if (len(v) >= 5 and v[0] in (0x03, 0x04, 0x05)) else v
            return int(struct.unpack_from("<I", raw, 0)[0]) if len(raw) >= 4 else None

        # Model-specific exact MQTT TLV decoding:
        # 1) A1903 (150W Charging Base): 0x0303 uses 0xA2..0xA4 (C1, C2, A1) with 0.1x scale; 0x0309/0x0a00 has 0xA1 = docked battery SOC %
        if pn in ("A1903", "A1902"):
            if 0xA1 in tlvs and len(tlvs[0xA1]) >= 1:
                soc = tlvs[0xA1][-1]
                if 0 <= soc <= 100:
                    result["batPct"] = float(soc)
            port_names = ["USB-C 1", "USB-C 2", "USB-A 1"]
            parsed_ports = []
            tot_w = 0.0
            for idx, tag in enumerate([0xA2, 0xA3, 0xA4]):
                val = tlvs.get(tag)
                if val and len(val) >= 7:
                    off = 1 if (len(val) >= 8 and val[0] == 0x04) else 0
                    if off + 7 <= len(val):
                        st = val[off]
                        v = struct.unpack_from("<H", val, off + 1)[0] * 0.1
                        a = struct.unpack_from("<H", val, off + 3)[0] * 0.1
                        w = struct.unpack_from("<H", val, off + 5)[0] * 0.1
                        if 0 <= v <= 60 and 0 <= a <= 15 and 0 <= w <= 200:
                            active = (st != 0) or (w > 0.05)
                            parsed_ports.append({"name": port_names[idx], "v": round(v, 2), "a": round(a, 2), "w": round(w, 1), "active": active})
                            if active:
                                tot_w += w
                elif val and len(val) in (2, 3) and cmd_id == 0x0A00:
                    off = 1 if len(val) == 3 else 0
                    w = struct.unpack_from("<H", val, off)[0] * 0.1
                    if 0 <= w <= 200:
                        parsed_ports.append({"name": port_names[idx], "v": 0.0, "a": 0.0, "w": round(w, 1), "active": w > 0.05})
                        tot_w += w
            if parsed_ports:
                result["ports"] = parsed_ports
                result["totalW"] = round(tot_w, 1)
        # 2) A25X7 (Qi2 / MagGo Wireless Station): 3 wireless pads (iPhone, Watch, AirPods)
        elif pn == "A25X7":
            port_names = ["iPhone Qi2", "Apple Watch", "AirPods"]
            start_tag = 0xA4 if cmd_id == 0x0A00 and 0xA4 in tlvs and 0xA2 not in tlvs else 0xA2
            parsed_ports = []
            tot_w = 0.0
            for idx in range(3):
                val = tlvs.get(start_tag + idx)
                if val and len(val) >= 7:
                    off = 1 if (len(val) >= 8 and val[0] == 0x04) else 0
                    if off + 7 <= len(val):
                        st = val[off]
                        v = abs(struct.unpack_from("<h", val, off + 1)[0]) * 0.001
                        a = abs(struct.unpack_from("<h", val, off + 3)[0]) * 0.001
                        w = abs(struct.unpack_from("<h", val, off + 5)[0]) * 0.01
                        if 0 <= v <= 30 and 0 <= a <= 10 and 0 <= w <= 65:
                            active = (st != 0) or (w > 0.05)
                            parsed_ports.append({"name": port_names[idx], "v": round(v, 2), "a": round(a, 2), "w": round(w, 1), "active": active})
                            if active:
                                tot_w += w
            if parsed_ports:
                result["ports"] = parsed_ports
                result["totalW"] = round(tot_w, 1)
        # 3) A2345 (250W Station) & A91B2 (240W 8-in-1 Station): 6 ports (C1..C4, A1..A2)
        # 0x0303 uses tags 0xA2..0xA7; 0x0a00 uses tags 0xA4..0xA9 (same 7-byte format!)
        else:
            port_names = ["USB-C 1", "USB-C 2", "USB-C 3", "USB-C 4", "USB-A 1", "USB-A 2"]
            tags = [0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9] if (cmd_id == 0x0A00 and 0xA8 in tlvs) else [0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7]
            parsed_ports = []
            tot_w = 0.0
            for idx, tag in enumerate(tags):
                val = tlvs.get(tag)
                if val and len(val) >= 7:
                    off = 1 if (len(val) >= 8 and val[0] == 0x04) else 0
                    if off + 7 <= len(val):
                        st = val[off]
                        v = abs(struct.unpack_from("<h", val, off + 1)[0]) * 0.001
                        a = abs(struct.unpack_from("<h", val, off + 3)[0]) * 0.001
                        w = abs(struct.unpack_from("<h", val, off + 5)[0]) * 0.01
                        if 0 <= v <= 60 and 0 <= a <= 15 and 0 <= w <= 300:
                            active = (st != 0) or (w > 0.05)
                            parsed_ports.append({"name": port_names[idx], "v": round(v, 2), "a": round(a, 2), "w": round(w, 1), "active": active})
                            if active:
                                tot_w += w
            if parsed_ports:
                result["ports"] = parsed_ports
                result["totalW"] = round(tot_w, 1)

            # Decode A2345 full device settings from 0x0A00 / 0x0A02 / 0x030F / 0x0311
            if pn == "A2345":
                a2345 = {}
                if cmd_id == 0x0A00:
                    um = _tlv_ui(0xB1)
                    if um is not None and 1 <= um <= 5:
                        a2345["usageMode"] = int(um)
                    tm = _tlv_ui(0xB0)
                    if tm is not None and 0 <= tm <= 4:
                        a2345["displayTimeoutMode"] = int(tm)
                    br = _tlv_ui(0xB3)
                    if br is not None and 10 <= br <= 100:
                        a2345["brightness"] = int(br)
                    km = _tlv_ui(0xB4)
                    if km is not None and km in (0, 1):
                        a2345["knobReverse"] = bool(km == 1)
                    cm = _tlv_ui(0xB5)
                    if cm is not None and cm in (0, 1):
                        a2345["clock24h"] = bool(cm == 1)
                    af = _tlv_bin(0xAF)
                    if af and len(af) >= 1:
                        flags = af[0]
                        a2345["clockSwitch"] = bool(flags & 0x80)
                        a2345["holidaySwitch"] = bool(flags & 0x40)
                        a2345["themeType"] = int(flags & 0x07)
                        if len(af) >= 5:
                            a2345["themeId"] = int(struct.unpack_from("<I", af, 1)[0])
                    b8 = _tlv_bin(0xB8)
                    if b8 and len(b8) >= 7:
                        a2345["customProfileNumber"] = int(b8[0])
                        a2345["customAutoExit"] = bool(b8[1] != 0)
                        a2345["customWatts"] = [int(b8[2]), int(b8[3]), int(b8[4]), int(b8[5]), int(b8[6])]
                    b9 = _tlv_bin(0xB9)
                    if b9 and len(b9) >= 5:
                        a2345["clockStartHour"] = int(b9[0])
                        a2345["clockStartMinute"] = int(b9[1])
                        a2345["clockEndHour"] = int(b9[2])
                        a2345["clockEndMinute"] = int(b9[3])
                        a2345["clockWeekdays"] = int(b9[4])
                    ba = _tlv_bin(0xBA)
                    if ba and len(ba) >= 10:
                        a2345["customProtocolMasks"] = [int(ba[0]), int(ba[3]), int(ba[6]), int(ba[9])]
                    port_switches = []
                    port_controls = []
                    prio_mask = 0
                    for pidx in range(5):
                        pb = _tlv_bin(0xAA + pidx)
                        if pb and len(pb) >= 1:
                            sw_on = bool(pb[0] != 0)
                            port_switches.append(sw_on)
                            pc = {"isOn": sw_on}
                            if len(pb) >= 9:
                                pc["startEnabled"] = bool(pb[1] != 0)
                                pc["startHour"] = int(pb[2])
                                pc["startMinute"] = int(pb[3])
                                pc["startWeekdays"] = int(pb[4] & 0x7F)
                                pc["endEnabled"] = bool(pb[5] != 0)
                                pc["endHour"] = int(pb[6])
                                pc["endMinute"] = int(pb[7])
                                pc["endWeekdays"] = int(pb[8] & 0x7F)
                            if len(pb) >= 18:
                                pc["timerEnabled"] = bool(pb[9] != 0)
                                pc["timerSeconds"] = int(struct.unpack_from("<I", pb, 10)[0])
                                pc["timerRemainingSeconds"] = int(struct.unpack_from("<I", pb, 14)[0])
                            port_controls.append(pc)
                            if pidx < 4 and len(pb) >= 19 and pb[18] == 2:
                                prio_mask |= (1 << pidx)
                    if len(port_switches) == 5:
                        a2345["portSwitches"] = port_switches
                        a2345["portControls"] = port_controls
                        a2345["portPriorityMask"] = prio_mask
                elif cmd_id == 0x0302:
                    pidx = _tlv_ui(0xA2)
                    sw = _tlv_ui(0xA3)
                    if pidx is not None and 0 <= pidx < 5 and sw is not None:
                        a2345["portSwitchEvent"] = {"port": int(pidx), "on": bool(sw != 0)}
                elif cmd_id == 0x0307:
                    pidx = _tlv_ui(0xA2)
                    tb = _tlv_bin(0xA3)
                    if pidx is not None and 0 <= pidx < 5 and tb and len(tb) >= 9:
                        a2345["portTimerEvent"] = {
                            "port": int(pidx),
                            "enabled": bool(tb[0] != 0),
                            "seconds": int(struct.unpack_from("<I", tb, 1)[0]),
                            "remaining": int(struct.unpack_from("<I", tb, 5)[0]),
                        }
                elif cmd_id == 0x0A02:
                    flags = _tlv_ui(0xA2)
                    if flags is not None:
                        a2345["clockSwitch"] = bool(flags & 0x80)
                        a2345["holidaySwitch"] = bool(flags & 0x40)
                        a2345["themeType"] = int(flags & 0x07)
                    tid = _tlv_u32(0xA3)
                    if tid is not None:
                        a2345["themeId"] = tid
                    a6v = _tlv_ui(0xA6)
                    if a6v is not None:
                        a2345["customClockTimeVisible"] = bool(a6v != 0)
                elif cmd_id == 0x030F:
                    pm = _tlv_ui(0xA3)
                    if pm is not None:
                        a2345["portPriorityMask"] = int(pm & 0x0F)
                elif cmd_id == 0x0311:
                    tid = _tlv_u32(0xA2)
                    if tid is not None:
                        a2345["themeId"] = tid
                    flags = _tlv_ui(0xA4)
                    if flags is not None:
                        a2345["themeType"] = int(flags & 0x07)
                if a2345:
                    result["a2345State"] = a2345

        if 0xB0 in tlvs and len(tlvs[0xB0]) >= 2 and result["totalW"] is None and pn != "A2345":
            result["totalW"] = struct.unpack_from("<H", tlvs[0xB0], 0)[0] / 10.0
        # Desktop stations (A2345, A91B2, A1903, A25X7) do NOT expose a hardware temp sensor
        # (0xB3 = 01 3C is Screen Timeout 60s, NOT 60°C!). Only parse temp for battery devices.
        if pn not in CHARGER_PNS:
            for temp_tag in (0xBC, 0xBD):
                if temp_tag in tlvs and len(tlvs[temp_tag]) >= 1 and result["tempC"] is None:
                    tv = tlvs[temp_tag][-1]
                    if 5 <= tv <= 95:
                        result["tempC"] = float(tv)
                        break

        # Extract command ACK status if this is a /res reply frame
        if "/res" in topic and len(bin_data) > 10:
            result["ackCmd"] = cmd_id & 0x07FF
            result["ackStatus"] = int(bin_data[9])

    result["preview"] = (text[:180] if text else bin_data.hex()[:120]) if (text or bin_data) else ""
    return result


class AnkerMQTTBridge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.sock = None
        self.lock = threading.Lock()
        self.running = True
        self.cert_directory = None

    def _cleanup_certs(self):
        if self.cert_directory is not None:
            try:
                shutil.rmtree(self.cert_directory)
            except FileNotFoundError:
                pass
            self.cert_directory = None

    def _tls_context(self):
        ctx = ssl.create_default_context()
        self.cert_directory = tempfile.mkdtemp(prefix="anker_mqtt_")
        try:
            paths = []
            for name, field in (("client.crt", "certificate_pem"), ("client.key", "private_key")):
                path = os.path.join(self.cert_directory, name)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as pem:
                    pem.write(self.cfg.pop(field))
                paths.append(path)
            ctx.load_cert_chain(certfile=paths[0], keyfile=paths[1])
            return ctx
        finally:
            self._cleanup_certs()

    def _send_raw(self, data):
        with self.lock:
            if self.sock:
                self.sock.sendall(data)

    def publish_cmd(self, pn, sn, cmd_id, tlv=None, owner_id=None, group=0x0F):
        topic = f"cmd/anker_power/{pn}/{sn}/req"
        frame = build_anker_frame(cmd_id, tlv=tlv, group=group)
        now_ts = int(time.time())
        acct = owner_id or self.cfg.get("user_id", "")
        cert_id = self.cfg.get("certificate_id") or self.cfg.get("thing_name", "")
        env = json.dumps({
            "head": {
                "version": "1.0.0.1",
                "client_id": f"android-{self.cfg.get('app_name','anker_power')}-{self.cfg.get('user_id','')}-{cert_id}",
                "sess_id": "1234-5678",
                "msg_seq": 1,
                "seed": 1,
                "timestamp": now_ts,
                "cmd_status": 2,
                "cmd": 17,
                "sign_code": 1,
                "device_pn": pn,
                "device_sn": sn
            },
            "payload": json.dumps({
                "device_sn": sn,
                "account_id": acct,
                "data": base64.b64encode(frame).decode("ascii")
            }, separators=(",", ":"))
        }, separators=(",", ":")).encode("utf-8")
        self._send_raw(build_publish_packet(topic, env))

    def publish_realtime_trigger(self, pn, sn, owner_id=None):
        if not owner_id:
            for d in self.cfg.get("devices", []):
                if d.get("sn") == sn:
                    owner_id = d.get("owner_user_id")
                    break
        # Per-model exact trigger commands:
        # - A2345 / A91B2: 0x0200 (full 0x0a00 status) + 0x020B (1Hz 0x0303 realtime)
        # - A1903: 0x0057 (CMD_REALTIME_TRIGGER) + 0x0200 (0x0a00 status + docked SOC)
        # - A25X7: 0x0200 + 0x020B + 0x0057
        if pn == "A1903":
            self.publish_cmd(pn, sn, 0x0057, owner_id=owner_id)
            self.publish_cmd(pn, sn, 0x0200, owner_id=owner_id)
            emit({"type": "log", "msg": f"Sent A1903 Realtime (0x0057) + Status (0x0200)"})
        elif pn == "A25X7":
            self.publish_cmd(pn, sn, 0x0200, owner_id=owner_id)
            self.publish_cmd(pn, sn, 0x020B, owner_id=owner_id)
            self.publish_cmd(pn, sn, 0x0057, owner_id=owner_id)
            emit({"type": "log", "msg": f"Sent A25X7 Status/Realtime (0x0200/0x020B/0x0057)"})
        else:
            self.publish_cmd(pn, sn, 0x0200, owner_id=owner_id)
            self.publish_cmd(pn, sn, 0x020B, owner_id=owner_id)
            emit({"type": "log", "msg": f"Sent {pn} Status (0x0200) + Realtime 1Hz (0x020B)"})

    def _stdin_loop(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                cmd = json.loads(line)
                if cmd.get("action") == "trigger_realtime":
                    self.publish_realtime_trigger(cmd["pn"], cmd["sn"])
                elif cmd.get("action") == "send_cmd":
                    pn = cmd["pn"]
                    sn = cmd["sn"]
                    cmd_id = int(cmd["cmd"])
                    group = int(cmd.get("group", 0x0F))
                    tlv_hex = cmd.get("tlv_hex", "")
                    tlv_bytes = bytes.fromhex(tlv_hex) if tlv_hex else None
                    owner_id = None
                    for d in self.cfg.get("devices", []):
                        if d.get("sn") == sn:
                            owner_id = d.get("owner_user_id")
                            break
                    self.publish_cmd(pn, sn, cmd_id, tlv=tlv_bytes, owner_id=owner_id, group=group)
                    emit({"type": "log", "msg": f"TX Cloud Remote cmd=0x{cmd_id:04X} ({len(tlv_bytes or b'')}B)"})
                elif cmd.get("action") == "stop":
                    break
            except Exception as e:
                emit({"type": "error", "msg": f"stdin cmd error: {type(e).__name__}"})

        # EOF also means the parent exited or closed the bridge.
        self.running = False
        with self.lock:
            if self.sock:
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def _ping_loop(self):
        tick = 0
        while self.running:
            time.sleep(8)
            tick += 1
            try:
                if self.sock:
                    # Renew realtime trigger every 8s for A2345/A91B2/A25X7 (0x020B) and every 48s for A1903 (0x0057)
                    for d in self.cfg.get("devices", []):
                        pn = d.get("pn", "")
                        if pn == "A1903":
                            if tick % 6 == 0:
                                self.publish_cmd(pn, d["sn"], 0x0057, owner_id=d.get("owner_user_id"))
                        else:
                            self.publish_cmd(pn, d["sn"], 0x020B, owner_id=d.get("owner_user_id"))
                    if tick % 3 == 0:
                        self._send_raw(bytes([0xC0, 0x00]))  # PINGREQ every 24s
            except Exception:
                pass

    def run(self):
        ctx = self._tls_context()
        threading.Thread(target=self._stdin_loop, daemon=True).start()
        threading.Thread(target=self._ping_loop, daemon=True).start()

        host = self.cfg["endpoint_addr"]
        port = int(self.cfg.get("port", 8883))
        thing = self.cfg.get("thing_name") or self.cfg["client_id"]
        app_name = self.cfg.get("app_name") or "anker_power"
        cid_candidates = [thing, f"{app_name}_{thing}", f"android-{app_name}-{self.cfg.get('user_id','')}-{thing}"]
        cid_idx = 0
        devices = self.cfg.get("devices", [])

        while self.running:
            try:
                client_id = cid_candidates[cid_idx % len(cid_candidates)]
                self.cfg["client_id"] = client_id
                emit({"type": "status", "state": "connecting", "msg": f"Đang kết nối AWS IoT TLS..."})
                raw_sock = socket.create_connection((host, port), timeout=15)
                tls_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
                tls_sock.settimeout(60)
                with self.lock:
                    self.sock = tls_sock

                self._send_raw(build_connect_packet(client_id, keepalive=45))
                first, body = read_packet(tls_sock)
                if (first >> 4) != 2 or len(body) < 2 or body[1] != 0:
                    cid_idx += 1
                    raise ConnectionError(f"MQTT CONNACK rejected: {body.hex()} (trying next client_id)")

                topics = []
                for d in devices:
                    pn, sn = d["pn"], d["sn"]
                    topics.append(f"dt/anker_power/{pn}/{sn}/#")
                    topics.append(f"cmd/anker_power/{pn}/{sn}/res")
                if topics:
                    self._send_raw(build_subscribe_packet(1, topics))

                emit({"type": "status", "state": "connected", "msg": f"Đã kết nối AWS IoT MQTT ({len(topics)} topics)."})

                # Auto-trigger realtime for A2345 / stations right after connect
                time.sleep(0.5)
                for d in devices:
                    try:
                        self.publish_realtime_trigger(d["pn"], d["sn"])
                    except Exception:
                        pass

                while self.running:
                    try:
                        pkt_type_byte, pkt_body = read_packet(tls_sock)
                    except socket.timeout:
                        self._send_raw(bytes([0xC0, 0x00]))
                        continue
                    pkt_type = pkt_type_byte >> 4
                    if pkt_type == 9:  # SUBACK
                        emit({"type": "log", "msg": f"MQTT SUBACK OK: {pkt_body.hex()}"})
                    elif pkt_type == 3:  # PUBLISH
                        tlen = struct.unpack_from("!H", pkt_body, 0)[0]
                        topic = pkt_body[2 : 2 + tlen].decode("utf-8", errors="ignore")
                        qos = (pkt_type_byte >> 1) & 0x03
                        idx = 2 + tlen + (2 if qos > 0 else 0)
                        payload = pkt_body[idx:]
                        decoded = decode_anker_payload(topic, payload)
                        emit({"type": "log", "msg": f"RX cmd={decoded.get('cmd','-')} W={decoded.get('totalW')} ({len(payload)}B)"})
                        if "/res" in topic and "ackCmd" in decoded:
                            emit({"type": "cmd_ack", "sn": decoded.get("sn", ""), "cmd": decoded["ackCmd"], "status": decoded.get("ackStatus", 0)})
                        emit({"type": "telemetry", "data": decoded})
                    elif pkt_type == 13:  # PINGRESP
                        pass
            except Exception as e:
                emit({"type": "status", "state": "reconnecting", "msg": f"MQTT gián đoạn ({type(e).__name__}) · Thử lại sau 5s..."})
                with self.lock:
                    try:
                        if self.sock:
                            self.sock.close()
                    except Exception:
                        pass
                    self.sock = None
                time.sleep(5)


if __name__ == "__main__":
    cfg_raw = sys.stdin.readline()
    if not cfg_raw:
        sys.exit(1)
    bridge = AnkerMQTTBridge(json.loads(cfg_raw))
    del cfg_raw

    def terminate(signum, _frame):
        # Avoid interrupting mkdtemp before its path is recorded.
        bridge.running = False
        if bridge.cert_directory is None and "private_key" not in bridge.cfg:
            raise SystemExit(128 + signum)

    atexit.register(bridge._cleanup_certs)
    # SIGINT/SIGTERM exit through finally once the SSL loader or bounded
    # network operation returns. No TLS key files exist during network I/O.
    signal.signal(signal.SIGINT, terminate)
    signal.signal(signal.SIGTERM, terminate)
    try:
        bridge.run()
    finally:
        bridge._cleanup_certs()
