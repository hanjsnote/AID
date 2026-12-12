import math
import threading
import time
from typing import NoReturn

from fastapi import HTTPException, Request

# 로그인·비밀번호 시도 횟수를 IP별로 세고, 너무 많이 틀리면 잠그는 파일

MAX_ATTEMPTS = 10
LOCK_SECONDS = 20 * 60

failed_counts: dict[str, int] = {}
locked_until: dict[str, float] = {}
attempts_lock = threading.Lock()


def get_client_ip(request: Request) -> str:
    """접속자의 IP를 꺼냄 (배포 서버에서는 Cloudflare가 넣어 주는 값을 사용)"""
    cloudflare_ip = request.headers.get("cf-connecting-ip")
    if cloudflare_ip:
        return cloudflare_ip
    if request.client is None:
        return "unknown"
    return request.client.host


def locked_error(seconds: float) -> HTTPException:
    """제한 중일 때 돌려줄 429 에러를 만듦"""
    return HTTPException(status_code=429, detail={"retryAfter": math.ceil(seconds)})


def raise_if_locked(ip: str) -> None:
    """제한 중인 IP면 429를 던짐. 제한 시간이 지났으면 잠금 기록을 지움"""
    with attempts_lock:
        now = time.monotonic()
        if ip in locked_until:
            if now < locked_until[ip]:
                raise locked_error(locked_until[ip] - now)
            del locked_until[ip]


def record_failure(ip: str) -> NoReturn:
    """실패를 기록하고 401(남은 횟수)을 던짐. 10번째 실패면 잠그고 429를 던짐"""
    with attempts_lock:
        now = time.monotonic()
        count = failed_counts.get(ip, 0) + 1

        if count >= MAX_ATTEMPTS:
            failed_counts.pop(ip, None)
            locked_until[ip] = now + LOCK_SECONDS
            raise locked_error(LOCK_SECONDS)

        failed_counts[ip] = count
        raise HTTPException(status_code=401, detail={"remaining": MAX_ATTEMPTS - count})


def clear_failures(ip: str) -> None:
    """성공했을 때 틀린 횟수를 지움"""
    with attempts_lock:
        failed_counts.pop(ip, None)


def reset_attempts() -> None:
    """모든 시도 기록을 지움 (테스트용)"""
    with attempts_lock:
        failed_counts.clear()
        locked_until.clear()
