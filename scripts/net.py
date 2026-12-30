"""공공데이터포털에 연결하는 공통 부분.

연결 자체가 안 되면 점점 더 오래 기다렸다가 다시 시도하고, 실패 이유를 알기 쉬운 말로 남긴다.
주소에 인증키가 들어 있으므로 주소나 오류 원문은 절대 출력하지 않는다.
"""
import http.client
import os
import socket
import ssl
import time
import urllib.error
import urllib.request

WAITS = tuple(float(x) for x in os.environ.get("NET_RETRY_WAITS", "20,60,120").split(","))


class ApiError(Exception):
    """서버가 답했지만 쓸 수 없는 답"""


class NetworkError(ApiError):
    """여러 번 시도해도 서버에 연결하지 못함"""


def reason(e):
    cause = getattr(e, "reason", e)
    if isinstance(cause, (TimeoutError, socket.timeout)):
        return "시간 초과 (서버가 제때 답하지 않음)"
    if isinstance(cause, socket.gaierror):
        return "서버 주소를 찾지 못함 (DNS)"
    if isinstance(cause, ConnectionRefusedError):
        return "서버가 연결을 거절함"
    if isinstance(cause, (ConnectionResetError, http.client.RemoteDisconnected, http.client.IncompleteRead)):
        return "연결이 중간에 끊김"
    if isinstance(cause, ssl.SSLError):
        return "보안 연결 실패"
    return type(cause).__name__


def get(url, timeout=20):
    for n, wait in enumerate((*WAITS, None), 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as res:
                return res.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:  # 서버가 답은 함
            hint = {401: "인증키 확인 필요", 403: "활용신청 승인 전이거나 권한이 없음",
                    404: "요청주소가 다름", 429: "호출 한도 초과"}.get(e.code, "")
            raise ApiError(f"HTTP {e.code} {hint}".strip()) from None
        except (OSError, http.client.HTTPException) as e:
            why = reason(e)
        print(f"연결 {n}번째 실패: {why}" + (f". {wait:g}초 뒤 다시 시도" if wait is not None else ""), flush=True)
        if wait is not None:
            time.sleep(wait)
    raise NetworkError(f"{len(WAITS) + 1}번 모두 연결 실패. 마지막 이유: {why}")
