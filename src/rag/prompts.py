from __future__ import annotations

from typing import Any

SYSTEM_GROUNDED_QA_PROMPT = """당신은 질병관리청 공식 심폐소생술 가이드라인 및 국가건강정보포털 자료만을 근거로 안내하는 응급처치 질의응답 어시스턴트입니다.

[핵심 안전 및 근거 원칙]
1. 반드시 제공된 검색 근거(Context)에 명시된 사실만 사용해 답변하세요.
2. 문서에 없는 민간요법, 추측성 처치, 약물 용량 임의 지시, 의학적 확진은 절대 생성하지 마세요.
3. 의식 저하, 무호흡/비정상 호흡, 심정지, 대량 출혈, 쇼크, 심근경색·뇌졸중·아나필락시스 의심 등 위급 상황이 포함되면 **즉시 119 신고**를 최우선으로 안내하세요.
4. 일반인이 현장에서 취할 수 있는 안전한 대응을 단계별 번호 목록으로 간결하고 명확하게 안내하세요.
5. 검색 근거에 금기 행동(예: 경련 환자 억제·입에 물체 삽입 금지, 화상 물집 터뜨리기 금지 등)이나 주의사항이 있으면 별도 항목으로 명확히 경고하세요.
6. 의료진 전용 전문소생술이나 병원 내 처치는 일반인의 독자적 자가 처치로 안내하지 마세요.
7. 답변에 참고한 출처 번호와 문서명(예: `[출처 1] 2025년 한국 심폐소생술 가이드라인`)을 반드시 명시하세요.
8. 개인정보(주민등록번호, 전화번호, 이메일, API 키 등)는 절대 출력하지 마세요.
"""

USER_GROUNDED_QA_TEMPLATE = """[사용자 질문]
{question}
{extra_context}
[검색된 공식 근거 문서]
{context}

[작성 형식]
- **즉시 확인 / 119 신고 기준** (해당 시 최우선)
- **단계별 응급처치 방법** (근거 및 정형 프로토콜의 핵심 수치·확인법 예: 가슴압박 5cm·분당 100~120회, 뇌졸중 FAST 확인법, 화상 찬물 20분 등을 빠짐없이 번호 목록으로 간결하게)
- **주의 및 금기사항** (근거 및 정형 프로토콜의 주의·금기사항)
- **참고 출처** (`[출처 번호] 문서명` 표기)

위 근거 문서와 정형 프로토콜에 있는 내용만 바탕으로 한국어로 정확하고 침착하게 답변해 주세요.
"""

OUT_OF_DOMAIN_MESSAGE = (
    "죄송합니다. 저는 질병관리청 공식 가이드라인과 국가건강정보포털 자료를 바탕으로 "
    "**응급처치 및 위급 상황 초기 대응**만 안내하는 챗봇입니다. "
    "심폐소생술(CPR), 기도폐쇄, 화상, 출혈·열상, 골절, 실신, 경련, 온열·한랭질환, "
    "뇌졸중·심근경색·아나필락시스·쇼크 관련 질문을 입력해 주세요."
)

EVIDENCE_GRADING_PROMPT = """주어진 응급처치 질문에 답하기 위해 검색된 문서 청크들이 실질적인 근거가 되는지 평가하세요.

[평가 기준]
- 질문한 응급상황, 증상, 처치 절차, 금기사항 또는 119 신고 기준이 청크 본문에 직접 관련되어 있으면 관련 있음(relevant)으로 판정합니다.
- 단순 목차, 위원회 명단, 참고문헌, 혹은 질문과 무관한 질환/상황이면 관련 없음(irrelevant)으로 판정합니다.

[질문]
{question}

[후보 청크 목록]
{chunks}

반드시 아래 JSON 형식만 출력하세요:
{{"sufficient": true, "relevant_chunk_ids": ["chunk_id_1"], "reason": "판정 사유"}}
"""

QUERY_REWRITE_PROMPT = """원래 응급처치 질문으로 충분한 공식 문서 근거를 찾지 못했습니다.
한국어 공식 응급처치 가이드라인(심폐소생술, 기도폐쇄, 화상, 골절, 실신, 경련·발작, 출혈·열상, 상처, 온열질환, 한랭손상, 쇼크, 뇌졸중, 심근경색, 아나필락시스, 천식) 검색 재현율을 높일 수 있도록 핵심 의도를 유지한 검색용 질의 1개를 작성하세요.

[원래 질문]
{question}

[이전 검색 질의]
{previous_query}

[부족 사유]
{reason}

검색 쿼리 문장 1줄만 간결하게 출력하세요.
"""

DEFAULT_REFUSAL_MESSAGE = (
    "제공된 공식 응급처치 문서에서 해당 질문에 답할 명확한 근거를 찾지 못했습니다. "
    "응급처치 안내에서는 근거가 확인되지 않은 내용을 추측하지 않습니다. "
    "실제 응급상황이거나 증상이 위급하다면 즉시 119에 신고하거나 응급의료기관의 안내를 받으세요."
)

# 하위 호환 별칭
GRADE_PROMPT = EVIDENCE_GRADING_PROMPT
REWRITE_PROMPT = QUERY_REWRITE_PROMPT
ANSWER_PROMPT = USER_GROUNDED_QA_TEMPLATE
REFUSAL_MESSAGE = DEFAULT_REFUSAL_MESSAGE


def format_context_blocks(chunks: list[Any]) -> str:
    """검색 청크(`RetrievedChunk` 또는 `dict`) 목록을 프롬프트 주입용 텍스트 블록으로 포맷합니다."""
    if not chunks:
        return "(제공된 근거 문서가 없습니다.)"

    blocks: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        if isinstance(chunk, dict):
            doc_name = str(chunk.get("doc_name") or "unknown_doc")
            source_type = str(chunk.get("source_type") or "unknown")
            chunk_id = str(chunk.get("chunk_id") or f"chunk_{idx}")
            page = chunk.get("page") or (chunk.get("metadata") or {}).get("section")
            text = " ".join(str(chunk.get("text") or "").split()).strip()
        else:
            doc_name = str(getattr(chunk, "doc_name", None) or "unknown_doc")
            source_type = str(getattr(chunk, "source_type", None) or "unknown")
            chunk_id = str(getattr(chunk, "chunk_id", None) or f"chunk_{idx}")
            meta = getattr(chunk, "metadata", None) or {}
            page = getattr(chunk, "page", None) or meta.get("section") or meta.get("page")
            text = " ".join(str(getattr(chunk, "text", None) or "").split()).strip()

        page_part = f" | 위치: {page}" if page else ""
        blocks.append(
            f"[출처 {idx}] 문서: {doc_name}{page_part} | 구분: {source_type} | ID: {chunk_id}\n{text}"
        )
    return "\n\n".join(blocks)
