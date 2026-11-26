from dataclasses import asdict
from datetime import datetime, timedelta, timezone

import database.dao.post_dao as post_dao
import database.dao.author_dao as author_dao
import database.dao.run_dao as run_dao
import util.client.threads as threads
import util.client.instagram as instagram
from config.platform import PLATFORM_CONFIG
from database.dbms_control import connect_db
from database.schema import Author, Post
from database.schema_enum import Platform, PostStatus, RunEndReason, SkipReason
from database.dto import PostResponse, LikeUsageResponse



# ========== 게시글 판정·저장·조회 ==========



SECOND_PER_HOUR = 3_600
SECOND_PER_DAY = 86_400
POST_LIST_LIMIT = 200
# 이 이유로 끝난 실행이 있으면 플랫폼 설정의 risk_lock_hour 동안 새 실행을 막는다
RISK_LOCK_END_REASON_LIST = [RunEndReason.CHALLENGE_DETECTED, RunEndReason.ACTION_BLOCKED]
POST_URL_BUILDER = {
    Platform.THREADS: threads.build_post_url,
    Platform.INSTAGRAM: instagram.build_post_url,
}
PROFILE_URL_BUILDER = {
    Platform.THREADS: threads.build_profile_url,
    Platform.INSTAGRAM: instagram.build_profile_url,
}
# 언어 판정: 글자 중 해당 문자 비율이 기준 이상이면 같은 언어로 본다
LANGUAGE_RATIO = {
    'ko': 0.3,
    'ja': 0.2,
    'en': 0.7,
}



def build_post_url(platform, handle, post_code):
    # → 플랫폼별 게시글 주소를 만든다
    post_url = POST_URL_BUILDER[platform](handle, post_code)

    return post_url



def build_profile_url(platform, handle):
    # → 플랫폼별 프로필 주소를 만든다
    profile_url = PROFILE_URL_BUILDER[platform](handle)

    return profile_url



def count_script_char(content):
    # → 글자를 문자 체계별로 센다
    char_count = {'letter': 0, 'ko': 0, 'ja': 0, 'en': 0}
    for char in content:
        if not char.isalpha():
            continue
        char_count['letter'] += 1
        if '가' <= char <= '힣' or 'ㄱ' <= char <= 'ㆎ':
            char_count['ko'] += 1
        elif '぀' <= char <= 'ヿ':
            char_count['ja'] += 1
        elif char.isascii():
            char_count['en'] += 1

    return char_count



def is_language_matched(content, language):
    # → 본문이 대상 언어로 쓰였는지 판정한다
    char_count = count_script_char(content)

    is_matched = False
    if char_count['letter'] > 0:
        is_matched = char_count[language] / char_count['letter'] >= LANGUAGE_RATIO[language]

    return is_matched



def judge_post_content(threads_post, targeting_set, now, is_content_filtered=True):
    # → DB 없이 판정할 수 있는 조건을 검사한다. 통과하면 None
    # is_content_filtered가 False(instagram)면 본문 유무·언어·제외 키워드를 보지 않는다
    content = threads_post.content or ''
    max_post_age_hour = targeting_set['max_post_age_hour']
    max_like_count = targeting_set['max_like_count']
    exclude_keyword_list = [k.lower() for k in targeting_set['exclude_keyword_list']]
    is_content_missing = is_content_filtered and not content.strip()

    skip_reason = None
    if threads_post.is_liked:
        skip_reason = SkipReason.ALREADY_PROCESSED
    elif is_content_missing or (max_post_age_hour is not None and threads_post.posted_at is None):
        skip_reason = SkipReason.UNREADABLE
    elif max_post_age_hour is not None and threads_post.posted_at < now - timedelta(hours=max_post_age_hour):
        skip_reason = SkipReason.TOO_OLD
    elif is_content_filtered and not is_language_matched(content, targeting_set['language']):
        skip_reason = SkipReason.LANGUAGE
    elif is_content_filtered and any(keyword in content.lower() for keyword in exclude_keyword_list):
        skip_reason = SkipReason.EXCLUDE_KEYWORD
    elif max_like_count is not None and (threads_post.like_count is None or threads_post.like_count > max_like_count):
        skip_reason = SkipReason.LIKE_COUNT
    elif targeting_set['is_verified_excluded'] and threads_post.is_verified:
        skip_reason = SkipReason.VERIFIED

    return skip_reason



