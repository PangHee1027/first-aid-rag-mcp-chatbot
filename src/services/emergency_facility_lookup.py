"""응급의료기관(권역응급의료센터·실시간 가용병상) 및 자동심장충격기(AED) 위치 조회 서비스.

동작 모드:
  1. `live_openapi`: `.env`에 `DATA_GO_KR_API_KEY`가 설정되어 있으면
     국립중앙의료원 공공데이터포털 OpenAPI(`B552657`)를 호출합니다.
     - 응급실 GPS 조회: `ErmctInfoInqireService/getEgytLcinfoInqire` (`WGS84_LON`, `WGS84_LAT`)
       + 시·도 실시간 가용병상(`getEmrrmRltmUsefulSckbdInfoInqire`) `hpid` 교차 결합
     - 응급실 행정구역 조회: `ErmctInfoInqireService/getEmrrmRltmUsefulSckbdInfoInqire` (`STAGE1`, `STAGE2`)
     - AED GPS 조회: `AEDInfoInqireService/getAedLcinfoInqire` (`WGS84_LON`, `WGS84_LAT`)
     - AED 행정구역 조회: `AEDInfoInqireService/getEgytAedManageInfoInqire` (`Q0`, `Q1`)
  2. `directory_fallback`: API 키가 미설정이거나 외부 API 오류 시,
     거짓 실시간 병상 수를 지어내지 않고 WGS84 좌표가 포함된 전국 공식 권역응급의료센터(25개소) 및
     주요 공공거점 AED 디렉터리에서 Haversine 최단 거리순으로 안전하게 반환합니다.
"""

from __future__ import annotations

import math
import os
import re
from threading import Lock
import time
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET

import httpx

from src.utils.logger import get_logger

logger = get_logger(__name__)

# 국립중앙의료원 공공데이터포털 OpenAPI 엔드포인트 (기관코드: B552657)
_NMC_ER_GPS_URL = (
    "https://apis.data.go.kr/B552657/ErmctInfoInqireService/"
    "getEgytLcinfoInqire"
)
_NMC_ER_BEDS_URL = (
    "https://apis.data.go.kr/B552657/ErmctInfoInqireService/"
    "getEmrrmRltmUsefulSckbdInfoInqire"
)
_NMC_AED_GPS_URL = (
    "https://apis.data.go.kr/B552657/AEDInfoInqireService/"
    "getAedLcinfoInqire"
)
_NMC_AED_LIST_URL = (
    "https://apis.data.go.kr/B552657/AEDInfoInqireService/"
    "getEgytAedManageInfoInqire"
)

# 60초 TTL 인메모리 캐시 (동일 좌표·지역 반복 호출 시 공공 API 과다 호출 방지)
_CACHE_TTL_SEC = 60.0
_CACHE_LOCK = Lock()
_RESPONSE_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}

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

