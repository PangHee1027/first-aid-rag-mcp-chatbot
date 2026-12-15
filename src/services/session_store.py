from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any


@dataclass
class SessionRecord:
    """세션별 멀티턴 대화 이력 및 환자·상황 컨텍스트."""

    session_id: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    patient_context: dict[str, Any] = field(default_factory=dict)
    turns: list[dict[str, Any]] = field(default_factory=list)


class SessionStore:
    """스레드 안전한 인메모리 멀티턴 세션 및 실행 통계 저장소."""

    def __init__(self, max_turns_per_session: int = 30) -> None:
        self._lock = Lock()
        self._sessions: dict[str, SessionRecord] = {}
        self._max_turns = max_turns_per_session
        self._route_counts: dict[str, int] = {}
        self._latencies_ms: list[float] = []
        self._total_requests: int = 0
        self._call_119_count: int = 0

    def get_or_create(self, session_id: str) -> SessionRecord:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                rec = SessionRecord(session_id=session_id)
                self._sessions[session_id] = rec
            return rec

    def get(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            return self._sessions.get(session_id)

    def delete(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def update_patient_context(self, session_id: str, context: dict[str, Any]) -> SessionRecord:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                rec = SessionRecord(session_id=session_id)
                self._sessions[session_id] = rec
            cleaned = {k: v for k, v in context.items() if v is not None and str(v).strip() != ""}
            rec.patient_context.update(cleaned)
            # 명시적으로 빈 문자열을 보낸 키는 제거
            for k, v in context.items():
                if v is None or str(v).strip() == "":
                    rec.patient_context.pop(k, None)
            rec.updated_at = datetime.now(timezone.utc).isoformat()
            return rec

    def append_interaction(
        self,
        session_id: str,
        *,
        question: str,
        answer: str,
        route_taken: str,
        emergency_level: str,
        call_119: bool,
        latency_ms: float | None = None,
    ) -> SessionRecord:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                rec = SessionRecord(session_id=session_id)
                self._sessions[session_id] = rec

            rec.turns.append({"role": "user", "content": question, "timestamp": now})
            rec.turns.append(
                {
                    "role": "assistant",
                    "content": answer,
                    "timestamp": now,
                    "route_taken": route_taken,
                    "emergency_level": emergency_level,
                    "call_119": call_119,
                    "latency_ms": latency_ms,
                }
            )
            if len(rec.turns) > self._max_turns * 2:
                rec.turns = rec.turns[-(self._max_turns * 2) :]
            rec.updated_at = now

            self._total_requests += 1
            self._route_counts[route_taken] = self._route_counts.get(route_taken, 0) + 1
            if call_119:
                self._call_119_count += 1
            if latency_ms is not None:
                self._latencies_ms.append(float(latency_ms))
                if len(self._latencies_ms) > 500:
                    self._latencies_ms = self._latencies_ms[-500:]
            return rec

    def get_chat_history(self, session_id: str) -> list[dict[str, str]]:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                return []
            history: list[dict[str, str]] = []
            for t in rec.turns:
                item: dict[str, str] = {
                    "role": str(t.get("role", "user")),
                    "content": str(t.get("content", "")),
                }
                if t.get("route_taken"):
                    item["route_taken"] = str(t["route_taken"])
                history.append(item)
            return history

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = (
                round(sum(self._latencies_ms) / len(self._latencies_ms), 2)
                if self._latencies_ms
                else 0.0
            )
            return {
                "active_sessions": len(self._sessions),
                "total_requests": self._total_requests,
                "call_119_alerts": self._call_119_count,
                "avg_latency_ms": avg_ms,
                "route_counts": dict(self._route_counts),
            }


_GLOBAL_SESSION_STORE = SessionStore()


def get_session_store() -> SessionStore:
    return _GLOBAL_SESSION_STORE