def judge_author_handle(cur, platform, handle, targeting_set):
    # → 수동 제외·쿨다운 중인 작성자인지 판정한다. 대상이면 None
    author = author_dao.select_by_handle(cur, platform, handle)

    skip_reason = None
    if author is not None:
        cooldown_second = targeting_set['author_cooldown_day'] * SECOND_PER_DAY
        recent_post_count = post_dao.count_author_recent(cur, author.id, cooldown_second)
        if author.is_blocked:
            skip_reason = SkipReason.AUTHOR_BLOCKED
        elif recent_post_count > 0:
            skip_reason = SkipReason.AUTHOR_COOLDOWN

    return skip_reason



@connect_db
def judge_author(conn, cur, platform, handle, targeting_set):
    # → 프로필을 열기 전에 작성자만으로 건너뛸지 판정한다(instagram). 대상이면 None
    skip_reason = judge_author_handle(cur, platform, handle, targeting_set)

    return skip_reason



def judge_profile(instagram_profile, targeting_set):
    # → 프로필 화면 정보로 건너뛸지 판정한다(instagram). 대상이면 None
    skip_reason = None
    if instagram_profile.is_own:
        skip_reason = SkipReason.OWN_ACCOUNT
    elif instagram_profile.is_private:
        skip_reason = SkipReason.PRIVATE
    elif not instagram_profile.is_found or instagram_profile.latest_post_code is None:
        skip_reason = SkipReason.NO_POST
    elif targeting_set['is_verified_excluded'] and instagram_profile.is_verified:
        skip_reason = SkipReason.VERIFIED

    return skip_reason



@connect_db
def judge_post(conn, cur, platform, threads_post, targeting_set, is_content_filtered=True):
    # → 게시글이 좋아요 대상인지 판정한다. 대상이면 None, 아니면 건너뛸 이유
    # 1. 본문·시각·언어 등 화면 정보만으로 판정
    now = datetime.now(timezone.utc)
    skip_reason = judge_post_content(threads_post, targeting_set, now, is_content_filtered)
    if skip_reason is not None:
        return skip_reason

    # 2. 이미 저장된 글(좋아요·후보·거절·실패)
    post = post_dao.select_by_code(cur, platform, threads_post.post_code)
    if post is not None:
        skip_reason = SkipReason.ALREADY_PROCESSED
        return skip_reason

    # 3. 작성자 제외·쿨다운
    skip_reason = judge_author_handle(cur, platform, threads_post.handle, targeting_set)

    return skip_reason



@connect_db
def save_post(conn, cur, run_id, platform, threads_post, search_keyword, post_status):
    # → 작성자를 갱신하고 판정한 게시글을 저장한다
    author = Author(
        platform=platform,
        handle=threads_post.handle,
        display_name=threads_post.display_name,
        is_verified=threads_post.is_verified,
    )
    author_id = author_dao.upsert(cur, author)

    post = Post(
        run_id=run_id,
        author_id=author_id,
        platform=platform,
        post_code=threads_post.post_code,
        content=threads_post.content,
        posted_at=threads_post.posted_at,
        like_count=threads_post.like_count,
        search_keyword=search_keyword,
        status=post_status,
    )
    post_id = post_dao.insert(cur, post)

    conn.commit()

    return post_id



@connect_db
def mark_post_result(conn, cur, post_id, is_liked):
    # → 승인(좋아요 대기) 상태의 글을 클릭 결과에 따라 liked 또는 failed로 바꾼다
    to_status = PostStatus.FAILED
    if is_liked:
        to_status = PostStatus.LIKED

    post_dao.update_status(cur, post_id, [PostStatus.APPROVED], to_status)

    conn.commit()



def count_recent_like(cur, platform):
    # → 최근 24시간·1시간 좋아요 시도 수(실패한 클릭 포함)
    daily_liked_count = post_dao.count_like_attempt_since(cur, platform, SECOND_PER_DAY)
    hourly_liked_count = post_dao.count_like_attempt_since(cur, platform, SECOND_PER_HOUR)

    return daily_liked_count, hourly_liked_count



def find_like_unlock_at(cur, platform, platform_config):
    # → 일간 좋아요 상한에 걸려 있으면 다시 1개 이상 누를 수 있게 되는 시각, 아니면 None
    daily_liked_count = post_dao.count_like_attempt_since(cur, platform, SECOND_PER_DAY)

    like_unlock_at = None
    if daily_liked_count >= platform_config.daily_like_limit:
        # 최신순 daily_like_limit번째 시도가 24시간 창을 벗어나면 상한 아래로 내려간다
        like_attempt_at = post_dao.select_like_attempt_at(cur, platform, SECOND_PER_DAY, platform_config.daily_like_limit - 1)
        like_unlock_at = like_attempt_at + timedelta(seconds=SECOND_PER_DAY)

    return like_unlock_at