# 전국 주요 권역·거점 응급의료센터 공식 디렉터리 (WGS84 좌표 포함, 오프라인/폴백 최단 거리 계산용)
_OFFICIAL_ER_DIRECTORY: list[dict[str, Any]] = [
    {"sido": "서울특별시", "sigungu": "종로구", "name": "서울대학교병원 (권역응급의료센터)", "tel": "02-2072-2475", "address": "서울특별시 종로구 대학로 101", "lat": 37.5796, "lon": 126.9990},
    {"sido": "서울특별시", "sigungu": "송파구", "name": "서울아산병원 (권역응급의료센터)", "tel": "02-3010-3333", "address": "서울특별시 송파구 올림픽로43길 88", "lat": 37.5266, "lon": 127.1082},
    {"sido": "서울특별시", "sigungu": "강남구", "name": "삼성서울병원 (권역응급의료센터)", "tel": "02-3410-2060", "address": "서울특별시 강남구 일원로 81", "lat": 37.4881, "lon": 127.0856},
    {"sido": "서울특별시", "sigungu": "서대문구", "name": "세브란스병원 (권역응급의료센터)", "tel": "02-2228-8888", "address": "서울특별시 서대문구 연세로 50-1", "lat": 37.5622, "lon": 126.9408},
    {"sido": "서울특별시", "sigungu": "성북구", "name": "고려대학교 안암병원 (권역응급의료센터)", "tel": "02-920-5373", "address": "서울특별시 성북구 고려대로 73", "lat": 37.5871, "lon": 127.0264},
    {"sido": "경기도", "sigungu": "수원시", "name": "아주대학교병원 (권역응급의료센터)", "tel": "031-219-7777", "address": "경기도 수원시 영통구 월드컵로 164", "lat": 37.2793, "lon": 127.0475},
    {"sido": "경기도", "sigungu": "성남시", "name": "분당서울대학교병원 (권역응급의료센터)", "tel": "031-787-3119", "address": "경기도 성남시 분당구 구미로173번길 82", "lat": 37.3519, "lon": 127.1233},
    {"sido": "경기도", "sigungu": "의정부시", "name": "가톨릭대학교 의정부성모병원 (권역응급의료센터)", "tel": "031-820-3119", "address": "경기도 의정부시 천보로 271", "lat": 37.7586, "lon": 127.0777},
    {"sido": "인천광역시", "sigungu": "남동구", "name": "가천대 길병원 (권역응급의료센터)", "tel": "032-460-3000", "address": "인천광역시 남동구 남동대로774번길 21", "lat": 37.4522, "lon": 126.7094},
    {"sido": "인천광역시", "sigungu": "중구", "name": "인하대학교병원 (권역응급의료센터)", "tel": "032-890-2300", "address": "인천광역시 중구 인항로 27", "lat": 37.4586, "lon": 126.6347},
    {"sido": "부산광역시", "sigungu": "서구", "name": "부산대학교병원 (권역응급의료센터)", "tel": "051-240-7500", "address": "부산광역시 서구 구덕로 179", "lat": 35.1007, "lon": 129.0189},
    {"sido": "부산광역시", "sigungu": "서구", "name": "동아대학교병원 (권역응급의료센터)", "tel": "051-240-2600", "address": "부산광역시 서구 대신공원로 26", "lat": 35.1199, "lon": 129.0178},
    {"sido": "대구광역시", "sigungu": "중구", "name": "경북대학교병원 (권역응급의료센터)", "tel": "053-200-5100", "address": "대구광역시 중구 동덕로 130", "lat": 35.8662, "lon": 128.6043},
    {"sido": "광주광역시", "sigungu": "동구", "name": "전남대학교병원 (권역응급의료센터)", "tel": "062-220-6819", "address": "광주광역시 동구 제봉로 42", "lat": 35.1419, "lon": 126.9221},
    {"sido": "대전광역시", "sigungu": "중구", "name": "충남대학교병원 (권역응급의료센터)", "tel": "042-280-8119", "address": "대전광역시 중구 문화로 282", "lat": 36.3168, "lon": 127.4152},
    {"sido": "울산광역시", "sigungu": "동구", "name": "울산대학교병원 (권역응급의료센터)", "tel": "052-250-7119", "address": "울산광역시 동구 대학병원로 25", "lat": 35.5204, "lon": 129.4288},
    {"sido": "세종특별자치시", "sigungu": "세종시", "name": "세종충남대학교병원 (지역응급의료센터)", "tel": "044-995-3119", "address": "세종특별자치시 보듬7로 20", "lat": 36.5194, "lon": 127.2584},
    {"sido": "강원특별자치도", "sigungu": "원주시", "name": "연세대학교 원주세브란스기독병원 (권역응급의료센터)", "tel": "033-741-1610", "address": "강원특별자치도 원주시 일산로 20", "lat": 37.3490, "lon": 127.9457},
    {"sido": "충청북도", "sigungu": "청주시", "name": "충북대학교병원 (권역응급의료센터)", "tel": "043-269-6119", "address": "충청북도 청주시 서원구 1순환로 776", "lat": 36.6242, "lon": 127.4614},
    {"sido": "충청남도", "sigungu": "천안시", "name": "단국대학교병원 (권역응급의료센터)", "tel": "041-550-6840", "address": "충청남도 천안시 동남구 망향로 201", "lat": 36.8414, "lon": 127.1725},
    {"sido": "전북특별자치도", "sigungu": "전주시", "name": "전북대학교병원 (권역응급의료센터)", "tel": "063-250-1119", "address": "전북특별자치도 전주시 덕진구 건지로 20", "lat": 35.8470, "lon": 127.1411},
    {"sido": "전라남도", "sigungu": "목포시", "name": "목포한국병원 (권역응급의료센터)", "tel": "061-270-5119", "address": "전라남도 목포시 영산로 483", "lat": 34.8123, "lon": 126.4167},
    {"sido": "경상북도", "sigungu": "안동시", "name": "안동병원 (권역응급의료센터)", "tel": "054-840-1119", "address": "경상북도 안동시 앙실로 11", "lat": 36.5494, "lon": 128.7026},
    {"sido": "경상남도", "sigungu": "양산시", "name": "양산부산대학교병원 (권역응급의료센터)", "tel": "055-360-1119", "address": "경상남도 양산시 물금읍 금오로 20", "lat": 35.3282, "lon": 129.0056},
    {"sido": "제주특별자치도", "sigungu": "제주시", "name": "제주한라병원 (권역응급의료센터)", "tel": "064-740-5119", "address": "제주특별자치도 제주시 도령로 65", "lat": 33.4898, "lon": 126.4851},
]

