"""기사 제목으로 사고 기사의 성격을 가립니다.

- 종합 기사(roundup): 여러 사고를 한 기사에 모은 글. 특정 사고의 근거나 대표 기사로 쓰지 않습니다.
  예: "11월 12일 오늘의 안전 상황", "광양·순천·진도서 잇단 인명 사고"
- 경영·주가 기사(business): 사고 사실은 맞지만 주가·실적·투자 관점으로 쓴 글. 근거로는 쓰되 대표 기사로는
  사고 경위를 다룬 기사를 먼저 고릅니다. 예: "[특징주] 한솔제지, 또 근로자 사망사고로 주가하락"

'(종합)'은 한 사건의 기사를 갱신했다는 표시라 종합 기사로 보지 않습니다. '잇단 사망사고'처럼 한 회사의 최근
사고를 다루는 제목도 많아 '잇단·잇따라'만으로는 종합 기사로 보지 않습니다.
"""
import re


ROUNDUP_TITLE = re.compile(
    r"오늘의\s*안전|안전\s*상황|사건\s*[·ㆍ]?\s*사고\s*(?:종합|모음)|주요\s*사건"
)
# 제목에 지명 셋 이상을 가운뎃점으로 이어 쓰면 여러 곳의 사고를 모은 기사입니다(예: 광양·순천·진도서).
PLACE_LIST = re.compile(r"[가-힣]{2,4}(?:[·ㆍ][가-힣]{2,4}){2,}(?:서|에서|에)\b")
BUSINESS_TITLE = re.compile(r"\[\s*특징주\s*\]|주가|투자자|증시|시총|실적|주주")


def is_roundup(title):
    """여러 사고를 모은 종합 기사 제목인지 확인합니다."""

    title = title or ""
    return bool(ROUNDUP_TITLE.search(title) or PLACE_LIST.search(title))


def is_business(title):
    """주가·실적·투자 관점의 경영 기사 제목인지 확인합니다."""

    return bool(BUSINESS_TITLE.search(title or ""))


def choose_representative(verified, titles):
    """검증된 기사 중 대표 기사 주소를 고릅니다.

    입력: verified{주소: 검증 점수}, titles{주소: 제목}
    출력: 주소 또는 None. 경영·주가 기사가 아닌 것을 먼저 고르고, 그 안에서는 검증 점수가 높은 기사입니다.
    점수가 같으면 주소 순서로 정해 실행마다 같은 결과가 나옵니다.
    """

    return max(sorted(verified), key=lambda url: (not is_business(titles.get(url)), verified[url]), default=None)
