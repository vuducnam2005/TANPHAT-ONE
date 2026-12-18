"""ZKTeco iClock / ADMS PUSH HTTP protocol parser and response builder.

Verified live on PAC-PC against ZKTeco SenseFace 7B (SN 8116244400150, IP 192.168.1.74,
User-Agent: iClock Proxy/1.09) and standard ZKTeco ADMS PUSH specification:
- GET  /iclock/cdata       : device handshake and option pull
- POST /iclock/cdata       : table=ATTLOG attendance events (tab-separated lines)
- GET  /iclock/getrequest  : device heartbeat & command poll (verified live every 2s)
- POST /iclock/devicecmd   : command execution ACK

Biometric templates and face photos (ATTPHOTO, BIODATA, USERPIC, BIOPHOTO) are
intentionally never requested and never stored.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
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

_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}$")
_CODE_RE = re.compile(r"^[^\s]{1,64}$")
_BIOMETRIC_KEYWORDS = ("BIOPHOTO", "USERPIC", "TMP=", "FACE", "FP ", "PHOTO=")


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

    ATTPHOTOStamp=None and TransFlag=TransData AttLog explicitly disable face photo
    and biometric template uploads while enabling realtime ATTLOG push.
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
    """Parse one tab-separated ZKTeco ATTLOG row into a NormalizedEvent.

    Supported formats:
    1. Standard ZKTeco ATTLOG TSV:
       PIN\\tYYYY-MM-DD HH:MM:SS\\tStatus\\tVerify[\\tWorkCode\\tReserved1\\tReserved2\\tMaskFlag\\tTemp\\tTransactionID]
    2. Key=Value TSV variant:
       PIN=60\\tTime=2026-12-18 08:30:12\\tStatus=0\\tVerify=15[\\tLogID=...]
    """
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
        # Optional extended transaction id if firmware appends e.g. TX=<id> or non-zero 10th col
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
