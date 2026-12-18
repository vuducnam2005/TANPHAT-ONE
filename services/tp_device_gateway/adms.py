"""ZKTeco iClock / ADMS PUSH HTTP protocol parser and bidirectional command builder.

Verified live on PAC-PC against ZKTeco SenseFace 7B (SN 8116244400150, IP 192.168.1.74,
User-Agent: iClock Proxy/1.09) and official ZKTeco ADMS PUSH protocol:
- GET  /iclock/cdata       : device handshake and option pull
- POST /iclock/cdata       : table=ATTLOG attendance events, table=OPTIONS capabilities,
                             table=OPERLOG/BIODATA/BIOPHOTO/USERINFO read-back metadata
- POST /iclock/querydata   : structured read-back responses to DATA QUERY commands
- GET  /iclock/getrequest  : device heartbeat & bidirectional command dispatch (C:<id>:<cmd>)
- POST /iclock/devicecmd   : command execution ACK (ID=<id>&Return=<code>&CMD=<cmd>) & INFO data

Attendance snapshot photos (ATTPHOTO) remain disabled (ATTPHOTOStamp=None) and are never stored.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


PUNCH_STATE_TO_EVENT_TYPE = {
    "0": "check_in",
    "1": "check_out",
    "2": "break_out",
    "3": "break_in",
    "4": "overtime_in",
    "5": "overtime_out",
    "255": "punch",
}

VERIFY_MODE_LABELS = {
    "0": "password",
    "1": "fingerprint",
    "2": "card",
    "3": "password_or_fingerprint",
    "4": "card",
    "15": "face",
    "20": "face_and_fingerprint",
    "25": "palm",
}

# Tables ignored completely without storing (snapshot photos on punch, rtlog noise)
IGNORED_TABLES = frozenset({
    "ATTPHOTO",
    "RTSTATE",
    "RTLOG",
    "FINGERTMP",
})

# Kept as alias for backward compatibility with existing tests/callers
NON_BIOMETRIC_IGNORED_TABLES = frozenset({
    "OPERLOG",
    "ATTPHOTO",
    "BIODATA",
    "USERPIC",
    "BIOPHOTO",
    "OPTIONS",
    "RTSTATE",
    "RTLOG",
    "FINGERTMP",
    "FACE",
})

# Tables parsed for structured metadata read-back (never persisted raw in logs)
METADATA_TABLES = frozenset({
    "OPERLOG",
    "USERINFO",
    "USER",
    "BIODATA",
    "BIOPHOTO",
    "FACE",
    "USERPIC",
})

_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}$")
_CODE_RE = re.compile(r"^[^\s]{1,64}$")
_BIOMETRIC_KEYWORDS = ("BIOPHOTO", "USERPIC", "TMP=", "FACE", "FP ", "PHOTO=")

# Transient ZKTeco return codes eligible for bounded retry
TRANSIENT_DEVICE_ERROR_CODES = frozenset({-1003, -1005, -2, -3})


@dataclass(frozen=True)
class NormalizedEvent:
    device_id: str
    device_serial: str
    employee_code: str
    event_time_device: str       # ISO 8601 with timezone offset, e.g. 2026-12-18T08:30:12+07:00
    event_time_device_utc: str   # UTC ISO 8601 without tz, e.g. 2026-12-18T01:30:12Z
    event_time_server: str       # UTC ISO 8601 when gateway received it
    event_type: str
    punch_state: str
    verify_mode: str
    work_date: str               # YYYY-MM-DD in device local timezone
    raw_payload_hash: str
    raw_line: str
    transaction_id: str
    received_at: str
    dedupe_key: str
    processing_state: str = "queued"
    error_message: str = ""

    def to_odoo_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "device_serial": self.device_serial,
            "employee_code": self.employee_code,
            "event_time_device": self.event_time_device,
            "event_time_device_utc": self.event_time_device_utc,
            "event_time_server": self.event_time_server,
            "event_type": self.event_type,
            "punch_state": self.punch_state,
            "verify_mode": self.verify_mode,
            "work_date": self.work_date,
            "raw_payload_hash": self.raw_payload_hash,
            "raw_payload": self.raw_line,
            "transaction_id": self.transaction_id,
            "received_at": self.received_at,
            "dedupe_key": self.dedupe_key,
            "processing_state": self.processing_state,
            "error_message": self.error_message,
        }


@dataclass(frozen=True)
class CommandAck:
    cmd_id: int
    return_code: int
    cmd: str = ""
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DeviceDataRecord:
    record_type: str  # user | biodata | biophoto | fp | face | oplog | other
    pin: str = ""
    name: str = ""
    privilege: str = ""
    card: str = ""
    bio_type: str = ""
    bio_no: str = ""
    bio_index: str = ""
    valid: str = ""
    major_ver: str = ""
    minor_ver: str = ""
    format_code: str = ""
    size: int = 0
    has_content: bool = False
    content_sha256: str = ""
    template_b64: str = ""  # Only populated for BIODATA template backup; never logged!

    def to_meta_dict(self) -> dict:
        return {
            "record_type": self.record_type,
            "pin": self.pin,
            "name": self.name,
            "privilege": self.privilege,
            "card": self.card,
            "bio_type": self.bio_type,
            "bio_no": self.bio_no,
            "bio_index": self.bio_index,
            "valid": self.valid,
            "major_ver": self.major_ver,
            "minor_ver": self.minor_ver,
            "format_code": self.format_code,
            "size": self.size,
            "has_content": self.has_content,
            "content_sha256": self.content_sha256,
        }


def build_handshake_response(
    serial: str,
    *,
    attlog_stamp: str = "0",
    tz_offset_hours: int = 7,
    delay_sec: int = 5,
    error_delay_sec: int = 30,
    trans_interval_min: int = 1,
) -> str:
    """Build standard ZKTeco iClock/ADMS handshake response.

    ATTPHOTOStamp=None and TransFlag=TransData AttLog disable continuous punch-snapshot
    photo uploads while keeping realtime ATTLOG push and explicit command/query support.
    """
    stamp = (attlog_stamp or "0").strip() or "0"
    lines = [
        f"GET OPTION FROM: {serial}",
        f"Stamp={stamp}",
        f"ATTLOGStamp={stamp}",
        "OpStamp=9999999999",
        "OPERLOGStamp=9999999999",
        "PhotoStamp=None",
        "ATTPHOTOStamp=None",
        f"ErrorDelay={int(error_delay_sec)}",
        f"Delay={int(delay_sec)}",
        "TransTimes=00:00;14:05",
        f"TransInterval={int(trans_interval_min)}",
        "TransFlag=TransData AttLog",
        f"TimeZone={int(tz_offset_hours)}",
        "Realtime=1",
        "Encrypt=0",
        "",
    ]
    return "\n".join(lines)


def compute_dedupe_key(
    *,
    device_id: str,
    device_serial: str,
    employee_code: str,
    event_time_device_utc: str,
    event_type: str,
    transaction_id: str,
    raw_payload_hash: str,
) -> str:
    """Deterministic 3-tier deduplication key:
    1. Device transaction_id if provided.
    2. device_id + employee_code + event_time_device_utc + event_type.
    3. raw_payload_hash fallback if required fields are missing.
    """
    if transaction_id:
        basis = f"tx|{device_serial}|{transaction_id}"
    elif device_id and employee_code and event_time_device_utc and event_type:
        basis = f"ev|{device_id}|{employee_code}|{event_time_device_utc}|{event_type}"
    else:
        basis = f"raw|{device_serial}|{raw_payload_hash}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def _parse_kv_line(line: str) -> dict[str, str]:
    pairs = {}
    for token in line.split("\t"):
        if "=" in token:
            k, v = token.split("=", 1)
            pairs[k.strip().upper()] = v.strip()
    return pairs


def _validate_event_time(ts_str: str, tz: ZoneInfo, now_utc: datetime) -> tuple[datetime, datetime, str]:
    clean = (ts_str or "").strip()
    if not _TS_RE.match(clean):
        raise ValueError(f"invalid_timestamp_format:{clean[:32]}")
    normalized = clean.replace("T", " ")
    local_naive = datetime.strptime(normalized, "%Y-%m-%d %H:%M:%S")
    local_aware = local_naive.replace(tzinfo=tz)
    utc_aware = local_aware.astimezone(UTC)
    if local_aware.year < 2020 or utc_aware > now_utc + timedelta(hours=24):
        raise ValueError(f"timestamp_out_of_range:{clean}")
    return local_aware, utc_aware, local_aware.date().isoformat()


def parse_attlog_line(
    raw_line: str,
    *,
    device_id: str,
    device_serial: str,
    tz_name: str = "Asia/Ho_Chi_Minh",
    now_utc: datetime | None = None,
) -> NormalizedEvent:
    """Parse one tab-separated ZKTeco ATTLOG row into a NormalizedEvent."""
    server_now = (now_utc or datetime.now(UTC)).replace(microsecond=0)
    if server_now.tzinfo is None:
        server_now = server_now.replace(tzinfo=UTC)
    server_iso = server_now.strftime("%Y-%m-%dT%H:%M:%SZ")
    zone = ZoneInfo(tz_name or "Asia/Ho_Chi_Minh")

    line = raw_line.strip("\r\n")
    if any(marker in line.upper() for marker in _BIOMETRIC_KEYWORDS):
        raise ValueError("biometric_payload_rejected")

    raw_hash = hashlib.sha256(f"{device_serial}|{line}".encode("utf-8")).hexdigest()
    safe_raw_line = line[:512]

    employee_code = ""
    ts_str = ""
    punch_state = ""
    verify_raw = ""
    transaction_id = ""

    if "=" in line and "\t" in line and line.upper().startswith(("PIN=", "USERID=", "TIME=")):
        kv = _parse_kv_line(line)
        employee_code = kv.get("PIN") or kv.get("USERID") or ""
        ts_str = kv.get("TIME") or kv.get("DATETIME") or kv.get("CHECKTIME") or ""
        punch_state = kv.get("STATUS") or kv.get("INOUTSTATE") or ""
        verify_raw = kv.get("VERIFY") or kv.get("VERIFYTYPE") or ""
        transaction_id = kv.get("LOGID") or kv.get("TRANSID") or kv.get("TRANSACTIONID") or ""
    else:
        parts = line.split("\t")
        if len(parts) < 2:
            raise ValueError("malformed_attlog_row")
        employee_code = parts[0].strip()
        ts_str = parts[1].strip()
        punch_state = parts[2].strip() if len(parts) > 2 else ""
        verify_raw = parts[3].strip() if len(parts) > 3 else ""
        for extra in parts[4:]:
            extra_s = extra.strip()
            if "=" in extra_s:
                ek, ev = extra_s.split("=", 1)
                if ek.strip().upper() in ("TX", "TXID", "LOGID", "TRANSID", "TRANSACTIONID") and ev.strip():
                    transaction_id = ev.strip()[:128]

    if not employee_code or not _CODE_RE.match(employee_code):
        raise ValueError("missing_or_invalid_employee_code")

    local_aware, utc_aware, work_date = _validate_event_time(ts_str, zone, server_now)
    event_time_device = local_aware.isoformat(timespec="seconds")
    event_time_device_utc = utc_aware.strftime("%Y-%m-%dT%H:%M:%SZ")

    event_type = PUNCH_STATE_TO_EVENT_TYPE.get(punch_state, "unknown") if punch_state != "" else "punch"
    verify_mode = VERIFY_MODE_LABELS.get(verify_raw, verify_raw or "unknown")

    dedupe_key = compute_dedupe_key(
        device_id=device_id,
        device_serial=device_serial,
        employee_code=employee_code,
        event_time_device_utc=event_time_device_utc,
        event_type=event_type,
        transaction_id=transaction_id,
        raw_payload_hash=raw_hash,
    )

    return NormalizedEvent(
        device_id=device_id,
        device_serial=device_serial,
        employee_code=employee_code,
        event_time_device=event_time_device,
        event_time_device_utc=event_time_device_utc,
        event_time_server=server_iso,
        event_type=event_type,
        punch_state=punch_state,
        verify_mode=verify_mode,
        work_date=work_date,
        raw_payload_hash=raw_hash,
        raw_line=safe_raw_line,
        transaction_id=transaction_id,
        received_at=server_iso,
        dedupe_key=dedupe_key,
    )


def parse_attlog_body(
    body_text: str,
    *,
    device_id: str,
    device_serial: str,
    tz_name: str = "Asia/Ho_Chi_Minh",
    now_utc: datetime | None = None,
) -> tuple[list[NormalizedEvent], list[dict[str, str]]]:
    """Parse full POST /iclock/cdata?table=ATTLOG body into (events, errors)."""
    events: list[NormalizedEvent] = []
    errors: list[dict[str, str]] = []
    server_now = now_utc or datetime.now(UTC)
    for idx, raw_line in enumerate((body_text or "").splitlines()):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            events.append(
                parse_attlog_line(
                    raw_line,
                    device_id=device_id,
                    device_serial=device_serial,
                    tz_name=tz_name,
                    now_utc=server_now,
                ),
            )
        except ValueError as exc:
            errors.append({"line": str(idx + 1), "error": str(exc)})
    return events, errors


# ------------------------------------------------------------------ OPTIONS / INFO / DEVICECMD parsers
def parse_options_body(body_text: str) -> dict[str, str]:
    """Parse ZKTeco table=OPTIONS or INFO key=value payload (comma, tab, or newline separated)."""
    out: dict[str, str] = {}
    for line in (body_text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Some firmwares send single-line comma-separated options: ~DeviceName=SenseFace 7B,FWVersion=...,BioPhotoFun=1
        segments = stripped.split("\t") if "\t" in stripped else stripped.split(",")
        for seg in segments:
            item = seg.strip()
            if "=" not in item:
                continue
            k, v = item.split("=", 1)
            key = k.strip()
            if not key or len(key) > 80:
                continue
            low = key.lower()
            if any(bad in low for bad in ("password", "passwd", "secret", "token", "key")):
                if low not in ("pushversion", "pushcommkey"):
                    continue
                if low == "pushcommkey":
                    continue
            out[key] = v.strip()[:256]
    return out


def parse_devicecmd_body(body_text: str) -> list[CommandAck]:
    """Parse POST /iclock/devicecmd body into structured CommandAck items.

    Handles both single-line ACKs (`ID=1001&Return=0&CMD=DATA UPDATE`) and
    multi-line `CMD=INFO` responses containing device capability key=value pairs.
    """
    acks: list[CommandAck] = []
    lines = [ln.strip() for ln in (body_text or "").splitlines() if ln.strip()]
    current_id: int | None = None
    current_ret: int = 0
    current_cmd: str = ""
    current_extra: dict[str, str] = {}

    def _flush():
        nonlocal current_id, current_ret, current_cmd, current_extra
        if current_id is not None:
            acks.append(CommandAck(cmd_id=current_id, return_code=current_ret, cmd=current_cmd, extra=dict(current_extra)))
        current_id = None
        current_ret = 0
        current_cmd = ""
        current_extra = {}

    for line in lines:
        if "ID=" in line and "Return=" in line:
            _flush()
            parts = line.split("&")
            parsed: dict[str, str] = {}
            for part in parts:
                if "=" in part:
                    pk, pv = part.split("=", 1)
                    parsed[pk.strip().upper()] = pv.strip()
            try:
                current_id = int(parsed.get("ID", ""))
            except ValueError:
                current_id = None
                continue
            try:
                current_ret = int(parsed.get("RETURN", "0"))
            except ValueError:
                current_ret = -1
            current_cmd = parsed.get("CMD", "")[:120]
            for pk, pv in parsed.items():
                if pk not in ("ID", "RETURN", "CMD"):
                    current_extra[pk] = pv[:256]
        elif current_id is not None:
            # Additional key=value lines attached to CMD=INFO or DATA QUERY responses
            extra_kv = parse_options_body(line)
            if extra_kv:
                current_extra.update(extra_kv)
            elif "=" in line:
                ek, ev = line.split("=", 1)
                current_extra[ek.strip()] = ev.strip()[:256]
            else:
                # Some firmwares emit comma-separated summary values on INFO line 2:
                # e.g. Ver 6.60...,39,0,44169,192.168.1.74,...
                current_extra.setdefault("raw_info_line", line[:512])

    _flush()
    return acks


def parse_device_data_body(table: str, body_text: str) -> list[DeviceDataRecord]:
    """Parse device read-back payloads (OPERLOG, USERINFO, BIODATA, BIOPHOTO, querydata).

    Extracts structured metadata only (PIN, counts, versions, SHA-256 hash of content).
    Never emits raw photo bytes; keeps BIODATA template only in `template_b64` field
    for controlled archive/restore workflows (never logged).
    """
    tbl = (table or "").strip().upper()
    records: list[DeviceDataRecord] = []
    for raw_line in (body_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        rec_type = "other"
        kv_part = line
        upper = line.upper()
        for prefix, rtype in (
            ("USER ", "user"),
            ("USERINFO ", "user"),
            ("BIODATA ", "biodata"),
            ("BIOPHOTO ", "biophoto"),
            ("USERPIC ", "biophoto"),
            ("FP ", "fp"),
            ("FACE ", "face"),
            ("OPLOG ", "oplog"),
        ):
            if upper.startswith(prefix):
                rec_type = rtype
                kv_part = line[len(prefix):].strip()
                break
        if rec_type == "other":
            if tbl in ("USER", "USERINFO"):
                rec_type = "user"
            elif tbl == "BIODATA":
                rec_type = "biodata"
            elif tbl in ("BIOPHOTO", "USERPIC"):
                rec_type = "biophoto"
            elif tbl == "FACE":
                rec_type = "face"
            elif tbl == "OPERLOG":
                rec_type = "oplog"

        if rec_type == "oplog":
            records.append(DeviceDataRecord(record_type="oplog"))
            continue

        # Parse tab-separated or space-separated Key=Value pairs
        kv: dict[str, str] = {}
        tokens = kv_part.split("\t") if "\t" in kv_part else kv_part.split(" ")
        for tok in tokens:
            if "=" not in tok:
                continue
            k, v = tok.split("=", 1)
            kv[k.strip().upper()] = v.strip()

        pin = kv.get("PIN") or kv.get("USERID") or ""
        if not pin:
            continue
        raw_content = kv.get("CONTENT") or kv.get("TMP") or ""
        content_sha = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()[:32] if raw_content else ""
        size_raw = kv.get("SIZE") or ""
        try:
            size_val = int(size_raw) if size_raw else len(raw_content)
        except ValueError:
            size_val = len(raw_content)

        records.append(
            DeviceDataRecord(
                record_type=rec_type,
                pin=pin[:64],
                name=(kv.get("NAME") or "")[:120],
                privilege=(kv.get("PRI") or kv.get("PRIVILEGE") or "")[:16],
                card=(kv.get("CARD") or "")[:64],
                bio_type=(kv.get("TYPE") or "")[:16],
                bio_no=(kv.get("NO") or kv.get("FID") or "")[:16],
                bio_index=(kv.get("INDEX") or "")[:16],
                valid=(kv.get("VALID") or "")[:16],
                major_ver=(kv.get("MAJORVER") or kv.get("MAJORVERSION") or "")[:16],
                minor_ver=(kv.get("MINORVER") or kv.get("MINORVERSION") or "")[:16],
                format_code=(kv.get("FORMAT") or "")[:16],
                size=max(0, size_val),
                has_content=bool(raw_content) or size_val > 0,
                content_sha256=content_sha,
                template_b64=raw_content if rec_type == "biodata" else "",
            ),
        )
    return records


# ------------------------------------------------------------------ Official ADMS command builders
def _sanitize_field(val: str, max_len: int = 128) -> str:
    return str(val or "").replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()[:max_len]


def format_device_command(cmd_id: int, command_text: str) -> str:
    """Wrap command text in ZKTeco ADMS `C:<CmdID>:<command>\\r\\n` envelope."""
    return f"C:{int(cmd_id)}:{command_text.strip()}\r\n"


def cmd_info() -> str:
    return "INFO"


def cmd_check() -> str:
    return "CHECK"


def cmd_update_userinfo(
    pin: str,
    name: str,
    *,
    privilege: int = 0,
    passwd: str = "",
    card: str = "",
    grp: str = "1",
    tz: str = "0000000100000000",
    verify: str = "-1",
) -> str:
    p = _sanitize_field(pin, 32)
    n = _sanitize_field(name, 64)
    return (
        f"DATA UPDATE USERINFO PIN={p}\tName={n}\tPri={int(privilege)}\t"
        f"Passwd={_sanitize_field(passwd, 32)}\tCard={_sanitize_field(card, 32)}\t"
        f"Grp={_sanitize_field(grp, 16)}\tTZ={_sanitize_field(tz, 32)}\tVerify={_sanitize_field(verify, 8)}"
    )


def cmd_delete_userinfo(pin: str) -> str:
    return f"DATA DELETE USERINFO PIN={_sanitize_field(pin, 32)}"


def cmd_update_biophoto(
    pin: str,
    photo_b64: str = "",
    *,
    bio_type: int = 9,
    file_name: str = "",
    format_code: int = 0,
    size_bytes: int | None = None,
    url: str = "",
    post_back_tmp: int = 1,
    dialect: str = "upper",
) -> str:
    """Build ZKTeco Visible Light `DATA UPDATE BIOPHOTO` command.

    Supports both inline Base64 (`Content=`) and short-lived internal URL (`Url=`).
    """
    p = _sanitize_field(pin, 32)
    fname = _sanitize_field(file_name or f"{p}.jpg", 64)
    clean_b64 = "".join(str(photo_b64 or "").split())
    size_val = int(size_bytes) if size_bytes is not None else len(clean_b64)
    table_kw = "biophoto" if dialect == "lower" else "BIOPHOTO"
    parts = [
        f"PIN={p}",
        f"Type={int(bio_type)}",
        f"Size={size_val}",
    ]
    if url:
        parts.append(f"Url={_sanitize_field(url, 256)}")
    else:
        parts.append(f"FileName={fname}")
        parts.append(f"Content={clean_b64}")
    parts.append(f"Format={int(format_code)}")
    parts.append(f"PostBackTmpFlag={int(post_back_tmp)}")
    return f"DATA UPDATE {table_kw} " + "\t".join(parts)


def cmd_delete_biophoto(pin: str, *, bio_type: int | None = None) -> str:
    p = _sanitize_field(pin, 32)
    if bio_type is not None:
        return f"DATA DELETE BIOPHOTO PIN={p}\tType={int(bio_type)}"
    return f"DATA DELETE BIOPHOTO PIN={p}"


def cmd_delete_biodata(pin: str, *, bio_type: int = 9) -> str:
    p = _sanitize_field(pin, 32)
    return f"DATA DELETE BIODATA Pin={p}\tType={int(bio_type)}"


def cmd_update_biodata(
    pin: str,
    tmp_b64: str,
    *,
    bio_type: int = 9,
    no: int = 0,
    index: int = 0,
    valid: int = 1,
    duress: int = 0,
    major_ver: str = "",
    minor_ver: str = "",
    format_code: str = "0",
) -> str:
    p = _sanitize_field(pin, 32)
    clean_tmp = "".join(str(tmp_b64 or "").split())
    parts = [
        f"Pin={p}",
        f"No={int(no)}",
        f"Index={int(index)}",
        f"Valid={int(valid)}",
        f"Duress={int(duress)}",
        f"Type={int(bio_type)}",
    ]
    if major_ver:
        parts.append(f"MajorVer={_sanitize_field(major_ver, 16)}")
    if minor_ver:
        parts.append(f"MinorVer={_sanitize_field(minor_ver, 16)}")
    parts.append(f"Format={_sanitize_field(format_code or '0', 16)}")
    parts.append(f"Tmp={clean_tmp}")
    return "DATA UPDATE BIODATA " + "\t".join(parts)


def cmd_query_userinfo(pin: str = "") -> str:
    p = _sanitize_field(pin, 32)
    return f"DATA QUERY USERINFO PIN={p}" if p else "DATA QUERY USERINFO"


def cmd_query_biodata(pin: str = "", *, bio_type: int = 9) -> str:
    p = _sanitize_field(pin, 32)
    if p:
        return f"DATA QUERY BIODATA Type={int(bio_type)}\tPin={p}"
    return f"DATA QUERY BIODATA Type={int(bio_type)}"


def cmd_query_biophoto(pin: str = "") -> str:
    p = _sanitize_field(pin, 32)
    return f"DATA QUERY BIOPHOTO PIN={p}" if p else "DATA QUERY BIOPHOTO"


def cmd_enroll_bio(pin: str, *, bio_type: int = 9, no: int = 0, retry: int = 3, overwrite: int = 1) -> str:
    p = _sanitize_field(pin, 32)
    return f"ENROLL_BIO TYPE={int(bio_type)}\tNO={int(no)}\tPIN={p}\tRETRY={int(retry)}\tOVERWRITE={int(overwrite)}"