def find_visit_unlock_at(cur, platform, platform_config):
    # → 일간 프로필 방문 상한에 걸려 있으면 방문 기록이 풀리기 시작하는 시각, 아니면 None
    # 방문 수는 실행 단위로 쌓이므로 24시간 안에 시작한 가장 이른 실행이 창을 벗어나는 시각을 쓴다
    visit_unlock_at = None
    if platform_config.daily_visit_limit is None:
        return visit_unlock_at

    daily_visited_count = run_dao.sum_scanned_since(cur, platform, SECOND_PER_DAY)
    if daily_visited_count >= platform_config.daily_visit_limit:
        first_started_at = run_dao.select_first_started_since(cur, platform, SECOND_PER_DAY)
        visit_unlock_at = first_started_at + timedelta(seconds=SECOND_PER_DAY)

    return visit_unlock_at



def find_risk_unlock_at(cur, platform, platform_config):
    # → 활동 제한·본인 인증 감지 후 잠금 중이면 풀리는 시각, 아니면 None
    last_risk_finished_at = run_dao.select_last_finished_at(cur, platform, RISK_LOCK_END_REASON_LIST)

    risk_unlock_at = None
    if last_risk_finished_at is not None:
        unlock_at = last_risk_finished_at + timedelta(hours=platform_config.risk_lock_hour)
        if datetime.now(timezone.utc) < unlock_at:
            risk_unlock_at = unlock_at

    return risk_unlock_at



@connect_db
def select_recent_visit_count(conn, cur, platform):
    # → 최근 24시간에 시작한 실행의 프로필 방문(검토) 수 합계(방문 상한 확인용)
    daily_visited_count = run_dao.sum_scanned_since(cur, platform, SECOND_PER_DAY)

    return daily_visited_count



@connect_db
def select_recent_like_count(conn, cur, platform):
    # → 일간·시간당 상한 확인용 최근 좋아요 수 (daily, hourly)
    daily_liked_count, hourly_liked_count = count_recent_like(cur, platform)

    return daily_liked_count, hourly_liked_count



@connect_db
def select_approved_post_row_list(conn, cur, run_id):
    # → 승인 모드에서 좋아요를 기다리는 글 목록(작성자 아이디 포함)
    post_row_list = post_dao.select_by_run_status(cur, run_id, PostStatus.APPROVED)

    return post_row_list



def build_post_response(post_row):
    # → 게시글·작성자 조회 결과를 응답 모델로 바꾼다
    post_url = build_post_url(post_row['platform'], post_row['author_handle'], post_row['post_code'])
    post_response = PostResponse(**post_row, url=post_url)

    return post_response



def select_post_response_list(cur, run_id, status_list, limit):
    # → 조건에 맞는 게시글을 응답 모델 목록으로 조회한다
    post_row_list = post_dao.select_with_author(cur, run_id, status_list, limit)
    post_response_list = [build_post_response(post_row) for post_row in post_row_list]

    return post_response_list



@connect_db
def select_post_list(conn, cur, status_list):
    # → 게시글 훑어보기 목록. status_list가 None이면 전체 상태
    post_response_list = select_post_response_list(cur, None, status_list, POST_LIST_LIMIT)

    return post_response_list



@connect_db
def select_like_usage_list(conn, cur):
    # → 플랫폼별 안전 상한(config/platform.py)과 최근 사용량·잠금 상태
    like_usage_list = []
    for platform, platform_config in PLATFORM_CONFIG.items():
        daily_liked_count, hourly_liked_count = count_recent_like(cur, platform)
        daily_visited_count = run_dao.sum_scanned_since(cur, platform, SECOND_PER_DAY)
        risk_unlock_at = find_risk_unlock_at(cur, platform, platform_config)
        platform_config_field = asdict(platform_config)
        like_usage = LikeUsageResponse(
            **platform_config_field,
            platform=platform,
            daily_liked_count=daily_liked_count,
            hourly_liked_count=hourly_liked_count,
            daily_visited_count=daily_visited_count,
            risk_unlock_at=risk_unlock_at,
        )
        like_usage_list.append(like_usage)

    return like_usage_list
