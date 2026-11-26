import json
import logging
import random
import re
from datetime import datetime, timezone
from pathlib import Path

import env
from util.handler.platform_exception import ChallengeDetectedError, ActionBlockedError



# ========== worker 브라우저 (로그인 상태를 유지하는 Chromium 프로필)와 플랫폼 클라이언트 공통 동작 ==========



logger = logging.getLogger('browser')

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 900
NAVIGATION_TIMEOUT_MS = 30000
# Meta 계열(Threads·Instagram) 공통 본인 인증·정지 화면 주소
CHALLENGE_URL_PART_LIST = ['/challenge', '/checkpoint', '/accounts/suspended', '/accounts/disabled']
COUNT_UNIT = {'천': 1_000, '만': 10_000, 'K': 1_000, 'k': 1_000, 'M': 1_000_000, 'm': 1_000_000}



def open_browser_context(playwright):
    # 가상 화면(DISPLAY)에 창을 띄워 noVNC로 로그인·진행 상황을 볼 수 있게 한다
    browser_context = playwright.chromium.launch_persistent_context(
        user_data_dir=env.BROWSER_PROFILE_DIR,
        headless=False,
        locale='ko-KR',
        timezone_id='Asia/Seoul',
        no_viewport=True,
        args=[
            '--window-position=0,0',
            f'--window-size={WINDOW_WIDTH},{WINDOW_HEIGHT}',
            '--disable-blink-features=AutomationControlled',
        ],
    )

    return browser_context



def get_main_page(browser_context):
    page = None
    if browser_context.pages:
        page = browser_context.pages[0]
    else:
        page = browser_context.new_page()

    return page



def is_page_alive(page):
    is_alive = False
    try:
        page.title()
        is_alive = not page.is_closed()
    except Exception:
        is_alive = False

    return is_alive



# 화면 구조 진단용 요약: 선택자별 개수와 화면에 있는 aria-label 목록
PAGE_SUMMARY_SCRIPT = '''() => {
    const count = (selector) => document.querySelectorAll(selector).length;
    const labelCount = {};
    for (const el of document.querySelectorAll('[aria-label]')) {
        const label = el.getAttribute('aria-label');
        labelCount[label] = (labelCount[label] || 0) + 1;
    }
    const postLinkList = [...document.querySelectorAll('a[href*="/post/"]')].slice(0, 10).map((a) => ({
        href: a.getAttribute('href'),
        text: (a.innerText || '').slice(0, 40),
        childTagList: [...a.children].map((child) => child.tagName.toLowerCase()),
    }));
    return {
        url: location.href,
        title: document.title,
        count: {
            postLink: count('a[href*="/post/"]'),
            time: count('time'),
            timeWithDatetime: count('time[datetime]'),
            postLinkTime: count('a[href*="/post/"] time'),
            pressableContainer: count('[data-pressable-container]'),
            roleButton: count('[role="button"]'),
            spanDirAuto: count('span[dir="auto"]'),
        },
        labelCount,
        postLinkList,
        bodyText: (document.body.innerText || '').slice(0, 1500),
    };
}'''



def save_page_snapshot(page, name):
    # 화면 HTML·스크린샷·구조 요약을 DEBUG_DIR에 남긴다. 같은 name은 덮어쓴다. 진단용이라 실패해도 실행은 계속한다
    debug_dir = Path(env.DEBUG_DIR)
    saved_dir = None
    try:
        debug_dir.mkdir(parents=True, exist_ok=True)
        page_summary = page.evaluate(PAGE_SUMMARY_SCRIPT)
        page_summary['saved_at'] = datetime.now().isoformat()
        (debug_dir / f'{name}.json').write_text(json.dumps(page_summary, ensure_ascii=False, indent=2), encoding='utf-8')
        (debug_dir / f'{name}.html').write_text(page.content(), encoding='utf-8')
        page.screenshot(path=str(debug_dir / f'{name}.png'), full_page=False)
        saved_dir = str(debug_dir)
    except Exception:
        logger.warning('진단 화면(%s)을 저장하지 못했어요.', name, exc_info=True)

    return saved_dir



def parse_count(count_text):
    # '12', '1,234', '1.2천', '3만', '1.2K', '3M' → 정수. 표시가 없으면 0, 해석할 수 없으면 None
    text = (count_text or '').strip().replace(',', '')
    match = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(천|만|K|k|M|m)?', text)

    count = None
    if text == '':
        count = 0
    elif match is not None:
        unit = COUNT_UNIT.get(match.group(2), 1)
        count = int(float(match.group(1)) * unit)

    return count



def parse_posted_at(posted_at_text):
    # ISO 8601 시각 → timezone-aware datetime. 해석할 수 없으면 None
    posted_at = None
    try:
        posted_at = datetime.fromisoformat(posted_at_text)
    except (TypeError, ValueError):
        posted_at = None
    if posted_at is not None and posted_at.tzinfo is None:
        posted_at = posted_at.replace(tzinfo=timezone.utc)

    return posted_at



class PlatformClient:
    # 플랫폼 화면 자동화 공통 동작. 하위 클래스가 HOME_URL·BLOCK_PHRASE_LIST·PAGE_SETTLE_SEC를 정한다
    HOME_URL = ''
    BLOCK_PHRASE_LIST = []                           # 대화상자에 보이면 활동 제한으로 보는 문구
    PAGE_SETTLE_SEC = (2.0, 4.0)                     # 페이지 이동 뒤 기다리는 시간



    def __init__(self, page):
        self.page = page



    def pause(self, second_range):
        self.page.wait_for_timeout(random.uniform(*second_range) * 1000)



    def goto(self, url):
        self.page.goto(url, wait_until='domcontentloaded', timeout=NAVIGATION_TIMEOUT_MS)
        self.pause(self.PAGE_SETTLE_SEC)
        self.check_risk()



    def check_risk(self):
        # 본인 인증 화면이나 활동 제한 안내가 보이면 예외를 던진다
        current_url = self.page.url
        if any(part in current_url for part in CHALLENGE_URL_PART_LIST):
            raise ChallengeDetectedError(current_url)

        dialog_text = '\n'.join(self.page.locator('[role="dialog"]').all_inner_texts())
        if any(phrase in dialog_text for phrase in self.BLOCK_PHRASE_LIST):
            raise ActionBlockedError(dialog_text[:300])



    def open_home(self):
        # worker 시작 시 noVNC에서 로그인할 수 있게 홈을 띄운다(위험 감지 없이)
        self.page.goto(self.HOME_URL, wait_until='domcontentloaded', timeout=NAVIGATION_TIMEOUT_MS)
