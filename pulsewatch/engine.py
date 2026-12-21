"""Heartbeat state machine: ping -> late -> down -> recovered.

Anti-duplicate rule: a monitor enters ``alerted`` once when it crosses
``period + grace`` without a ping, and stays there until a ping arrives.
Repeated checks never emit a second down alert; a ping while ``alerted``
emits exactly one recovery alert.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import db
from .db import MonitorPaused, NotFoundError, Store, ValidationError

MIN_PERIOD_SECONDS = 60
MAX_PERIOD_SECONDS = 86400
MAX_GRACE_SECONDS = 86400
MAX_NAME_LENGTH = 64


def iso(ts: Optional[int]) -> str:
    if ts is None:
        return "-"
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class AlertEvent:
    kind: str  # "down" | "recovered"
    monitor_id: int
    user_id: int
    name: str
    token: str
    ts: int
    period_seconds: int
    grace_seconds: int
    last_ping_ts: Optional[int] = None
    down_since_ts: Optional[int] = None
    project_name: Optional[str] = None
    base_url: Optional[str] = None
    reference_ts: Optional[int] = None

    def ping_url(self) -> Optional[str]:
        if not self.base_url:
            return None
        return f"{self.base_url.rstrip('/')}/ping/{self.token}"

    def subject(self) -> str:
        label = "心跳丢失" if self.kind == "down" else "心跳恢复"
        return f"[PulseWatch] {label}: {self.name}"

    def render_text(self) -> str:
        url = self.ping_url()
        where = f"项目 {self.project_name} / " if self.project_name else ""
        if self.kind == "down":
            last = iso(self.last_ping_ts) if self.last_ping_ts else "从未上报"
            lines = [
                f"🔴 心跳丢失：{where}{self.name}",
                f"阈值：{self.period_seconds}s 周期 + {self.grace_seconds}s 宽限",
                f"最后上报：{last}",
                f"已持续：{max(0, (self.ts - (self.reference_ts or self.last_ping_ts or self.ts)) // 60)} 分钟",
            ]
            if url:
                lines.append(f"上报地址：{url}")
            lines.append("恢复后会自动发送恢复通知。")
            return "\n".join(lines)
        downtime = None
        if self.down_since_ts:
            downtime = max(0, (self.ts - self.down_since_ts) // 60)
        lines = [
            f"🟢 心跳恢复：{where}{self.name}",
            f"恢复时间：{iso(self.ts)}",
        ]
        if downtime is not None:
            lines.append(f"停机时长：约 {downtime} 分钟")
        if url:
            lines.append(f"上报地址：{url}")
        return "\n".join(lines)


class HeartbeatEngine:
    def __init__(
        self,
        store: Store,
        base_url: Optional[str] = None,
        clock: Callable[[], float] = time.time,
    ):
        self.store = store
        self.base_url = base_url
        self.clock = clock

    # -- helpers -------------------------------------------------------
    def now(self, explicit: Optional[int] = None) -> int:
        return int(explicit if explicit is not None else self.clock())

    @staticmethod
    def _reference_ts(monitor: Dict[str, Any]) -> int:
        """Baseline for timeout math: the latest of creation, ping, or resume.

        ``resumed_ts`` is set when a paused monitor is resumed and cleared by
        the next ping, so resuming restarts the clock without losing history.
        """
        refs = [int(monitor.get("created_ts") or 0)]
        if monitor.get("last_ping_ts") is not None:
            refs.append(int(monitor["last_ping_ts"]))
        if monitor.get("resumed_ts") is not None:
            refs.append(int(monitor["resumed_ts"]))
        return max(refs)

    def _is_fresh(self, monitor: Dict[str, Any]) -> bool:
        return monitor.get("resumed_ts") is not None or monitor.get("last_ping_ts") is None

    def _validate_name(self, name: str) -> str:
        name = (name or "").strip()
        if not name or len(name) > MAX_NAME_LENGTH:
            raise ValidationError(f"monitor name must be 1-{MAX_NAME_LENGTH} characters")
        return name

    @staticmethod
    def _validate_timing(period_seconds: int, grace_seconds: int) -> None:
        if not isinstance(period_seconds, int) or not (
            MIN_PERIOD_SECONDS <= period_seconds <= MAX_PERIOD_SECONDS
        ):
            raise ValidationError(
                f"period_seconds must be {MIN_PERIOD_SECONDS}-{MAX_PERIOD_SECONDS}"
            )
        if not isinstance(grace_seconds, int) or not (0 <= grace_seconds <= MAX_GRACE_SECONDS):
            raise ValidationError(f"grace_seconds must be 0-{MAX_GRACE_SECONDS}")

    def user_limit(self, user_id: int, now: Optional[int] = None) -> Dict[str, Any]:
        user = self.store.get_user(user_id)
        return {
            "plan": db.effective_plan(user, self.now(now)),
            "limit": db.monitor_limit(user, self.now(now)),
            "used": self.store.count_monitors(user_id),
        }

    # -- commands ------------------------------------------------------
    def create_monitor(
        self,
        user_id: int,
        name: str,
        period_seconds: int = 300,
        grace_seconds: int = 60,
        project_id: Optional[int] = None,
        now: Optional[int] = None,
    ) -> Dict[str, Any]:
        name = self._validate_name(name)
        self._validate_timing(period_seconds, grace_seconds)
        monitor = self.store.create_monitor(
            user_id,
            name,
            period_seconds,
            grace_seconds,
            project_id=project_id,
            now=self.now(now),
        )
        return monitor

    def ping(
        self,
        token: str,
        source_ip: Optional[str] = None,
        user_agent: Optional[str] = None,
        now: Optional[int] = None,
        status_code: int = 200,
    ) -> Dict[str, Any]:
        ts = self.now(now)
        monitor = self.store.get_monitor_by_token(token)
        if monitor is None:
            raise NotFoundError("unknown monitor token")
        if monitor["paused"]:
            raise MonitorPaused("monitor is paused")

        recovered = monitor["alert_state"] == "alerted"
        down_since = monitor["down_since_ts"]
        self.store.record_ping(monitor["id"], ts, source_ip, user_agent, status_code)
        self.store.update_monitor(
            monitor["id"],
            status="up",
            alert_state="ok",
            last_ping_ts=ts,
            down_since_ts=None,
            resumed_ts=None,
            last_alert_ts=ts if recovered else monitor["last_alert_ts"],
        )

        event = None
        if recovered:
            event = AlertEvent(
                kind="recovered",
                monitor_id=monitor["id"],
                user_id=monitor["user_id"],
                name=monitor["name"],
                token=monitor["token"],
                ts=ts,
                period_seconds=monitor["period_seconds"],
                grace_seconds=monitor["grace_seconds"],
                last_ping_ts=ts,
                down_since_ts=down_since,
                project_name=monitor.get("project_name"),
                base_url=self.base_url,
            )
        return {
            "monitor": self.store.get_monitor(monitor["id"]),
            "recovered": recovered,
            "event": event,
        }

    def check(self, now: Optional[int] = None) -> List[AlertEvent]:
        """Evaluate every active monitor and return newly raised alerts."""
        ts = self.now(now)
        events: List[AlertEvent] = []
        for monitor in self.store.list_active_monitors():
            reference = self._reference_ts(monitor)
            late_at = reference + monitor["period_seconds"]
            down_at = late_at + monitor["grace_seconds"]

            if ts > down_at:
                if monitor["alert_state"] != "alerted":
                    down_since = monitor["down_since_ts"] or ts
                    self.store.update_monitor(
                        monitor["id"],
                        status="down",
                        alert_state="alerted",
                        down_since_ts=down_since,
                        last_alert_ts=ts,
                    )
                    events.append(
                        AlertEvent(
                            kind="down",
                            monitor_id=monitor["id"],
                            user_id=monitor["user_id"],
                            name=monitor["name"],
                            token=monitor["token"],
                            ts=ts,
                            period_seconds=monitor["period_seconds"],
                            grace_seconds=monitor["grace_seconds"],
                            last_ping_ts=monitor["last_ping_ts"],
                            down_since_ts=down_since,
                            project_name=monitor.get("project_name"),
                            base_url=self.base_url,
                            reference_ts=reference,
                        )
                    )
                elif monitor["status"] != "down":
                    self.store.update_monitor(monitor["id"], status="down")
            elif ts > late_at:
                if monitor["status"] != "late":
                    self.store.update_monitor(monitor["id"], status="late")
            else:
                wanted = "new" if self._is_fresh(monitor) else "up"
                if monitor["status"] != wanted:
                    self.store.update_monitor(monitor["id"], status=wanted)
        return events

    def pause(
        self, monitor_id: int, paused: bool = True, now: Optional[int] = None
    ) -> Dict[str, Any]:
        return self.store.pause_monitor(monitor_id, paused=paused, now=self.now(now))

    def dashboard(self, user_id: int, now: Optional[int] = None) -> Dict[str, Any]:
        """Read-only view for the console (no writes, safe to render)."""
        ts = self.now(now)
        quota = self.user_limit(user_id, now=ts)
        monitors = []
        for monitor in self.store.list_monitors(user_id):
            reference = self._reference_ts(monitor)
            deadline = reference + monitor["period_seconds"] + monitor["grace_seconds"]
            if monitor["paused"]:
                state = "paused"
            elif monitor["alert_state"] == "alerted" or ts > deadline:
                state = "down"
            elif ts > reference + monitor["period_seconds"]:
                state = "late"
            elif self._is_fresh(monitor):
                state = "new"
            else:
                state = "up"
            item = dict(monitor)
            item["state"] = state
            item["seconds_since_ping"] = None if monitor["last_ping_ts"] is None else ts - monitor["last_ping_ts"]
            item["next_deadline_ts"] = deadline
            monitors.append(item)
        user = self.store.get_user(user_id)
        return {"plan": quota["plan"], "limit": quota["limit"], "used": quota["used"],
                "expires_ts": user.get("license_expires_ts"), "monitors": monitors}
