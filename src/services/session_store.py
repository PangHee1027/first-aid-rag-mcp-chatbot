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
        self._media_usage: list[dict[str, Any]] = []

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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS media_usage_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    model TEXT NOT NULL,
                    units REAL NOT NULL,
                    usd_cost REAL NOT NULL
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
        with self._connect() as conn:
            u_rows = conn.execute(
                "SELECT created_at, event_type, model, units, usd_cost FROM media_usage_events ORDER BY id ASC"
            ).fetchall()
        for created_at, event_type, model, units, usd_cost in u_rows:
            self._media_usage.append(
                {
                    "created_at": created_at,
                    "event_type": event_type,
                    "model": model,
                    "units": float(units),
                    "usd_cost": float(usd_cost),
                }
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
        red_flags: list[str] | None = None,
        detected_situations: list[str] | None = None,
        trace_steps: list[str] | None = None,
        citations_count: int | None = None,
        is_refused: bool | None = None,
    ) -> SessionRecord:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                rec = SessionRecord(session_id=session_id)
                self._sessions[session_id] = rec

            rec.turns.append({"role": "user", "content": question, "timestamp": now})
            assistant_turn: dict[str, Any] = {
                "role": "assistant",
                "content": answer,
                "timestamp": now,
                "route_taken": route_taken,
                "emergency_level": emergency_level,
                "call_119": call_119,
                "latency_ms": latency_ms,
            }
            if red_flags is not None:
                assistant_turn["red_flags"] = list(red_flags)
            if detected_situations is not None:
                assistant_turn["detected_situations"] = list(detected_situations)
            if trace_steps is not None:
                assistant_turn["trace_steps"] = list(trace_steps)
            if citations_count is not None:
                assistant_turn["citations_count"] = int(citations_count)
            if is_refused is not None:
                assistant_turn["is_refused"] = bool(is_refused)
            rec.turns.append(assistant_turn)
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

    def get_chat_history(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec is None:
                return []
            history: list[dict[str, Any]] = []
            for t in rec.turns:
                item: dict[str, Any] = {
                    "role": str(t.get("role", "user")),
                    "content": str(t.get("content", "")),
                }
                if t.get("route_taken"):
                    item["route_taken"] = str(t["route_taken"])
                if t.get("emergency_level"):
                    item["emergency_level"] = str(t["emergency_level"])
                if "call_119" in t:
                    item["call_119"] = bool(t["call_119"])
                if isinstance(t.get("detected_situations"), list):
                    item["detected_situations"] = [str(s) for s in t["detected_situations"]]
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

    def list_sessions(
        self,
        *,
        filter_mode: str = "all",
        limit: int = 50,
        slow_threshold_ms: float = 4000.0,
    ) -> list[dict[str, Any]]:
        """관리자 콘솔용으로 영속화된 세션 목록과 이상치 플래그를 최신순 반환합니다."""
        mode = (filter_mode or "all").strip().lower()
        with self._lock:
            records = sorted(
                self._sessions.values(),
                key=lambda r: r.updated_at,
                reverse=True,
            )
            results: list[dict[str, Any]] = []
            for rec in records:
                assistant_turns = [t for t in rec.turns if t.get("role") == "assistant"]
                user_turns = [t for t in rec.turns if t.get("role") == "user"]
                routes = [str(t.get("route_taken") or "unknown") for t in assistant_turns]
                has_refuse = any(r == "refuse" for r in routes)
                has_119 = any(bool(t.get("call_119")) for t in assistant_turns)
                latencies = [
                    float(t["latency_ms"])
                    for t in assistant_turns
                    if isinstance(t.get("latency_ms"), (int, float))
                ]
                max_latency = round(max(latencies), 1) if latencies else None
                has_slow = any(ms >= slow_threshold_ms for ms in latencies)

                if mode == "refuse" and not has_refuse:
                    continue
                if mode == "119" and not has_119:
                    continue
                if mode == "slow" and not has_slow:
                    continue

                results.append(
                    {
                        "session_id": rec.session_id,
                        "created_at": rec.created_at,
                        "updated_at": rec.updated_at,
                        "patient_context": dict(rec.patient_context),
                        "turn_pairs": len(assistant_turns),
                        "total_messages": len(rec.turns),
                        "has_refuse": has_refuse,
                        "has_119": has_119,
                        "has_slow": has_slow,
                        "last_route": routes[-1] if routes else None,
                        "last_user_message": str(user_turns[-1].get("content", ""))[:120]
                        if user_turns
                        else "",
                        "max_latency_ms": max_latency,
                        "turns": [dict(t) for t in rec.turns],
                    }
                )
                if len(results) >= limit:
                    break
            return results

    def get_aggregated_stats(self) -> dict[str, Any]:
        """영속화된 전체 SQLite 세션 이력을 기준으로 누적 운영 지표를 집계합니다."""
        with self._lock:
            total_sessions = len(self._sessions)
            total_turns = 0
            call_119_turns = 0
            refuse_turns = 0
            route_counts: dict[str, int] = {}
            latencies: list[float] = []

            for rec in self._sessions.values():
                for t in rec.turns:
                    if t.get("role") != "assistant":
                        continue
                    total_turns += 1
                    route = str(t.get("route_taken") or "unknown")
                    route_counts[route] = route_counts.get(route, 0) + 1
                    if route == "refuse":
                        refuse_turns += 1
                    if bool(t.get("call_119")):
                        call_119_turns += 1
                    if isinstance(t.get("latency_ms"), (int, float)):
                        latencies.append(float(t["latency_ms"]))

            avg_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
            refuse_rate = round((refuse_turns / total_turns) * 100.0, 1) if total_turns else 0.0
            call_119_rate = round((call_119_turns / total_turns) * 100.0, 1) if total_turns else 0.0
            return {
                "total_sessions": total_sessions,
                "total_assistant_turns": total_turns,
                "call_119_turns": call_119_turns,
                "call_119_rate_pct": call_119_rate,
                "refuse_turns": refuse_turns,
                "refuse_rate_pct": refuse_rate,
                "route_counts": route_counts,
                "avg_latency_ms": avg_ms,
                "persistence_mode": self.persistence_mode,
                "db_path": str(self._db_path) if self._db_path else None,
            }

    def record_media_usage(
        self,
        *,
        event_type: str,
        model: str,
        units: float,
        usd_cost: float,
    ) -> None:
        """사진 Visual Triage(`vision`) 또는 음성 STT(`voice_stt`) 호출 비용을 기록합니다(원본 파일 미저장)."""
        now = datetime.now(timezone.utc).isoformat()
        event = {
            "created_at": now,
            "event_type": event_type,
            "model": model,
            "units": float(units),
            "usd_cost": float(usd_cost),
        }
        with self._lock:
            self._media_usage.append(event)
            if self._db_path is not None:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT INTO media_usage_events (created_at, event_type, model, units, usd_cost)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (now, event_type, model, float(units), float(usd_cost)),
                    )
                    conn.commit()

    def get_estimated_cost_summary(self, *, exchange_rate_krw: float = 1450.0) -> dict[str, Any]:
        """누적 RAG 턴 + 사진 Visual Triage + 음성 STT 추정 API 비용(USD/KRW)을 집계합니다."""
        # gpt-6-luna ($0.10/1M in, $0.50/1M out) + text-embedding-3-large ($0.13/1M) 기준
        rag_unit_usd = 0.00052  # 평균 ~0.75원/턴
        refuse_unit_usd = 0.00018  # 임베딩 + llm_guard (~0.26원/턴)

        with self._lock:
            rag_turns = 0
            refuse_turns = 0
            zero_cost_turns = 0
            for rec in self._sessions.values():
                for t in rec.turns:
                    if t.get("role") != "assistant":
                        continue
                    route = str(t.get("route_taken") or "")
                    if route == "rag":
                        rag_turns += 1
                    elif route == "refuse":
                        refuse_turns += 1
                    else:
                        zero_cost_turns += 1

            vision_calls = 0
            vision_usd = 0.0
            voice_calls = 0
            voice_seconds = 0.0
            voice_usd = 0.0

            for ev in self._media_usage:
                et = str(ev.get("event_type") or "")
                if et == "vision":
                    vision_calls += 1
                    vision_usd += float(ev.get("usd_cost") or 0.0)
                elif et == "voice_stt":
                    voice_calls += 1
                    voice_seconds += float(ev.get("units") or 0.0)
                    voice_usd += float(ev.get("usd_cost") or 0.0)

        rag_usd = (rag_turns * rag_unit_usd) + (refuse_turns * refuse_unit_usd)
        total_usd = rag_usd + vision_usd + voice_usd
        total_krw = total_usd * exchange_rate_krw
        total_turns = rag_turns + refuse_turns + zero_cost_turns
        avg_per_turn_krw = (total_krw / total_turns) if total_turns else 0.0

        return {
            "exchange_rate_krw": exchange_rate_krw,
            "total_usd": round(total_usd, 6),
            "total_krw": round(total_krw, 1),
            "avg_per_turn_krw": round(avg_per_turn_krw, 2),
            "breakdown": {
                "rag_turns": rag_turns + refuse_turns,
                "rag_usd": round(rag_usd, 6),
                "rag_krw": round(rag_usd * exchange_rate_krw, 1),
                "vision_calls": vision_calls,
                "vision_usd": round(vision_usd, 6),
                "vision_krw": round(vision_usd * exchange_rate_krw, 1),
                "voice_calls": voice_calls,
                "voice_seconds": round(voice_seconds, 1),
                "voice_usd": round(voice_usd, 6),
                "voice_krw": round(voice_usd * exchange_rate_krw, 1),
                "zero_cost_turns": zero_cost_turns,
            },
            "unit_rates": {
                "voice_per_sec_krw": 0.07,
                "vision_per_photo_krw": 0.35,
                "rag_per_turn_krw": 0.75,
                "tts_and_public_api_krw": 0.0,
            },
        }

    def clear_all(self) -> int:
        """저장된 모든 세션을 초기화하고 삭제된 세션 건수를 반환합니다."""
        with self._lock:
            count = len(self._sessions)
            self._sessions.clear()
            if self._db_path is not None:
                with self._connect() as conn:
                    conn.execute("DELETE FROM sessions")
                    conn.commit()
            return count


_DEFAULT_STORE: SessionStore | None = None
_DEFAULT_STORE_LOCK = Lock()


def get_session_store() -> SessionStore:
    """프로세스 공용 기본 SessionStore 싱글톤을 반환합니다."""
    global _DEFAULT_STORE
    with _DEFAULT_STORE_LOCK:
        if _DEFAULT_STORE is None:
            _DEFAULT_STORE = SessionStore()
        return _DEFAULT_STORE
