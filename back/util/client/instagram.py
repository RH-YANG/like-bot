import logging
import random
import re
from datetime import datetime
from typing import Optional
from pydantic import BaseModel

from util.browser import PlatformClient, save_page_snapshot, parse_count, parse_posted_at
from util.handler.platform_exception import LoginRequiredError



# ========== Instagram 웹 화면 자동화 (Playwright) ==========
# 원본 게시글의 '좋아요 누른 사람' 목록을 모으고, 각 계정의 최신 게시글에 좋아요를 누른다.
# Instagram 화면 구조가 바뀌면 아래 라벨·문구와 *_SCRIPT의 선택자를 먼저 확인한다.



logger = logging.getLogger('instagram')

INSTAGRAM_URL = 'https://www.instagram.com'
LABEL = {
    'like': ['좋아요', 'Like'],
    'unlike': ['좋아요 취소', 'Unlike'],
    'verified': ['인증됨', 'Verified'],
    'pinned': ['고정', 'Pinned'],                     # 고정 게시물 아이콘 이름에 포함되는 말
}
PRIVATE_PHRASE_LIST = ['비공개 계정입니다', 'This account is private', 'This Account is Private']
NOT_FOUND_PHRASE_LIST = ['페이지를 사용할 수 없습니다', "Sorry, this page isn't available"]
# 내 프로필에만 보이는 버튼. 좋아요 목록에 섞인 자기 계정을 거른다
OWN_PROFILE_PHRASE_LIST = ['프로필 편집', 'Edit profile']
BLOCK_PHRASE_LIST = [
    '나중에 다시 시도', 'Try Again Later', '특정 활동을 제한', 'restrict certain activity',
    '자동화된 행동', 'automated behavior', '활동이 제한', '제한되었습니다',
]
# 계정 아이디가 아닌 최상위 경로
RESERVED_PATH_LIST = ['explore', 'p', 'reel', 'reels', 'accounts', 'direct', 'stories', 'about', 'legal', 'developer']
POST_CODE_PATTERN = re.compile(r'instagram\.com/(?:[A-Za-z0-9._]+/)?(?:p|reel)/([A-Za-z0-9_-]+)')
LIKE_COUNT_PATTERN = re.compile(r'(\d[\d,.]*\s*(?:천|만|K|k|M|m)?)')
PAGE_SETTLE_SEC = (2.5, 4.5)
SCROLL_PAUSE_SEC = (1.5, 3.0)
SCROLL_DISTANCE_PX = (500, 900)
LIKE_CONFIRM_SEC = (1.5, 2.5)
MAX_EMPTY_SCROLL = 4
LIKER_DIALOG_TIMEOUT_MS = 8000
LIKER_LOAD_SEC = (2.5, 4.0)                          # 목록 끝을 보인 뒤 다음 목록이 붙기를 기다리는 시간
MAX_LIKER_EMPTY_SCROLL = 6

