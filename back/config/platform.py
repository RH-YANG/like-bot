from dataclasses import dataclass
from typing import Optional

from database.schema_enum import Platform



# ========== 플랫폼별 안전 상한과 실행 속도 ==========
# 플랫폼은 자동화 한도를 공개하지 않는다. 아래 값은 계정 보호를 위해 보수적으로 잡은 출발점이며,
# 제한 경고 없이 1~2주가 지나면 조금씩 올린다. 경고를 받은 직후에는 올리지 않는다.



@dataclass(frozen=True)
class PlatformConfig:
    daily_like_limit: int                            # 최근 24시간 좋아요 상한
    hourly_like_limit: int                           # 최근 1시간 좋아요 상한
    min_interval_sec: int                            # 좋아요 사이 최소 대기(초)
    max_interval_sec: int                            # 좋아요 사이 최대 대기(초)
    risk_lock_hour: int                              # 활동 제한·본인 인증 감지 후 새 실행을 막는 시간
    daily_visit_limit: Optional[int] = None          # 최근 24시간 프로필 방문 상한, None이면 제한 없음
    min_visit_interval_sec: int = 0                  # 프로필 방문 사이 최소 대기(초)
    max_visit_interval_sec: int = 0                  # 프로필 방문 사이 최대 대기(초)
    max_liker_count: int = 0                         # 원본 게시글에서 모을 좋아요 누른 사람 수 상한
    active_start_hour: Optional[int] = None          # 활동 시간대 시작(KST, 포함), None이면 제한 없음
    active_end_hour: Optional[int] = None            # 활동 시간대 끝(KST, 제외)



THREADS_CONFIG = PlatformConfig(
    daily_like_limit=100,
    hourly_like_limit=30,
    min_interval_sec=40,
    max_interval_sec=180,
    risk_lock_hour=24,
)


# 새 계정 기준. 프로필 방문도 활동으로 집계되므로 방문 수와 간격을 따로 제한한다
INSTAGRAM_CONFIG = PlatformConfig(
    daily_like_limit=30,
    hourly_like_limit=10,
    min_interval_sec=60,
    max_interval_sec=240,
    risk_lock_hour=48,
    daily_visit_limit=120,
    min_visit_interval_sec=20,
    max_visit_interval_sec=60,
    max_liker_count=200,
    active_start_hour=9,
    active_end_hour=23,
)


# 등록되지 않은 플랫폼은 지원하지 않는 것으로 취급한다
PLATFORM_CONFIG = {
    Platform.THREADS: THREADS_CONFIG,
    Platform.INSTAGRAM: INSTAGRAM_CONFIG,
}