# 주요 공공 교통·행정 거점 AED 안내 디렉터리 (오프라인/키 미설정 시 GPS 최단 거리 안내용)
_PUBLIC_HUB_AED_DIRECTORY: list[dict[str, Any]] = [
    {"sido": "서울특별시", "sigungu": "강남구", "org": "서울교통공사 2호선 강남역", "place": "지하 1층 역무실 앞 대합실 기둥", "address": "서울특별시 강남구 강남대로 지하 396", "tel": "02-6110-2221", "lat": 37.4979, "lon": 127.0276},
    {"sido": "서울특별시", "sigungu": "강남구", "org": "강남구청 본관", "place": "1층 민원여권과 출입구 로비", "address": "서울특별시 강남구 학동로 426", "tel": "02-3423-5114", "lat": 37.5173, "lon": 127.0473},
    {"sido": "서울특별시", "sigungu": "중구", "org": "코레일 서울역", "place": "2층 중앙 대합실 고객안내센터 옆", "address": "서울특별시 용산구 한강대로 405", "tel": "1544-7788", "lat": 37.5547, "lon": 126.9707},
    {"sido": "서울특별시", "sigungu": "송파구", "org": "서울교통공사 2·8호선 잠실역", "place": "지하 1층 환승 통로 역무실 인근", "address": "서울특별시 송파구 올림픽로 지하 265", "tel": "02-6110-2161", "lat": 37.5133, "lon": 127.1001},
    {"sido": "서울특별시", "sigungu": "마포구", "org": "서울교통공사 2호선 홍대입구역", "place": "지하 1층 개찰구 앞 고객안전실", "address": "서울특별시 마포구 양화로 지하 160", "tel": "02-6110-2391", "lat": 37.5572, "lon": 126.9245},
    {"sido": "경기도", "sigungu": "수원시", "org": "코레일 수원역", "place": "2층 맞이방 안내데스크 옆", "address": "경기도 수원시 팔달구 덕영대로 924", "tel": "1544-7788", "lat": 37.2659, "lon": 127.0001},
    {"sido": "경기도", "sigungu": "성남시", "org": "신분당선 판교역", "place": "지하 1층 고객안내센터 앞 벽면", "address": "경기도 성남시 분당구 판교역로 지하 160", "tel": "031-8018-7777", "lat": 37.3948, "lon": 127.1112},
    {"sido": "인천광역시", "sigungu": "남동구", "org": "인천광역시청 본관", "place": "1층 중앙 로비 민원실 입구", "address": "인천광역시 남동구 정각로 29", "tel": "032-120", "lat": 37.4563, "lon": 126.7052},
    {"sido": "부산광역시", "sigungu": "동구", "org": "코레일 부산역", "place": "2층 대합실 종합안내소 인근", "address": "부산광역시 동구 중앙대로 206", "tel": "1544-7788", "lat": 35.1152, "lon": 129.0422},
    {"sido": "대구광역시", "sigungu": "동구", "org": "코레일 동대구역", "place": "3층 맞이방 고객안내센터 옆", "address": "대구광역시 동구 동대구로 550", "tel": "1544-7788", "lat": 35.8797, "lon": 128.6285},
    {"sido": "대전광역시", "sigungu": "동구", "org": "코레일 대전역", "place": "3층 중앙 대합실 안내소 옆", "address": "대전광역시 동구 중앙로 215", "tel": "1544-7788", "lat": 36.3325, "lon": 127.4342},
    {"sido": "광주광역시", "sigungu": "광산구", "org": "코레일 광주송정역", "place": "1층 대합실 매표소 옆", "address": "광주광역시 광산구 상무대로 201", "tel": "1544-7788", "lat": 35.1375, "lon": 126.7911},
    {"sido": "제주특별자치도", "sigungu": "제주시", "org": "제주국제공항 여객터미널", "place": "1층 도착 대합실 종합안내데스크 앞", "address": "제주특별자치도 제주시 공항로 2", "tel": "1661-2626", "lat": 33.5104, "lon": 126.4914},
]

# 의무 설치 대상 공공장소 AED 안내 (항상 함께 제공)
_AED_COMMON_LOCATIONS: list[dict[str, str]] = [
    {"place_type": "지하철역 · 철도역사 · 공항 · 버스터미널", "location_hint": "역무실 앞, 대합실 주 출입구 벽면 또는 개찰구 인근"},
    {"place_type": "공공보건의료기관 · 구청 · 주민센터 · 119안전센터", "location_hint": "1층 민원실 로비 또는 현관 출입구"},
    {"place_type": "500세대 이상 공동주택(아파트)", "location_hint": "관리사무소, 경비실 또는 단지 주 출입구 로비"},
    {"place_type": "대형마트 · 백화점 · 체육시설 · 학교", "location_hint": "안내데스크, 보건실 또는 중앙 로비 벽면 보관함"},
]