# 좋아요 누른 사람 목록에서 계정 아이디를 읽는다. 목록은 대화상자 또는 liked_by 페이지(<main>)로 열린다.
# 왼쪽 메뉴(내 프로필 링크 등)는 <main> 밖이라 섞이지 않는다
LIKER_SCRIPT_LIB = '''
const findLikerRoot = () => {
    const dialog = [...document.querySelectorAll('[role="dialog"]')].pop();
    if (dialog) return dialog;
    if (location.pathname.includes('/liked_by')) return document.querySelector('main');
    return null;
};
'''
EXTRACT_LIKER_SCRIPT = '(reservedPathList) => {' + LIKER_SCRIPT_LIB + '''
    const root = findLikerRoot();
    if (!root) return null;
    const handleList = [];
    for (const link of root.querySelectorAll('a[href^="/"]')) {
        const match = (link.getAttribute('href') || '').match(/^\\/([A-Za-z0-9._]+)\\/?$/);
        if (!match || reservedPathList.includes(match[1])) continue;
        if (!handleList.includes(match[1])) handleList.push(match[1]);
    }
    return handleList;
}'''
# 목록의 마지막 계정을 화면 안으로 끌어와 다음 목록을 불러오게 한다(인스타그램은 끝이 보여야 더 불러온다).
# 마우스 휠을 굴릴 위치(마지막 계정의 화면 좌표)를 돌려준다. 목록이 없으면 null
SCROLL_LIKER_SCRIPT = '(reservedPathList) => {' + LIKER_SCRIPT_LIB + '''
    const root = findLikerRoot();
    if (!root) return null;
    const linkList = [...root.querySelectorAll('a[href^="/"]')].filter((link) => {
        const match = (link.getAttribute('href') || '').match(/^\\/([A-Za-z0-9._]+)\\/?$/);
        return match && !reservedPathList.includes(match[1]);
    });
    const lastLink = linkList.pop();
    if (!lastLink) return null;
    lastLink.scrollIntoView({ block: 'end' });
    const rect = lastLink.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: Math.max(rect.top - 20, 10) };
}'''
# 프로필 화면: 비공개·인증 배지·게시글 목록(고정 게시물 표시 포함)
EXTRACT_PROFILE_SCRIPT = '''(label) => {
    const getSvgLabel = (svg) => svg.getAttribute('aria-label') || svg.querySelector('title')?.textContent || '';
    const header = document.querySelector('main header') || document.querySelector('header');
    const isVerified = !!header && [...header.querySelectorAll('svg')].some((svg) => label.verified.includes(getSvgLabel(svg)));
    const postList = [];
    for (const link of document.querySelectorAll('main a[href*="/p/"], main a[href*="/reel/"]')) {
        const match = (link.getAttribute('href') || '').match(/\\/(?:p|reel)\\/([A-Za-z0-9_-]+)/);
        if (!match || postList.some((post) => post.postCode === match[1])) continue;
        const isPinned = [...link.querySelectorAll('svg')].some((svg) => label.pinned.some((word) => getSvgLabel(svg).includes(word)));
        postList.push({ postCode: match[1], isPinned });
    }
    return { isVerified, postList, bodyText: (document.body.innerText || '').slice(0, 3000) };
}'''
# 게시글 화면: 본문 좋아요 버튼은 댓글 좋아요(작은 하트)보다 크다.
# 좋아요 수는 '좋아요 N개' 링크(a[href$="/liked_by/"]) 또는 하트 옆 숫자 버튼(<span role="button">6.9천</span>)이며,
# 누르면 좋아요 누른 사람 목록이 열린다. 숫자 버튼은 좋아요·댓글·리포스트 순이라 하트 뒤 첫 번째가 좋아요 수다
POST_SCRIPT_LIB = '''
const getSvgLabel = (svg) => svg.getAttribute('aria-label') || svg.querySelector('title')?.textContent || '';
const findPostLikeSvg = (label) => [...document.querySelectorAll('svg')].find((svg) => {
    if (![...label.like, ...label.unlike].includes(getSvgLabel(svg))) return false;
    const rect = svg.getBoundingClientRect();
    return rect.width >= 20 && rect.height >= 20;
}) || null;
const COUNT_TEXT_PATTERN = /^\\d[\\d,.]*\\s*(천|만|K|k|M|m)?$/;
const findLikeCountElement = (label) => {
    const likeLink = document.querySelector('a[href$="/liked_by/"]');
    if (likeLink) return likeLink;
    const likeSvg = findPostLikeSvg(label);
    const actionBar = likeSvg ? (likeSvg.closest('section') || likeSvg.parentElement?.parentElement?.parentElement) : null;
    if (!actionBar) return null;
    const likeButton = likeSvg.closest('[role="button"], button');
    return [...actionBar.querySelectorAll('[role="button"], button')].find((el) => {
        if (el === likeButton || el.contains(likeSvg)) return false;
        if (likeButton && !(likeButton.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) return false;
        return COUNT_TEXT_PATTERN.test((el.innerText || '').trim());
    }) || null;
};
'''
EXTRACT_POST_SCRIPT = '([postCode, label]) => {' + POST_SCRIPT_LIB + '''
    const likeSvg = findPostLikeSvg(label);
    const postTime = document.querySelector(`a[href*="/${postCode}"] time[datetime]`) || document.querySelector('time[datetime]');
    const likeCountElement = findLikeCountElement(label);
    const caption = document.querySelector('main h1') || document.querySelector('h1');
    return {
        postedAt: postTime ? postTime.getAttribute('datetime') : null,
        likeCountText: likeCountElement ? (likeCountElement.innerText || '').trim() : '',
        content: caption ? (caption.innerText || '').trim() : '',
        isLiked: !!likeSvg && label.unlike.includes(getSvgLabel(likeSvg)),
        hasLikeButton: !!likeSvg,
    };
}'''
MARK_LIKE_COUNT_SCRIPT = '(label) => {' + POST_SCRIPT_LIB + '''
    const likeCountElement = findLikeCountElement(label);
    if (!likeCountElement) return null;
    likeCountElement.setAttribute('data-lbt-target', 'instagram-like-count');
    return (likeCountElement.innerText || '').trim();
}'''
MARK_LIKE_BUTTON_SCRIPT = '(label) => {' + POST_SCRIPT_LIB + '''
    const likeSvg = findPostLikeSvg(label);
    if (!likeSvg) return null;
    const likeButton = likeSvg.closest('[role="button"], button') || likeSvg.parentElement;
    likeButton.setAttribute('data-lbt-target', 'instagram-like');
    return { label: getSvgLabel(likeSvg) };
}'''



