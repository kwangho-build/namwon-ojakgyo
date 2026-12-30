"""한국관광공사 관광지 집중률 예측(앞으로 30일)을 받아 남원 날짜별 파일을 만든다.

사용: TOUR_SERVICE_KEY=... python3 scripts/fetch_tour.py out.json
집중률은 관광지마다 가장 붐빈 때를 100으로 본 상대값이다. 실제 방문객 수가 아니다.
인증키는 환경 변수로만 받고, 화면이나 파일에 남기지 않는다.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

URL = os.environ.get(
    "TOUR_API_URL",
    "https://apis.data.go.kr/B551011/TatsCnctrRateService/tatsCnctrRatedList",
)
AREA, SIGUNGU = "52", "52190"  # 전북특별자치도, 남원시
KST = timezone(timedelta(hours=9))
KNOWN = ("SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED", "PERMISSION_DENIED",
         "LIMITED_NUMBER_OF_SERVICE_REQUESTS", "DEADLINE_HAS_EXPIRED", "NO_OPENAPI_SERVICE",
         "INVALID_REQUEST_PARAMETER")


class ApiError(Exception):
    pass


def call(key, page):
    query = urllib.parse.urlencode({
        "serviceKey": urllib.parse.unquote(key), "pageNo": page, "numOfRows": 1000,
        "MobileOS": "ETC", "MobileApp": "NamwonOjakgyo", "_type": "json",
        "areaCd": AREA, "signguCd": SIGUNGU,
    })
    try:
        with urllib.request.urlopen(f"{URL}?{query}", timeout=30) as res:
            text = res.read().decode("utf-8", "replace")
    except Exception as e:  # 주소에 인증키가 있어 오류 종류만 남김
        code = getattr(e, "code", "")
        hint = {403: "활용신청 승인 전이거나 권한이 없음", 404: "요청주소가 다름"}.get(code, "")
        raise ApiError(" ".join(x for x in ("연결 실패", type(e).__name__, str(code), hint) if x)) from None
    try:
        res = json.loads(text)["response"]
        code = str(res["header"]["resultCode"])
    except (ValueError, KeyError, TypeError):
        raise ApiError("API 오류: " + next((c for c in KNOWN if c in text), "알 수 없는 응답")) from None
    if code not in ("0000", "00"):
        raise ApiError(f"API 오류 {code}: {res['header'].get('resultMsg')}")
    body = res.get("body") or {}
    items = body.get("items") or {}
    items = items.get("item", []) if isinstance(items, dict) else []
    return ([items] if isinstance(items, dict) else items), int(body.get("totalCount") or 0)


def fetch(key):
    items, total = call(key, 1)
    page = 1
    while len(items) < total and page < 20:
        page += 1
        more, _ = call(key, page)
        if not more:
            break
        items += more
    return items


def by_day(items):
    days = {}
    for i in items:
        date = str(i.get("baseYmd", ""))
        if str(i.get("signguCd", SIGUNGU)) != SIGUNGU or not re.fullmatch(r"\d{8}", date):
            continue
        try:
            rate = float(i.get("cnctrRate"))
        except (TypeError, ValueError):
            continue
        if 0 <= rate <= 100:
            days.setdefault(f"{date[:4]}-{date[4:6]}-{date[6:]}", {})[str(i.get("tAtsNm", ""))] = rate
    most = max((len(v) for v in days.values()), default=0)
    # 관광지가 많이 빠진 날은 평균이 달라지므로 쓰지 않음
    return [{"date": d, "rate": round(sum(v.values()) / len(v), 1), "places": len(v)}
            for d, v in sorted(days.items()) if len(v) >= most * 0.8]


def main():
    key = os.environ.get("TOUR_SERVICE_KEY", "").strip()
    if not key:
        sys.exit("인증키가 없습니다. 저장소 Secret을 확인하세요.")
    for n in range(3):
        try:
            days = by_day(fetch(key))
            break
        except ApiError as e:
            print(f"{n + 1}번째 시도: {e}")
            time.sleep(float(os.environ.get("TOUR_RETRY_WAIT", "10")))
    else:
        sys.exit("관광지 집중률을 받지 못했습니다. 이전 파일을 그대로 둡니다.")
    if len(days) < 7:
        sys.exit(f"남원 자료가 {len(days)}일치뿐이라 저장하지 않습니다. 지역 코드와 응답 항목을 확인하세요.")
    out = {"source": "한국관광공사 관광지 집중률 예측",
           "fetched": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
           "average": round(sum(d["rate"] for d in days) / len(days), 1), "days": days}
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"남원 관광지 {days[0]['places']}곳, {len(days)}일치 저장")


if __name__ == "__main__":
    main()