def clear_facility_cache() -> None:
    """테스트 및 강제 갱신 시 60초 TTL 캐시를 비웁니다."""
    with _CACHE_LOCK:
        _RESPONSE_CACHE.clear()


def normalize_sido(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return "서울특별시"
    return _SIDO_ALIASES.get(cleaned, cleaned)


def infer_sido_from_address(address: str | None) -> str | None:
    if not address:
        return None
    head = address.strip().split()[0] if address.strip() else ""
    if head in _SIDO_ALIASES:
        return _SIDO_ALIASES[head]
    for alias, full in _SIDO_ALIASES.items():
        if address.startswith(alias):
            return full
    return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """두 WGS84 좌표 간 대원 거리(km)를 계산합니다."""
    r = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(dlambda / 2.0) ** 2)
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _safe_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _build_tel_uri(tel: str | None) -> str | None:
    digits = re.sub(r"[^0-9+]", "", tel or "")
    return f"tel:{digits}" if digits else None


def _build_map_links(name: str, lat: float | None, lon: float | None, address: str = "") -> dict[str, str]:
    links: dict[str, str] = {}
    search_q = quote((address or name).strip())
    if search_q:
        links["naver_map_url"] = f"https://map.naver.com/v5/search/{search_q}"
    if lat is not None and lon is not None:
        links["kakao_map_url"] = f"https://map.kakao.com/link/to/{quote(name.strip() or '목적지')},{lat:.6f},{lon:.6f}"
    return links


def _get_data_go_kr_api_key() -> str | None:
    key = (os.getenv("DATA_GO_KR_API_KEY") or "").strip()
    if not key or "your_" in key.lower() or "dummy" in key.lower():
        return None
    return key


def _encode_service_key(api_key: str) -> str:
    """공공데이터포털 인증키(이미 퍼센트 인코딩된 키 / 원문 디코딩 키 모두 안전 처리)."""
    if "%" in api_key:
        return api_key
    return quote(api_key, safe="")


