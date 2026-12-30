"""기상청 단기예보를 받아 남원 날짜별 예보 파일을 만든다.

사용: KMA_SERVICE_KEY=... python3 scripts/fetch_weather.py out.json
인증키는 환경 변수로만 받고, 화면이나 파일에 남기지 않는다.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

URL = os.environ.get(
    "KMA_API_URL",
    "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst",
)
NX, NY = 68, 80  # 남원 시내(위도 35.4164, 경도 127.3903)의 기상청 격자
KST = timezone(timedelta(hours=9))
BASE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)
SKY = {"1": "맑음", "3": "구름많음", "4": "흐림"}
WET = {"1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}
OPEN, CLOSE = 9, 21  # 가게가 여는 시간대만 보고 하루 날씨를 정함


class ApiError(Exception):
    pass


def recent_bases(now, count=4):
    """가장 최근 발표시각부터 차례로. 발표 뒤 15분은 기다린다."""
    t = (now - timedelta(minutes=15)).replace(minute=0, second=0, microsecond=0)
    found = []
    while len(found) < count:
        if t.hour in BASE_HOURS:
            found.append(t)
        t -= timedelta(hours=1)
    return found


def call(key, base, page):
    query = urllib.parse.urlencode({
        "serviceKey": urllib.parse.unquote(key),  # 인코딩 키와 디코딩 키 모두 가능
        "pageNo": page, "numOfRows": 1000, "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"), "base_time": base.strftime("%H%M"),
        "nx": NX, "ny": NY,
    })
    try:
        with urllib.request.urlopen(f"{URL}?{query}", timeout=20) as res:
            text = res.read().decode("utf-8", "replace")
    except Exception as e:  # 오류 글에 주소(인증키 포함)가 섞이지 않게 종류만 남김
        code = getattr(e, "code", "")
        raise ApiError(f"연결 실패 {type(e).__name__} {code}".strip()) from None
    try:
        res = json.loads(text)["response"]
        head = res["header"]
    except (ValueError, KeyError, TypeError):
        hint = next((c for c in ("SERVICE_KEY_IS_NOT_REGISTERED", "LIMITED_NUMBER_OF_SERVICE_REQUESTS",
                                 "SERVICE_ACCESS_DENIED", "DEADLINE_HAS_EXPIRED") if c in text), "알 수 없는 응답")
        raise ApiError(f"API 오류: {hint}") from None
    if head.get("resultCode") != "00":
        raise ApiError(f"API 오류 {head.get('resultCode')}: {head.get('resultMsg')}")
    body = res["body"]
    return body["items"]["item"], int(body["totalCount"])


def fetch(key, base):
    items, total = call(key, base, 1)
    page = 1
    while len(items) < total and page < 5:
        page += 1
        more, _ = call(key, base, page)
        if not more:
            break
        items += more
    return items


def by_day(items):
    slots = {}
    for i in items:
        slots.setdefault(i["fcstDate"], {}).setdefault(i["category"], {})[int(i["fcstTime"][:2])] = str(i["fcstValue"])
    days = []
    for date, cat in sorted(slots.items()):
        def daytime(name):
            return [v for h, v in sorted(cat.get(name, {}).items()) if OPEN <= h <= CLOSE]
        sky = [SKY[v] for v in daytime("SKY") if v in SKY]
        if len(sky) < 3:  # 낮 예보가 거의 없는 날은 쓰지 않음
            continue
        wet = [WET[v] for v in daytime("PTY") if v in WET]
        temps = [float(v) for v in cat.get("TMP", {}).values()]
        low = [float(v) for v in cat.get("TMN", {}).values()] or temps
        high = [float(v) for v in cat.get("TMX", {}).values()] or temps
        pop = [int(v) for v in daytime("POP") if v.isdigit()]
        days.append({
            "date": f"{date[:4]}-{date[4:6]}-{date[6:]}",
            "sky": Counter(sky).most_common(1)[0][0],
            "wet": Counter(wet).most_common(1)[0][0] if wet else None,
            "pop": max(pop) if pop else None,
            "min": round(min(low)) if low else None,
            "max": round(max(high)) if high else None,
        })
    return days


def main():
    key = os.environ.get("KMA_SERVICE_KEY", "").strip()
    if not key:
        sys.exit("KMA_SERVICE_KEY가 없습니다. 저장소 Settings > Secrets and variables > Actions에 등록하세요.")
    now = datetime.now(KST)
    for base in recent_bases(now):
        try:
            days = by_day(fetch(key, base))
        except (ApiError, KeyError, ValueError, TypeError) as e:
            print(f"{base:%Y-%m-%d %H시} 발표: {e if isinstance(e, ApiError) else type(e).__name__}")
            time.sleep(float(os.environ.get("KMA_RETRY_WAIT", "5")))
            continue
        if days:
            out = {"source": "기상청 단기예보", "issued": base.strftime("%Y-%m-%d %H:00"),
                   "fetched": now.strftime("%Y-%m-%d %H:%M"), "grid": [NX, NY], "days": days}
            with open(sys.argv[1], "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
            print(f"{base:%Y-%m-%d %H시} 발표, {len(days)}일치 저장")
            return
    sys.exit("예보를 받지 못했습니다. 이전 파일을 그대로 둡니다.")


if __name__ == "__main__":
    main()
