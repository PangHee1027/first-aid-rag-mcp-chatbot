"""응급의료기관(권역응급의료센터) 및 자동심장충격기(AED) 조회 서비스.

동작 모드:
  1. `live_openapi`: `.env`에 `DATA_GO_KR_API_KEY`가 설정되어 있으면
     국립중앙의료원 공공데이터포털 OpenAPI(응급실 실시간 가용병상 / AED 위치)를 조회합니다.
  2. `directory_fallback`: API 키가 미설정이거나 외부 네트워크/API 오류 시,
     거짓 실시간 병상 수를 지어내지 않고 전국 시·도별 공식 권역응급의료센터 안내 디렉터리와
     중앙응급의료센터(E-Gen)·119 연계 가이드를 안전하게 반환합니다.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET

import httpx

from src.utils.logger import get_logger

logger = get_logger(__name__)

# 국립중앙의료원 공공데이터포털 OpenAPI 엔드포인트
_NMC_ER_BEDS_URL = (
    "https://apis.data.go.kr/B552657/ErmctInfoInqireService/"
    "getEmrrmRltmUsefulSckbdInfoInqire"
)
_NMC_AED_LIST_URL = (
    "https://apis.data.go.kr/B552657/AEDInfoInqireService/"
    "getAedLcinfoInqire"
)

# 시·도 약칭 정규화 테이블
_SIDO_ALIASES: dict[str, str] = {
    "서울": "서울특별시",
    "서울시": "서울특별시",
    "서울특별시": "서울특별시",
    "부산": "부산광역시",
    "부산시": "부산광역시",
    "부산광역시": "부산광역시",
    "대구": "대구광역시",
    "대구시": "대구광역시",
    "대구광역시": "대구광역시",
    "인천": "인천광역시",
    "인천시": "인천광역시",
    "인천광역시": "인천광역시",
    "광주": "광주광역시",
    "광주시": "광주광역시",
    "광주광역시": "광주광역시",
    "대전": "대전광역시",
    "대전시": "대전광역시",
    "대전광역시": "대전광역시",
    "울산": "울산광역시",
    "울산시": "울산광역시",
    "울산광역시": "울산광역시",
    "세종": "세종특별자치시",
    "세종시": "세종특별자치시",
    "세종특별자치시": "세종특별자치시",
    "경기": "경기도",
    "경기도": "경기도",
    "강원": "강원특별자치도",
    "강원도": "강원특별자치도",
    "강원특별자치도": "강원특별자치도",
    "충북": "충청북도",
    "충청북도": "충청북도",
    "충남": "충청남도",
    "충청남도": "충청남도",
    "전북": "전북특별자치도",
    "전라북도": "전북특별자치도",
    "전북특별자치도": "전북특별자치도",
    "전남": "전라남도",
    "전라남도": "전라남도",
    "경북": "경상북도",
    "경상북도": "경상북도",
    "경남": "경상남도",
    "경상남도": "경상남도",
    "제주": "제주특별자치도",
    "제주도": "제주특별자치도",
    "제주특별자치도": "제주특별자치도",
}

# 전국 주요 권역·거점 응급의료센터 공식 디렉터리 (오프라인 안전 폴백용)
_OFFICIAL_ER_DIRECTORY: list[dict[str, str]] = [
    {"sido": "서울특별시", "sigungu": "종로구", "name": "서울대학교병원 (권역응급의료센터)", "tel": "02-2072-2475", "address": "서울특별시 종로구 대학로 101"},
    {"sido": "서울특별시", "sigungu": "송파구", "name": "서울아산병원 (권역응급의료센터)", "tel": "02-3010-3333", "address": "서울특별시 송파구 올림픽로43길 88"},
    {"sido": "서울특별시", "sigungu": "강남구", "name": "삼성서울병원 (권역응급의료센터)", "tel": "02-3410-2060", "address": "서울특별시 강남구 일원로 81"},
    {"sido": "서울특별시", "sigungu": "서대문구", "name": "세브란스병원 (권역응급의료센터)", "tel": "02-2228-8888", "address": "서울특별시 서대문구 연세로 50-1"},
    {"sido": "서울특별시", "sigungu": "성북구", "name": "고려대학교 안암병원 (권역응급의료센터)", "tel": "02-920-5373", "address": "서울특별시 성북구 고려대로 73"},
    {"sido": "경기도", "sigungu": "수원시", "name": "아주대학교병원 (권역응급의료센터)", "tel": "031-219-7777", "address": "경기도 수원시 영통구 월드컵로 164"},
    {"sido": "경기도", "sigungu": "성남시", "name": "분당서울대학교병원 (권역응급의료센터)", "tel": "031-787-3119", "address": "경기도 성남시 분당구 구미로173번길 82"},
    {"sido": "경기도", "sigungu": "의정부시", "name": "가톨릭대학교 의정부성모병원 (권역응급의료센터)", "tel": "031-820-3119", "address": "경기도 의정부시 천보로 271"},
    {"sido": "인천광역시", "sigungu": "남동구", "name": "가천대 길병원 (권역응급의료센터)", "tel": "032-460-3000", "address": "인천광역시 남동구 남동대로774번길 21"},
    {"sido": "인천광역시", "sigungu": "중구", "name": "인하대학교병원 (권역응급의료센터)", "tel": "032-890-2300", "address": "인천광역시 중구 인항로 27"},
    {"sido": "부산광역시", "sigungu": "서구", "name": "부산대학교병원 (권역응급의료센터)", "tel": "051-240-7500", "address": "부산광역시 서구 구덕로 179"},
    {"sido": "부산광역시", "sigungu": "서구", "name": "동아대학교병원 (권역응급의료센터)", "tel": "051-240-2600", "address": "부산광역시 서구 대신공원로 26"},
    {"sido": "대구광역시", "sigungu": "중구", "name": "경북대학교병원 (권역응급의료센터)", "tel": "053-200-5100", "address": "대구광역시 중구 동덕로 130"},
    {"sido": "광주광역시", "sigungu": "동구", "name": "전남대학교병원 (권역응급의료센터)", "tel": "062-220-6819", "address": "광주광역시 동구 제봉로 42"},
    {"sido": "대전광역시", "sigungu": "중구", "name": "충남대학교병원 (권역응급의료센터)", "tel": "042-280-8119", "address": "대전광역시 중구 문화로 282"},
    {"sido": "울산광역시", "sigungu": "동구", "name": "울산대학교병원 (권역응급의료센터)", "tel": "052-250-7119", "address": "울산광역시 동구 대학병원로 25"},
    {"sido": "세종특별자치시", "sigungu": "세종시", "name": "세종충남대학교병원 (지역응급의료센터)", "tel": "044-995-3119", "address": "세종특별자치시 보듬7로 20"},
    {"sido": "강원특별자치도", "sigungu": "원주시", "name": "연세대학교 원주세브란스기독병원 (권역응급의료센터)", "tel": "033-741-1610", "address": "강원특별자치도 원주시 일산로 20"},
    {"sido": "충청북도", "sigungu": "청주시", "name": "충북대학교병원 (권역응급의료센터)", "tel": "043-269-6119", "address": "충청북도 청주시 서원구 1순환로 776"},
    {"sido": "충청남도", "sigungu": "천안시", "name": "단국대학교병원 (권역응급의료센터)", "tel": "041-550-6840", "address": "충청남도 천안시 동남구 망향로 201"},
    {"sido": "전북특별자치도", "sigungu": "전주시", "name": "전북대학교병원 (권역응급의료센터)", "tel": "063-250-1119", "address": "전북특별자치도 전주시 덕진구 건지로 20"},
    {"sido": "전라남도", "sigungu": "목포시", "name": "목포한국병원 (권역응급의료센터)", "tel": "061-270-5119", "address": "전라남도 목포시 영산로 483"},
    {"sido": "경상북도", "sigungu": "안동시", "name": "안동병원 (권역응급의료센터)", "tel": "054-840-1119", "address": "경상북도 안동시 앙실로 11"},
    {"sido": "경상남도", "sigungu": "양산시", "name": "양산부산대학교병원 (권역응급의료센터)", "tel": "055-360-1119", "address": "경상남도 양산시 물금읍 금오로 20"},
    {"sido": "제주특별자치도", "sigungu": "제주시", "name": "제주한라병원 (권역응급의료센터)", "tel": "064-740-5119", "address": "제주특별자치도 제주시 도령로 65"},
]

# 의무 설치 대상 공공장소 AED 안내 (오프라인 안전 폴백용)
_AED_COMMON_LOCATIONS: list[dict[str, str]] = [
    {"place_type": "지하철역 · 철도역사 · 공항 · 버스터미널", "location_hint": "역무실 앞, 대합실 주 출입구 벽면 또는 개찰구 인근"},
    {"place_type": "공공보건의료기관 · 구청 · 주민센터 · 119안전센터", "location_hint": "1층 민원실 로비 또는 현관 출입구"},
    {"place_type": "500세대 이상 공동주택(아파트)", "location_hint": "관리사무소, 경비실 또는 단지 주 출입구 로비"},
    {"place_type": "대형마트 · 백화점 · 체육시설 · 학교", "location_hint": "안내데스크, 보건실 또는 중앙 로비 벽면 보관함"},
]


def normalize_sido(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return "서울특별시"
    return _SIDO_ALIASES.get(cleaned, cleaned)


def _get_data_go_kr_api_key() -> str | None:
    key = (os.getenv("DATA_GO_KR_API_KEY") or "").strip()
    if not key or "your_" in key.lower() or "dummy" in key.lower():
        return None
    return key


def _parse_xml_items(xml_text: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        row: dict[str, str] = {}
        for child in item:
            row[child.tag] = (child.text or "").strip()
        if row:
            items.append(row)
    return items


def find_emergency_rooms(
    *,
    sido: str = "서울특별시",
    sigungu: str | None = None,
    limit: int = 5,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """시·도/시·군·구 기준 응급의료기관 및 실시간 가용 병상(키 설정 시)을 조회합니다."""
    norm_sido = normalize_sido(sido)
    clean_sigungu = (sigungu or "").strip() or None
    capped_limit = max(1, min(int(limit), 15))
    api_key = _get_data_go_kr_api_key()

    if api_key:
        try:
            params: dict[str, str] = {
                "STAGE1": norm_sido,
                "numOfRows": str(capped_limit),
                "pageNo": "1",
            }
            if clean_sigungu:
                params["STAGE2"] = clean_sigungu
            # 공공데이터포털 인증키는 인코딩/디코딩 키 혼용이 잦아 쿼리스트링에 직접 결합
            query_str = "&".join(f"{k}={quote(v)}" for k, v in params.items())
            url = f"{_NMC_ER_BEDS_URL}?serviceKey={api_key}&{query_str}"
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(url)
                resp.raise_for_status()
            items = _parse_xml_items(resp.text)
            if items:
                facilities = [
                    {
                        "name": it.get("dutyName", ""),
                        "tel": it.get("dutyTel3") or it.get("dutyTel1") or "",
                        "available_er_beds": it.get("hvec"),
                        "ct_available": it.get("hvctayn"),
                        "mri_available": it.get("hvmriayn"),
                        "updated_at": it.get("hvidate"),
                    }
                    for it in items[:capped_limit]
                ]
                return {
                    "mode": "live_openapi",
                    "source": "국립중앙의료원 공공데이터포털 실시간 응급실 가용병상 OpenAPI",
                    "sido": norm_sido,
                    "sigungu": clean_sigungu,
                    "count": len(facilities),
                    "facilities": facilities,
                    "notice": "실시간 병상 정보는 수 분 지연될 수 있습니다. 생명이 위급한 경우 즉시 119에 신고하세요.",
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("실시간 응급실 OpenAPI 조회 실패 → 공식 디렉터리 폴백: %s", exc)

    # 오프라인/키 미설정 안전 폴백: 전국 권역응급의료센터 공식 디렉터리
    sido_matches = [f for f in _OFFICIAL_ER_DIRECTORY if f["sido"] == norm_sido]
    if clean_sigungu:
        sigungu_matches = [
            f for f in sido_matches if clean_sigungu in f["sigungu"] or clean_sigungu in f["address"]
        ]
        matched = sigungu_matches or sido_matches
    else:
        matched = sido_matches

    if not matched:
        matched = _OFFICIAL_ER_DIRECTORY[:capped_limit]

    return {
        "mode": "directory_fallback",
        "source": "권역응급의료센터 공식 디렉터리 (실시간 병상 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
        "sido": norm_sido,
        "sigungu": clean_sigungu,
        "count": len(matched[:capped_limit]),
        "facilities": matched[:capped_limit],
        "realtime_portal": "https://www.e-gen.or.kr (중앙응급의료센터 응급의료포털 / E-Gen 앱)",
        "notice": "실시간 잔여 병상 여부는 119 구급상황관리센터 또는 중앙응급의료센터(E-Gen)에서 확인하세요. 위급 시 즉시 119에 신고하세요.",
    }


def find_nearby_aed(
    *,
    sido: str = "서울특별시",
    sigungu: str | None = None,
    limit: int = 5,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """시·도/시·군·구 기준 자동심장충격기(AED) 설치 위치(키 설정 시 실시간)를 조회합니다."""
    norm_sido = normalize_sido(sido)
    clean_sigungu = (sigungu or "").strip() or None
    capped_limit = max(1, min(int(limit), 15))
    api_key = _get_data_go_kr_api_key()

    if api_key:
        try:
            params: dict[str, str] = {
                "Q0": norm_sido,
                "numOfRows": str(capped_limit),
                "pageNo": "1",
            }
            if clean_sigungu:
                params["Q1"] = clean_sigungu
            query_str = "&".join(f"{k}={quote(v)}" for k, v in params.items())
            url = f"{_NMC_AED_LIST_URL}?serviceKey={api_key}&{query_str}"
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(url)
                resp.raise_for_status()
            items = _parse_xml_items(resp.text)
            if items:
                aeds = [
                    {
                        "org": it.get("org", ""),
                        "place": it.get("buildPlace", ""),
                        "address": it.get("buildAddress", ""),
                        "tel": it.get("clerkTel", ""),
                        "lat": it.get("wgs84Lat"),
                        "lon": it.get("wgs84Lon"),
                    }
                    for it in items[:capped_limit]
                ]
                return {
                    "mode": "live_openapi",
                    "source": "국립중앙의료원 공공데이터포털 AED 위치정보 OpenAPI",
                    "sido": norm_sido,
                    "sigungu": clean_sigungu,
                    "count": len(aeds),
                    "aeds": aeds,
                    "notice": "심정지 의심 시 혼자 AED를 찾으러 자리를 비우지 말고, 즉시 가슴압박을 시작하면서 주변 사람에게 AED를 요청하세요.",
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("실시간 AED OpenAPI 조회 실패 → 공식 안내 폴백: %s", exc)

    return {
        "mode": "directory_fallback",
        "source": "응급의료에 관한 법률 AED 의무 설치 장소 안내 (실시간 주소별 AED 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
        "sido": norm_sido,
        "sigungu": clean_sigungu,
        "count": len(_AED_COMMON_LOCATIONS),
        "common_aed_locations": _AED_COMMON_LOCATIONS,
        "realtime_portal": "https://www.e-gen.or.kr (E-Gen 앱 → 자동심장충격기 위치 찾기) 또는 119 스피커폰 안내",
        "notice": "심정지 의심 시 즉시 119에 신고하고 가슴압박을 먼저 시작하세요. 주변 사람에게 가장 가까운 지하철역·관리사무소·공공기관의 AED를 요청하세요.",
    }
