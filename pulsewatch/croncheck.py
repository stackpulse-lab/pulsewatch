"""Zero-login Cron and systemd OnCalendar + DST trap checker using cronpulse."""

from __future__ import annotations

import dataclasses
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_LOCAL_CRONPULSE = Path("/opt/auto_biz/repos/cronpulse/src")
if _LOCAL_CRONPULSE.is_dir() and str(_LOCAL_CRONPULSE) not in sys.path:
    sys.path.insert(0, str(_LOCAL_CRONPULSE))

try:
    from cronpulse import CalendarError, CronError, UnsupportedQuartzError, parse, parse_calendar
    CRONPULSE_AVAILABLE = True
except Exception:  # pragma: no cover
    CRONPULSE_AVAILABLE = False


def _serialize_scan(scan_res: Any) -> Dict[str, Any]:
    runs = [dt.isoformat() if isinstance(dt, datetime) else str(dt) for dt in (getattr(scan_res, "runs", []) or [])]
    dst_warnings: List[str] = []
    if dataclasses.is_dataclass(scan_res):
        for field in dataclasses.fields(scan_res):
            if field.name == "runs":
                continue
            val = getattr(scan_res, field.name, None)
            if isinstance(val, (list, tuple)) and val:
                for item in val[:10]:
                    dst_warnings.append(f"{field.name}: {item.isoformat() if isinstance(item, datetime) else item}")
    return {"runs": runs, "dst_warnings": dst_warnings}


def evaluate_schedule(expr: str, kind: str = "cron", tz_name: str = "Asia/Shanghai", count: int = 5) -> Dict[str, Any]:
    expr = (expr or "").strip()
    kind = (kind or "cron").strip().lower()
    tz_name = (tz_name or "Asia/Shanghai").strip()
    try:
        count = max(1, min(10, int(count or 5)))
    except (TypeError, ValueError):
        count = 5

    if not expr or len(expr) > 128:
        return {"ok": False, "error": "Expression must be 1-128 characters."}
    if kind not in ("cron", "systemd"):
        return {"ok": False, "error": "kind must be cron or systemd."}
    if not CRONPULSE_AVAILABLE:
        return {"ok": False, "error": "cronpulse engine unavailable on host."}
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return {"ok": False, "error": f"Unknown IANA timezone: {tz_name}"}

    now_dt = datetime.now(tz)
    if kind == "cron":
        try:
            sched = parse(expr)
        except UnsupportedQuartzError as exc:
            return {"ok": False, "error": str(exc), "error_kind": "quartz_unsupported"}
        except CronError as exc:
            return {"ok": False, "error": str(exc), "error_kind": "syntax"}
        ser = _serialize_scan(sched.scan(after=now_dt, count=count))
        fires = len(ser["runs"]) > 0
        return {
            "ok": True, "kind": "cron", "expr": expr, "timezone": tz_name,
            "explanation": sched.describe(), "fires": fires,
            "check_note": "" if fires else "Never fires within the next 8 years (e.g. Feb 30).",
            "runs": ser["runs"], "dst_warnings": ser["dst_warnings"],
        }

    try:
        cal = parse_calendar(expr)
    except (CalendarError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "error_kind": "systemd_syntax"}
    ser = _serialize_scan(cal.scan(after=now_dt, count=count))
    fires = len(ser["runs"]) > 0
    return {
        "ok": True, "kind": "systemd", "expr": expr, "timezone": tz_name,
        "explanation": f"systemd OnCalendar: {expr}", "fires": fires,
        "check_note": "" if fires else "Never fires within the next 8 years.",
        "runs": ser["runs"], "dst_warnings": ser["dst_warnings"],
    }