class InstagramProfile(BaseModel):
    handle: str
    is_found: bool = True
    is_own: bool = False                              # 좋아요를 누르는 계정 자신
    is_private: bool = False
    is_verified: bool = False
    latest_post_code: Optional[str] = None            # 고정 게시물을 뺀 가장 최근 게시글



class InstagramPost(BaseModel):
    # 게시글 판정(post_service.judge_post)에 쓰는 필드는 ThreadsPost와 같다
    post_code: str
    handle: str
    display_name: Optional[str] = None
    content: Optional[str] = None
    posted_at: Optional[datetime] = None
    like_count: Optional[int] = None
    is_liked: bool = False
    is_verified: bool = False



def parse_post_code(post_url):
    # 'https://www.instagram.com/p/ABC/', '.../reel/ABC/?igsh=..', '.../{handle}/p/ABC/' → 'ABC'. 아니면 None
    match = POST_CODE_PATTERN.search(post_url or '')

    post_code = None
    if match is not None:
        post_code = match.group(1)

    return post_code



def build_post_url(handle, post_code):
    post_url = f'{INSTAGRAM_URL}/p/{post_code}/'

    return post_url



def build_profile_url(handle):
    profile_url = f'{INSTAGRAM_URL}/{handle}/'

    return profile_url



def build_liker_url(post_code):
    liker_url = f'{INSTAGRAM_URL}/p/{post_code}/liked_by/'

    return liker_url



def parse_like_count(like_count_text):
    # '좋아요 1,234개', '1,234 likes' → 1234. 좋아요 수를 숨긴 글('여러 명이 좋아합니다')은 None
    match = LIKE_COUNT_PATTERN.search(like_count_text or '')

    like_count = None
    if match is not None:
        like_count = parse_count(match.group(1).replace(' ', ''))

    return like_count



def build_instagram_profile(handle, raw_profile):
    body_text = raw_profile['bodyText']
    post_list = raw_profile['postList']
    unpinned_post_list = [post for post in post_list if not post['isPinned']] or post_list

    latest_post_code = None
    if unpinned_post_list:
        latest_post_code = unpinned_post_list[0]['postCode']

    instagram_profile = InstagramProfile(
        handle=handle,
        is_found=not any(phrase in body_text for phrase in NOT_FOUND_PHRASE_LIST),
        is_own=any(phrase in body_text for phrase in OWN_PROFILE_PHRASE_LIST),
        is_private=any(phrase in body_text for phrase in PRIVATE_PHRASE_LIST),
        is_verified=bool(raw_profile['isVerified']),
        latest_post_code=latest_post_code,
    )

    return instagram_profile