def _parse_xml_items(xml_text: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    result_code = (root.findtext(".//header/resultCode") or "").strip()
    if result_code and result_code != "00":
        result_msg = (root.findtext(".//header/resultMsg") or "UNKNOWN_ERROR").strip()
        raise RuntimeError(f"OpenAPI 오류 응답(code={result_code}, msg={result_msg})")
    items: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        row: dict[str, str] = {}
        for child in item:
            row[child.tag] = (child.text or "").strip()
        if row:
            items.append(row)
    return items


def _fetch_openapi_xml(url: str, params: dict[str, str], api_key: str, timeout_sec: float) -> list[dict[str, str]]:
    encoded_key = _encode_service_key(api_key)
    query_str = "&".join(f"{k}={quote(v)}" for k, v in params.items())
    full_url = f"{url}?serviceKey={encoded_key}&{query_str}"
    with httpx.Client(timeout=timeout_sec) as client:
        resp = client.get(full_url)
        resp.raise_for_status()
    return _parse_xml_items(resp.text)


def _cache_get(key: tuple[Any, ...]) -> dict[str, Any] | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _RESPONSE_CACHE.get(key)
        if entry is None:
            return None
        expires_at, payload = entry
        if now >= expires_at:
            _RESPONSE_CACHE.pop(key, None)
            return None
        return dict(payload)


def _cache_set(key: tuple[Any, ...], payload: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        if len(_RESPONSE_CACHE) > 200:
            _RESPONSE_CACHE.clear()
        _RESPONSE_CACHE[key] = (time.monotonic() + _CACHE_TTL_SEC, dict(payload))


def _enrich_er_item(
    *,
    name: str,
    tel: str,
    address: str,
    lat: float | None,
    lon: float | None,
    distance_km: float | None = None,
    hpid: str | None = None,
    available_er_beds: int | None = None,
    ct_available: str | None = None,
    mri_available: str | None = None,
    updated_at: str | None = None,
    sido: str | None = None,
    sigungu: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "name": name,
        "tel": tel,
        "tel_uri": _build_tel_uri(tel),
        "address": address,
        "lat": round(lat, 6) if lat is not None else None,
        "lon": round(lon, 6) if lon is not None else None,
        "distance_km": round(distance_km, 2) if distance_km is not None else None,
        "distance_m": int(round(distance_km * 1000)) if distance_km is not None else None,
        **_build_map_links(name, lat, lon, address),
    }
    if hpid:
        item["hpid"] = hpid
    if sido:
        item["sido"] = sido
    if sigungu:
        item["sigungu"] = sigungu
    if available_er_beds is not None:
        item["available_er_beds"] = available_er_beds
    if ct_available:
        item["ct_available"] = ct_available
    if mri_available:
        item["mri_available"] = mri_available
    if updated_at:
        item["updated_at"] = updated_at
    return item


def _enrich_aed_item(
    *,
    org: str,
    place: str,
    address: str,
    tel: str,
    lat: float | None,
    lon: float | None,
    distance_km: float | None = None,
    sido: str | None = None,
    sigungu: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "org": org,
        "place": place,
        "address": address,
        "tel": tel,
        "tel_uri": _build_tel_uri(tel),
        "lat": round(lat, 6) if lat is not None else None,
        "lon": round(lon, 6) if lon is not None else None,
        "distance_km": round(distance_km, 2) if distance_km is not None else None,
        "distance_m": int(round(distance_km * 1000)) if distance_km is not None else None,
        **_build_map_links(org or place, lat, lon, address),
    }
    if sido:
        item["sido"] = sido
    if sigungu:
        item["sigungu"] = sigungu
    return item


def _fetch_realtime_beds_index(sido: str, api_key: str, timeout_sec: float) -> dict[str, dict[str, Any]]:
    """시·도 단위 실시간 응급실 가용병상 정보를 `hpid` 딕셔너리로 조회·캐싱합니다."""
    cache_key = ("beds_idx", sido)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        items = _fetch_openapi_xml(
            _NMC_ER_BEDS_URL,
            {"STAGE1": sido, "numOfRows": "100", "pageNo": "1"},
            api_key=api_key,
            timeout_sec=timeout_sec,
        )
        by_hpid: dict[str, dict[str, Any]] = {}
        for it in items:
            hpid = it.get("hpid") or ""
            if hpid:
                by_hpid[hpid] = {
                    "available_er_beds": _safe_int(it.get("hvec")),
                    "ct_available": it.get("hvctayn") or None,
                    "mri_available": it.get("hvmriayn") or None,
                    "updated_at": it.get("hvidate") or None,
                }
        _cache_set(cache_key, by_hpid)
        return by_hpid
    except Exception as exc:  # noqa: BLE001
        logger.debug("실시간 병상 교차 조회 건너뜀(sido=%s): %s", sido, exc)
        return {}


def find_emergency_rooms(
    *,
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 시·도/시·군·구 기준으로 응급의료기관 및 실시간 가용병상을 조회합니다."""
    has_gps = lat is not None and lon is not None
    norm_sido = normalize_sido(sido) if sido else (None if has_gps else "서울특별시")
    clean_sigungu = (sigungu or "").strip() or None
    capped_limit = max(1, min(int(limit), 15))
    api_key = _get_data_go_kr_api_key()

    cache_key = (
        "er",
        bool(api_key),
        norm_sido,
        clean_sigungu,
        round(lat, 4) if has_gps else None,
        round(lon, 4) if has_gps else None,
        capped_limit,
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if api_key:
        try:
            if has_gps:
                assert lat is not None and lon is not None
                items = _fetch_openapi_xml(
                    _NMC_ER_GPS_URL,
                    {
                        "WGS84_LON": f"{lon:.6f}",
                        "WGS84_LAT": f"{lat:.6f}",
                        "numOfRows": str(capped_limit),
                        "pageNo": "1",
                    },
                    api_key=api_key,
                    timeout_sec=timeout_sec,
                )
                if items:
                    inferred_sido = norm_sido or infer_sido_from_address(items[0].get("dutyAddr"))
                    beds_by_hpid = (
                        _fetch_realtime_beds_index(inferred_sido, api_key, timeout_sec)
                        if inferred_sido
                        else {}
                    )
                    facilities = []
                    for it in items[:capped_limit]:
                        item_lat = _safe_float(it.get("latitude") or it.get("wgs84Lat"))
                        item_lon = _safe_float(it.get("longitude") or it.get("wgs84Lon"))
                        dist = _safe_float(it.get("distance"))
                        if dist is None and item_lat is not None and item_lon is not None:
                            dist = haversine_km(lat, lon, item_lat, item_lon)
                        hpid = it.get("hpid") or None
                        bed_info = beds_by_hpid.get(hpid or "", {})
                        facilities.append(
                            _enrich_er_item(
                                name=it.get("dutyName", ""),
                                tel=it.get("dutyTel3") or it.get("dutyTel1") or "",
                                address=it.get("dutyAddr", ""),
                                lat=item_lat,
                                lon=item_lon,
                                distance_km=dist,
                                hpid=hpid,
                                available_er_beds=bed_info.get("available_er_beds"),
                                ct_available=bed_info.get("ct_available"),
                                mri_available=bed_info.get("mri_available"),
                                updated_at=bed_info.get("updated_at"),
                            )
                        )
                    facilities.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 9999.0)
                    result = {
                        "mode": "live_openapi",
                        "query_type": "gps",
                        "source": "국립중앙의료원 공공데이터포털 GPS 응급의료기관 + 실시간 가용병상 OpenAPI",
                        "sido": inferred_sido,
                        "sigungu": clean_sigungu,
                        "center": {"lat": round(lat, 6), "lon": round(lon, 6)},
                        "count": len(facilities),
                        "facilities": facilities,
                        "notice": "실시간 병상 정보는 수 분 지연될 수 있습니다. 생명이 위급한 경우 즉시 119에 신고하세요.",
                    }
                    _cache_set(cache_key, result)
                    return result
            else:
                params: dict[str, str] = {
                    "STAGE1": norm_sido or "서울특별시",
                    "numOfRows": str(capped_limit),
                    "pageNo": "1",
                }
                if clean_sigungu:
                    params["STAGE2"] = clean_sigungu
                items = _fetch_openapi_xml(
                    _NMC_ER_BEDS_URL,
                    params,
                    api_key=api_key,
                    timeout_sec=timeout_sec,
                )
                if items:
                    facilities = [
                        _enrich_er_item(
                            name=it.get("dutyName", ""),
                            tel=it.get("dutyTel3") or it.get("dutyTel1") or "",
                            address=it.get("dutyAddr") or f"{norm_sido or ''} {clean_sigungu or ''}".strip(),
                            lat=_safe_float(it.get("wgs84Lat")),
                            lon=_safe_float(it.get("wgs84Lon")),
                            hpid=it.get("hpid") or None,
                            available_er_beds=_safe_int(it.get("hvec")),
                            ct_available=it.get("hvctayn") or None,
                            mri_available=it.get("hvmriayn") or None,
                            updated_at=it.get("hvidate") or None,
                            sido=norm_sido,
                            sigungu=clean_sigungu,
                        )
                        for it in items[:capped_limit]
                    ]
                    result = {
                        "mode": "live_openapi",
                        "query_type": "region",
                        "source": "국립중앙의료원 공공데이터포털 실시간 응급실 가용병상 OpenAPI",
                        "sido": norm_sido,
                        "sigungu": clean_sigungu,
                        "count": len(facilities),
                        "facilities": facilities,
                        "notice": "실시간 병상 정보는 수 분 지연될 수 있습니다. 생명이 위급한 경우 즉시 119에 신고하세요.",
                    }
                    _cache_set(cache_key, result)
                    return result
        except Exception as exc:  # noqa: BLE001
            logger.warning("실시간 응급실 OpenAPI 조회 실패 → 공식 디렉터리 폴백: %s", exc)

    # 오프라인/키 미설정 안전 폴백: WGS84 좌표 기반 최단 거리순 또는 시·도 필터
    if has_gps:
        assert lat is not None and lon is not None
        ranked = sorted(
            _OFFICIAL_ER_DIRECTORY,
            key=lambda f: haversine_km(lat, lon, float(f["lat"]), float(f["lon"])),
        )[:capped_limit]
        facilities = [
            _enrich_er_item(
                name=f["name"],
                tel=f["tel"],
                address=f["address"],
                lat=float(f["lat"]),
                lon=float(f["lon"]),
                distance_km=haversine_km(lat, lon, float(f["lat"]), float(f["lon"])),
                sido=f["sido"],
                sigungu=f["sigungu"],
            )
            for f in ranked
        ]
        result = {
            "mode": "directory_fallback",
            "query_type": "gps",
            "source": "전국 권역응급의료센터 공식 좌표 디렉터리 (실시간 병상·전체 응급실 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
            "sido": facilities[0].get("sido") if facilities else norm_sido,
            "sigungu": clean_sigungu,
            "center": {"lat": round(lat, 6), "lon": round(lon, 6)},
            "count": len(facilities),
            "facilities": facilities,
            "realtime_portal": "https://www.e-gen.or.kr (중앙응급의료센터 응급의료포털 / E-Gen 앱)",
            "notice": "현재 좌표 기준 최단 직선거리 순 권역응급의료센터입니다. 실시간 잔여 병상은 119 또는 E-Gen에서 확인하세요.",
        }
        _cache_set(cache_key, result)
        return result

    target_sido = norm_sido or "서울특별시"
    sido_matches = [f for f in _OFFICIAL_ER_DIRECTORY if f["sido"] == target_sido]
    if clean_sigungu:
        sigungu_matches = [
            f for f in sido_matches if clean_sigungu in f["sigungu"] or clean_sigungu in f["address"]
        ]
        matched = sigungu_matches or sido_matches
    else:
        matched = sido_matches

    if not matched:
        matched = _OFFICIAL_ER_DIRECTORY[:capped_limit]

    facilities = [
        _enrich_er_item(
            name=f["name"],
            tel=f["tel"],
            address=f["address"],
            lat=float(f["lat"]),
            lon=float(f["lon"]),
            sido=f["sido"],
            sigungu=f["sigungu"],
        )
        for f in matched[:capped_limit]
    ]
    result = {
        "mode": "directory_fallback",
        "query_type": "region",
        "source": "권역응급의료센터 공식 디렉터리 (실시간 병상 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
        "sido": target_sido,
        "sigungu": clean_sigungu,
        "count": len(facilities),
        "facilities": facilities,
        "realtime_portal": "https://www.e-gen.or.kr (중앙응급의료센터 응급의료포털 / E-Gen 앱)",
        "notice": "실시간 잔여 병상 여부는 119 구급상황관리센터 또는 중앙응급의료센터(E-Gen)에서 확인하세요. 위급 시 즉시 119에 신고하세요.",
    }
    _cache_set(cache_key, result)
    return result


def find_nearby_aed(
    *,
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 시·도/시·군·구 기준 자동심장충격기(AED) 설치 위치를 조회합니다."""
    has_gps = lat is not None and lon is not None
    norm_sido = normalize_sido(sido) if sido else (None if has_gps else "서울특별시")
    clean_sigungu = (sigungu or "").strip() or None
    capped_limit = max(1, min(int(limit), 15))
    api_key = _get_data_go_kr_api_key()

    cache_key = (
        "aed",
        bool(api_key),
        norm_sido,
        clean_sigungu,
        round(lat, 4) if has_gps else None,
        round(lon, 4) if has_gps else None,
        capped_limit,
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if api_key:
        try:
            if has_gps:
                assert lat is not None and lon is not None
                items = _fetch_openapi_xml(
                    _NMC_AED_GPS_URL,
                    {
                        "WGS84_LON": f"{lon:.6f}",
                        "WGS84_LAT": f"{lat:.6f}",
                        "numOfRows": str(capped_limit),
                        "pageNo": "1",
                    },
                    api_key=api_key,
                    timeout_sec=timeout_sec,
                )
            else:
                params: dict[str, str] = {
                    "Q0": norm_sido or "서울특별시",
                    "numOfRows": str(capped_limit),
                    "pageNo": "1",
                }
                if clean_sigungu:
                    params["Q1"] = clean_sigungu
                items = _fetch_openapi_xml(
                    _NMC_AED_LIST_URL,
                    params,
                    api_key=api_key,
                    timeout_sec=timeout_sec,
                )
            if items:
                aeds = []
                for it in items[:capped_limit]:
                    item_lat = _safe_float(it.get("wgs84Lat"))
                    item_lon = _safe_float(it.get("wgs84Lon"))
                    dist = _safe_float(it.get("distance"))
                    if dist is None and has_gps and item_lat is not None and item_lon is not None:
                        assert lat is not None and lon is not None
                        dist = haversine_km(lat, lon, item_lat, item_lon)
                    aeds.append(
                        _enrich_aed_item(
                            org=it.get("org", ""),
                            place=it.get("buildPlace", ""),
                            address=it.get("buildAddress", ""),
                            tel=it.get("clerkTel", ""),
                            lat=item_lat,
                            lon=item_lon,
                            distance_km=dist,
                        )
                    )
                if has_gps:
                    aeds.sort(key=lambda x: x["distance_km"] if x["distance_km"] is not None else 9999.0)
                result: dict[str, Any] = {
                    "mode": "live_openapi",
                    "query_type": "gps" if has_gps else "region",
                    "source": "국립중앙의료원 공공데이터포털 AED 위치정보 OpenAPI",
                    "sido": norm_sido or infer_sido_from_address(aeds[0].get("address")),
                    "sigungu": clean_sigungu,
                    "count": len(aeds),
                    "aeds": aeds,
                    "common_aed_locations": _AED_COMMON_LOCATIONS,
                    "notice": "심정지 의심 시 혼자 AED를 찾으러 자리를 비우지 말고, 즉시 가슴압박을 시작하면서 주변 사람에게 AED를 요청하세요.",
                }
                if has_gps:
                    assert lat is not None and lon is not None
                    result["center"] = {"lat": round(lat, 6), "lon": round(lon, 6)}
                _cache_set(cache_key, result)
                return result
        except Exception as exc:  # noqa: BLE001
            logger.warning("실시간 AED OpenAPI 조회 실패 → 공식 안내 폴백: %s", exc)

    # 오프라인/키 미설정 안전 폴백: GPS 최단 거리순 또는 시·도 거점 AED + 의무 설치 안내
    if has_gps:
        assert lat is not None and lon is not None
        ranked = sorted(
            _PUBLIC_HUB_AED_DIRECTORY,
            key=lambda a: haversine_km(lat, lon, float(a["lat"]), float(a["lon"])),
        )[:capped_limit]
        aeds = [
            _enrich_aed_item(
                org=a["org"],
                place=a["place"],
                address=a["address"],
                tel=a["tel"],
                lat=float(a["lat"]),
                lon=float(a["lon"]),
                distance_km=haversine_km(lat, lon, float(a["lat"]), float(a["lon"])),
                sido=a["sido"],
                sigungu=a["sigungu"],
            )
            for a in ranked
        ]
        result = {
            "mode": "directory_fallback",
            "query_type": "gps",
            "source": "주요 공공거점 AED 좌표 디렉터리 + 의무 설치 안내 (전체 주소별 AED 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
            "sido": aeds[0].get("sido") if aeds else norm_sido,
            "sigungu": clean_sigungu,
            "center": {"lat": round(lat, 6), "lon": round(lon, 6)},
            "count": len(aeds),
            "aeds": aeds,
            "common_aed_locations": _AED_COMMON_LOCATIONS,
            "realtime_portal": "https://www.e-gen.or.kr (E-Gen 앱 → 자동심장충격기 위치 찾기) 또는 119 스피커폰 안내",
            "notice": "심정지 의심 시 즉시 119에 신고하고 가슴압박을 먼저 시작하세요. 주변 사람에게 가장 가까운 지하철역·관리사무소·공공기관의 AED를 요청하세요.",
        }
        _cache_set(cache_key, result)
        return result

    target_sido = norm_sido or "서울특별시"
    sido_aeds = [a for a in _PUBLIC_HUB_AED_DIRECTORY if a["sido"] == target_sido]
    if clean_sigungu:
        sig_aeds = [a for a in sido_aeds if clean_sigungu in a["sigungu"] or clean_sigungu in a["address"]]
        matched_aeds = sig_aeds or sido_aeds
    else:
        matched_aeds = sido_aeds

    aeds = [
        _enrich_aed_item(
            org=a["org"],
            place=a["place"],
            address=a["address"],
            tel=a["tel"],
            lat=float(a["lat"]),
            lon=float(a["lon"]),
            sido=a["sido"],
            sigungu=a["sigungu"],
        )
        for a in matched_aeds[:capped_limit]
    ]
    result = {
        "mode": "directory_fallback",
        "query_type": "region",
        "source": "주요 공공거점 AED 디렉터리 + 의무 설치 안내 (전체 실시간 주소별 AED 조회는 .env에 DATA_GO_KR_API_KEY 설정 시 활성화)",
        "sido": target_sido,
        "sigungu": clean_sigungu,
        "count": len(aeds),
        "aeds": aeds,
        "common_aed_locations": _AED_COMMON_LOCATIONS,
        "realtime_portal": "https://www.e-gen.or.kr (E-Gen 앱 → 자동심장충격기 위치 찾기) 또는 119 스피커폰 안내",
        "notice": "심정지 의심 시 즉시 119에 신고하고 가슴압박을 먼저 시작하세요. 주변 사람에게 가장 가까운 지하철역·관리사무소·공공기관의 AED를 요청하세요.",
    }
    _cache_set(cache_key, result)
    return result


def find_nearby_emergency_resources(
    *,
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
    timeout_sec: float = 5.0,
) -> dict[str, Any]:
    """Flutter 모바일 `03. 주변 응급실·AED` 화면용 통합 조회(단일 호출로 응급실+AED 동시 반환)."""
    er_res = find_emergency_rooms(
        sido=sido,
        sigungu=sigungu,
        lat=lat,
        lon=lon,
        limit=limit,
        timeout_sec=timeout_sec,
    )
    aed_res = find_nearby_aed(
        sido=sido,
        sigungu=sigungu,
        lat=lat,
        lon=lon,
        limit=limit,
        timeout_sec=timeout_sec,
    )
    return {
        "status": "ok",
        "query_type": "gps" if (lat is not None and lon is not None) else "region",
        "center": {"lat": round(lat, 6), "lon": round(lon, 6)} if (lat is not None and lon is not None) else None,
        "sido": er_res.get("sido") or aed_res.get("sido"),
        "sigungu": (sigungu or "").strip() or None,
        "emergency_rooms": er_res,
        "aeds": aed_res,
    }
