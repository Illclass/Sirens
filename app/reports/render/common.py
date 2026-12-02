"""맞춤 리포트와 전사 브리핑이 함께 쓰는 경로·섹션 정의와 HTML 도우미입니다."""
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import quote, urlsplit

from app.reports.daily.evidence import NEWS_FEEDS, VERDICT_FEED


STYLE_PATH = Path(__file__).with_name("report.css")
COMPANY_STYLE_PATH = STYLE_PATH.with_name("company_report.css")
# SK텔레콤 CI/BI 페이지에서 제공하는 원본 CI입니다.
COMPANY_LOGO_PATH = STYLE_PATH.with_name("sk_telecom.svg")
FONT_DIR = STYLE_PATH.with_name("fonts")
SIREN_ID_FIELD = "{siren_id}"
SIREN_URL_ENV = "REPORT_SIREN_URL_TEMPLATE"
# 리포트 섹션(출처 기준). 현장 사고는 사고일·시각 최신순이고, 관련 보도·최근 비슷한 사고는 각 사고 항목 안에 붙입니다.
SECTIONS = {
    "incident": "현장 사고",
    "law": "법령·제도 변경",
    "verdict": "판결",
    "policy": "고용노동부 보도자료",
}
SECTION_FEEDS = {
    "KOSHA_SIRENS": "incident", "MOEL_ACCIDENT_INVESTIGATION": "incident",
    "MOEL_REVISION": "law", "MOEL_LAWMAKING": "law", "MOEL_INSTRUCTION": "law",
    **dict.fromkeys(NEWS_FEEDS, "incident"), VERDICT_FEED: "verdict",
}
GROUP_ORDER = ("primary", "references", "review")


def published_domains(bundle):
    """담당자 리포트를 만들 분야. 주요·참고 항목이 있는 분야만 리포트(HTML·PDF·CUSTOM 행)를 만듭니다.

    마감 알림이나 검토 후보만 있는 날은 새 소식이 없으므로 리포트를 만들지 않습니다.
    둘 다 새 소식이 있는 날의 리포트에 함께 실리고, 마감 임박은 홈 AI 요약에서도 알립니다.
    """

    return [domain for domain, report in bundle["reports"].items()
            if report["primary"] or report["references"]]


def _day(value, *, year=False):
    return date.fromisoformat(value).strftime("%Y. %m. %d." if year else "%m. %d.")


def _safe_http_url(url):
    try:
        parsed = urlsplit(url or "")
        return parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password
    except ValueError:
        return False


def _link(url, title):
    safe_title = escape(title)

    if not _safe_http_url(url):
        return safe_title

    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{safe_title}</a>'


def _document(title, article, *, style_path=STYLE_PATH):
    style = style_path.read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>{style}</style>
</head>
<body>
{article}
</body>
</html>
"""


def check_siren_url_template(template):
    """프론트엔드 사이렌 상세 URL 규칙을 확인합니다.

    입력: '{siren_id}'를 포함한 http(s) URL 규칙 또는 빈 값
    출력: 사용할 규칙(빈 값이면 None). 규칙이 잘못되면 ValueError를 냅니다.
    """

    if not template:
        return None

    try:
        parsed = urlsplit(template.replace(SIREN_ID_FIELD, "id"))
    except ValueError:
        parsed = None

    if (SIREN_ID_FIELD not in template or parsed is None
            or parsed.scheme not in {"http", "https"} or not parsed.hostname):
        raise ValueError(f"사이렌 상세 URL 규칙은 {SIREN_ID_FIELD}를 포함한 http(s) 주소여야 합니다.")

    return template


def _siren_url(template, siren_id, fallback):
    """규칙이 있으면 프론트엔드 상세 화면, 없으면 KOSHA 원본 주소를 반환합니다."""

    if template and siren_id:
        return template.replace(SIREN_ID_FIELD, quote(str(siren_id), safe=""))

    return fallback


def _evidence_siren_id(key):
    return key.removeprefix("siren:") if key.startswith("siren:") else None


# 담당자·시점을 정해 일을 배정하는 필드는 리포트에 싣지 않습니다(routing.json v14부터 생성하지 않음).
# 그 전에 만든 reports.json을 다시 그려도 빠지도록 렌더링에서도 거릅니다.
def _newest_first(items, record_of, key_of, code):
    """섹션 안의 항목을 최신순으로 정렬합니다. 같은 값이면 근거 ID 순서입니다.

    현장 사고·사이렌·뉴스는 사고일·시각, 그 외 섹션은 게시일을 기준으로 합니다.
    """

    def moment(item):
        record = record_of(item)

        if code in {"incident", "siren", "news"}:
            return record.get("accident_date") or record.get("published_date") or "", record.get("accident_time") or ""

        return record.get("published_date") or "", ""

    return sorted(sorted(items, key=key_of), key=moment, reverse=True)