class InstagramClient(PlatformClient):
    HOME_URL = INSTAGRAM_URL
    BLOCK_PHRASE_LIST = BLOCK_PHRASE_LIST
    PAGE_SETTLE_SEC = PAGE_SETTLE_SEC



    def check_login(self):
        # 로그인 화면으로 넘어가거나 아이디 입력칸이 보이면 로그인이 풀린 상태다
        self.goto(INSTAGRAM_URL)
        is_login_page = '/accounts/login' in self.page.url
        login_input_count = self.page.locator('input[name="username"]').count()
        if is_login_page or login_input_count > 0:
            raise LoginRequiredError(self.page.url)



    def open_liker_dialog(self, post_code):
        # liked_by 주소로 열리면 그대로 쓰고, 게시글 화면으로 돌아오면 좋아요 수를 눌러 목록을 연다
        self.goto(build_liker_url(post_code))
        handle_list = self.page.evaluate(EXTRACT_LIKER_SCRIPT, RESERVED_PATH_LIST)
        if handle_list:
            logger.info('liker %s: liked_by 주소로 목록이 열렸어요.', post_code)
            return
        logger.info('liker %s: liked_by 주소가 %s로 이동해 좋아요 수 버튼을 찾아요.', post_code, self.page.url)

        if f'/{post_code}' not in self.page.url:
            self.goto(build_post_url(None, post_code))
        like_count_text = self.page.evaluate(MARK_LIKE_COUNT_SCRIPT, LABEL)
        if like_count_text is None:
            logger.warning('liker %s: 좋아요 수 버튼을 찾지 못했어요(좋아요 수를 숨긴 글일 수 있어요).', post_code)
            return

        like_count_element = self.page.locator('[data-lbt-target="instagram-like-count"]').first
        like_count_element.scroll_into_view_if_needed()
        like_count_element.click()
        try:
            self.page.wait_for_selector('[role="dialog"]', timeout=LIKER_DIALOG_TIMEOUT_MS)
        except Exception:
            logger.warning('liker %s: 좋아요 수(%s)를 눌렀지만 목록 창이 열리지 않았어요. 현재 주소: %s', post_code, like_count_text, self.page.url)
            return
        self.pause(PAGE_SETTLE_SEC)
        self.check_risk()
        logger.info('liker %s: 좋아요 수(%s)를 눌러 목록 창을 열었어요.', post_code, like_count_text)



    def collect_liker(self, post_code, max_liker_count):
        # → 원본 게시글에 좋아요를 누른 계정 아이디를 목록 순서대로 최대 max_liker_count개 모은다
        self.open_liker_dialog(post_code)

        liker_handle_list = []
        empty_scroll_count = 0
        while empty_scroll_count < MAX_LIKER_EMPTY_SCROLL and len(liker_handle_list) < max_liker_count:
            handle_list = self.page.evaluate(EXTRACT_LIKER_SCRIPT, RESERVED_PATH_LIST) or []
            new_handle_list = [handle for handle in handle_list if handle not in liker_handle_list]
            liker_handle_list.extend(new_handle_list)
            empty_scroll_count = empty_scroll_count + 1 if not new_handle_list else 0
            logger.info('liker %s: 화면 %s명, 새로 %s명, 누적 %s명', post_code, len(handle_list), len(new_handle_list), len(liker_handle_list))

            wheel_point = self.page.evaluate(SCROLL_LIKER_SCRIPT, RESERVED_PATH_LIST)
            if wheel_point is None:
                break
            self.page.mouse.move(wheel_point['x'], wheel_point['y'])
            self.page.mouse.wheel(0, random.randint(*SCROLL_DISTANCE_PX))
            self.pause(LIKER_LOAD_SEC)
            self.check_risk()

        # 하나도 못 읽으면 진단용으로 화면을 저장한다
        if not liker_handle_list:
            saved_dir = save_page_snapshot(self.page, 'instagram_liker_empty')
            logger.warning('liker %s: 좋아요 누른 사람을 읽지 못해 화면을 저장했어요: %s', post_code, saved_dir)

        liker_handle_list = liker_handle_list[:max_liker_count]

        return liker_handle_list



    def read_profile(self, handle):
        # → 프로필에서 비공개·인증 배지·최신 게시글을 읽는다
        self.goto(build_profile_url(handle))
        raw_profile = self.page.evaluate(EXTRACT_PROFILE_SCRIPT, LABEL)
        instagram_profile = build_instagram_profile(handle, raw_profile)

        return instagram_profile



    def read_post(self, handle, post_code):
        # → 게시글 화면으로 이동해 게시 시각·좋아요 수·좋아요 여부를 읽는다. 좋아요 버튼이 없으면 None
        # 인증 배지는 프로필 단계(post_service.judge_profile)에서 이미 걸렀다
        self.goto(build_post_url(handle, post_code))
        raw_post = self.page.evaluate(EXTRACT_POST_SCRIPT, [post_code, LABEL])

        instagram_post = None
        if raw_post['hasLikeButton']:
            instagram_post = InstagramPost(
                post_code=post_code,
                handle=handle,
                content=raw_post['content'] or None,
                posted_at=parse_posted_at(raw_post['postedAt']),
                like_count=parse_like_count(raw_post['likeCountText']),
                is_liked=bool(raw_post['isLiked']),
            )

        return instagram_post



    def like_in_page(self, post_code):
        # 현재 게시글 화면의 좋아요를 누르고 '좋아요 취소'로 바뀌었는지 확인한다
        before_button = self.page.evaluate(MARK_LIKE_BUTTON_SCRIPT, LABEL)
        if before_button is None:
            return False
        if before_button['label'] in LABEL['unlike']:
            return True

        like_button = self.page.locator('[data-lbt-target="instagram-like"]').first
        like_button.scroll_into_view_if_needed()
        like_button.click()
        self.pause(LIKE_CONFIRM_SEC)
        self.check_risk()

        after_button = self.page.evaluate(MARK_LIKE_BUTTON_SCRIPT, LABEL) or {'label': ''}
        is_liked = after_button['label'] in LABEL['unlike']

        return is_liked



    def like_post(self, handle, post_code):
        # 게시글 화면으로 이동해 좋아요를 누른다. 삭제·비공개 전환된 글이면 버튼이 없어 False
        self.goto(build_post_url(handle, post_code))
        is_liked = self.like_in_page(post_code)

        return is_liked
