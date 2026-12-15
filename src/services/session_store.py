from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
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
    """스레드 안전한 멀티턴 세션 저장소 (인메모리 또는 SQLite 영속화 지원).

    `db_path`를 지정하면 모든 세션의 대화 이력과 환자 컨텍스트가 SQLite에 자동 저장되어
    FastAPI 서버 재시작 후에도 멀티턴 세션이 유지됩니다.
    """

    def __init__(
        self,
        max_turns_per_session: int = 30,
        db_path: str | Path | None = None,
    ) -> None:
        self._lock = Lock()
        self._sessions: dict[str, SessionRecord] = {}
        self._max_turns = max_turns_per_session
        self._db_path: Path | None = Path(db_path) if db_path else None
        self._route_counts: dict[str, int] = {}
        self._latencies_ms: list[float] = []
        self._total_requests: int = 0
        self._call_119_count: int = 0

        if self._db_path is not None:
            self._init_sqlite()
            self._load_all_from_sqlite()

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self._db_path), timeout=5.0)

    def _init_sqlite(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    patient_context_json TEXT NOT NULL,
                    turns_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _load_all_from_sqlite(self) -> None:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT session_id, created_at, updated_at, patient_context_json, turns_json FROM sessions"
            ).fetchall()
        for session_id, created_at, updated_at, ctx_json, turns_json in rows:
            try:
                ctx = json.loads(ctx_json) if ctx_json else {}
                turns = json.loads(turns_json) if turns_json else []
            except json.JSONDecodeError:
                ctx, turns = {}, []
            self._sessions[session_id] = SessionRecord(
                session_id=session_id,
                created_at=created_at,
                updated_at=updated_at,
                patient_context=ctx if isinstance(ctx, dict) else {},
                turns=turns if isinstance(turns, list) else [],
            )

    def _persist_record(self, rec: SessionRecord) -> None:
        if self._db_path is None:
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, created_at, updated_at, patient_context_json, turns_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    patient_context_json = excluded.patient_context_json,
                    turns_json = excluded.turns_json
                """,
                (
                    rec.session_id,
                    rec.created_at,
                    rec.updated_at,
                    json.dumps(rec.patient_context, ensure_ascii=False),
                    json.dumps(rec.turns, ensure_ascii=False),
                ),
            )
            conn.commit()

    def _delete_record(self, session_id: str) -> None:
        if self._db_path is None:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            conn.commit()

    @property
    def persistence_mode(self) -> str:
        return "sqlite" if self._db_path is not None else "memory"

    def get_or_create(self, session_id: str) -> SessionRecord:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                rec = SessionRecord(session_id=session_id)
                self._sessions[session_id] = rec
                self._persist_record(rec)
            return rec

    def get(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            return self._sessions.get(session_id)

    def delete(self, session_id: str) -> bool:
        with self._lock:
            existed = self._sessions.pop(session_id, None) is not None
            if existed:
                self._delete_record(session_id)
            return existed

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
            self._persist_record(rec)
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
            self._persist_record(rec)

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
                "persistence_mode": self.persistence_mode,
                "total_requests": self._total_requests,
                "call_119_count": self._call_119_count,
                "route_counts": dict(self._route_counts),
                "avg_latency_ms": avg_ms,
            }


_DEFAULT_STORE: SessionStore | None = None
_DEFAULT_STORE_LOCK = Lock()


def get_session_store() -> SessionStore:
    """프로세스 공용 기본 SessionStore 싱글톤을 반환합니다."""
    global _DEFAULT_STORE
    with _DEFAULT_STORE_LOCK:
        if _DEFAULT_STORE is None:
            _DEFAULT_STORE = SessionStore()
        return _DEFAULT_STORE
