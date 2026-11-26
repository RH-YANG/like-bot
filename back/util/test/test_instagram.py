from datetime import datetime, timedelta, timezone

import service.post_service as post_service
import service.run_service as run_service
import util.client.instagram as instagram
from config.platform import INSTAGRAM_CONFIG, THREADS_CONFIG
from database.schema_enum import SkipReason
from util.client.instagram import InstagramPost, InstagramProfile



# ========== 인스타그램 파싱·판정·활동 시간대 회귀 테스트 (DB·브라우저 불필요) ==========
# 실행: back 폴더에서 python -m pytest util/test



NOW = datetime(2026, 11, 23, 3, 0, tzinfo=timezone.utc)    # KST 12:00
TARGETING_SET = {
    'max_post_age_hour': 72,
    'max_like_count': 100,
    'language': 'ko',
    'is_verified_excluded': True,
    'exclude_keyword_list': ['광고'],
}



def test_parse_post_code():
    case_list = [
        ('https://www.instagram.com/p/DAbc_12-x/', 'DAbc_12-x'),
        ('https://www.instagram.com/reel/C9xyz/?igsh=abc', 'C9xyz'),
        ('instagram.com/tmx.official/p/QWE123/', 'QWE123'),
        ('https://www.threads.com/@a/post/ABC', None),
        ('', None),
        (None, None),
    ]
    for post_url, post_code in case_list:
        assert instagram.parse_post_code(post_url) == post_code, post_url



def test_parse_like_count():
    assert instagram.parse_like_count('좋아요 1,234개') == 1234
    assert instagram.parse_like_count('1,234 likes') == 1234
    assert instagram.parse_like_count('좋아요 1.2만개') == 12000
    assert instagram.parse_like_count('6.9천') == 6900                # 하트 옆 숫자 버튼 표기
    assert instagram.parse_like_count('여러 명이 좋아합니다') is None
    assert instagram.parse_like_count('') is None



def test_build_profile_skip_pinned():
    raw_profile = {
        'isVerified': False,
        'postList': [{'postCode': 'PIN1', 'isPinned': True}, {'postCode': 'NEW1', 'isPinned': False}],
        'bodyText': '게시물 12',
    }
    instagram_profile = instagram.build_instagram_profile('kim', raw_profile)
    assert instagram_profile.latest_post_code == 'NEW1'
    assert not instagram_profile.is_private



def test_build_profile_private():
    raw_profile = {'isVerified': False, 'postList': [], 'bodyText': '비공개 계정입니다'}
    instagram_profile = instagram.build_instagram_profile('kim', raw_profile)
    assert instagram_profile.is_private
    assert post_service.judge_profile(instagram_profile, TARGETING_SET) == SkipReason.PRIVATE



def test_build_profile_own():
    raw_profile = {'isVerified': False, 'postList': [{'postCode': 'P1', 'isPinned': False}], 'bodyText': 'tmx 프로필 편집 보관된 스토리 보기'}
    instagram_profile = instagram.build_instagram_profile('tmx', raw_profile)
    assert post_service.judge_profile(instagram_profile, TARGETING_SET) == SkipReason.OWN_ACCOUNT



def test_judge_profile():
    case_list = [
        (InstagramProfile(handle='a', latest_post_code='P1'), None),
        (InstagramProfile(handle='a'), SkipReason.NO_POST),
        (InstagramProfile(handle='a', is_found=False), SkipReason.NO_POST),
        (InstagramProfile(handle='a', is_private=True), SkipReason.PRIVATE),
        (InstagramProfile(handle='a', latest_post_code='P1', is_verified=True), SkipReason.VERIFIED),
    ]
    for instagram_profile, skip_reason in case_list:
        assert post_service.judge_profile(instagram_profile, TARGETING_SET) == skip_reason, instagram_profile



def test_judge_post_without_content_filter():
    # 사진만 있는 글·외국어·제외 키워드도 instagram에서는 대상이다
    base_field = {'post_code': 'P1', 'handle': 'kim', 'posted_at': NOW - timedelta(hours=1), 'like_count': 3}
    pass_case_list = [
        InstagramPost(**base_field, content=None),
        InstagramPost(**base_field, content='hello'),
        InstagramPost(**base_field, content='광고 문의'),
    ]
    for instagram_post in pass_case_list:
        assert post_service.judge_post_content(instagram_post, TARGETING_SET, NOW, False) is None, instagram_post

    old_post = InstagramPost(**{**base_field, 'posted_at': NOW - timedelta(hours=73)})
    liked_post = InstagramPost(**base_field, is_liked=True)
    assert post_service.judge_post_content(old_post, TARGETING_SET, NOW, False) == SkipReason.TOO_OLD
    assert post_service.judge_post_content(liked_post, TARGETING_SET, NOW, False) == SkipReason.ALREADY_PROCESSED



def test_active_hour():
    night = datetime(2026, 11, 22, 17, 0, tzinfo=timezone.utc)    # KST 02:00
    boundary = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc)  # KST 23:00(끝 시각은 제외)
    start_hour = INSTAGRAM_CONFIG.active_start_hour
    end_hour = INSTAGRAM_CONFIG.active_end_hour
    assert run_service.is_active_hour(start_hour, end_hour, NOW)
    assert not run_service.is_active_hour(start_hour, end_hour, night)
    assert not run_service.is_active_hour(start_hour, end_hour, boundary)
    # 시간대가 없는 플랫폼·예전 실행 snapshot은 제한하지 않는다
    assert run_service.is_active_hour(THREADS_CONFIG.active_start_hour, THREADS_CONFIG.active_end_hour, night)
    assert run_service.is_active_hour(None, None, night)
