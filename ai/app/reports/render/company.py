"""보고 대상일 근거를 출처별 네 칸에 모은 전사 안전보건 일일 브리핑 HTML을 만듭니다."""
import os
import re
from base64 import b64encode
from html import escape

from app.reports.daily.evidence import NEWS_FEEDS, VERDICT_FEED
from app.reports.render.common import (
    COMPANY_LOGO_PATH,
    COMPANY_STYLE_PATH,
    GROUP_ORDER,
    SECTION_FEEDS,
    _day,
    _document,
    _evidence_siren_id,
    _link,
    _newest_first,
    _safe_http_url,
    _siren_url,
    check_siren_url_template,
)


COMPANY_SECTIONS = {
    "news": "중대재해 뉴스",
    "siren": "사이렌",
    "law": "법령",
    "moel": "고용노동부 소식",
}
COMPANY_SECTION_FEEDS = {
    "KOSHA_SIRENS": "siren",
    **dict.fromkeys(NEWS_FEEDS, "news"),
    VERDICT_FEED: "news",
    **{feed: "law" for feed, section in SECTION_FEEDS.items() if section == "law"},
    "MOEL_PRESS": "moel",
    "MOEL_ACCIDENT_INVESTIGATION": "moel",
}
DEFAULT_ARCHIVE_URL = "https://u2-3.skala-us.com/#news"
# 칸마다 서비스 수집 소식(content.content_type)의 종류입니다. 프론트는 '#news/종류/content_id'로 그 소식 상세를 엽니다.
COMPANY_CONTENT_TYPES = {"news": "NEWS", "siren": "SIREN", "law": "LAW", "moel": "MOEL"}
# 고용노동부 보도자료는 고용·직업훈련 소식이 대부분이라, 배정 규칙에 걸렸거나 제목이 안전보건 소식인 것만 싣습니다.
SAFETY_TITLE = re.compile(r"(?<!사회)안전|산재|산업재해|재해|보건|건강(?!보험)|위험|사고|추락|질식|끼임|한파|폭염|한랭|온열"
                          r"|방지장치|방호장치|고소작업대|크레인|지게차|비계|밀폐공간|화학물질|유해물질|불시점검|패트롤")
# 공공기관 감사(監査) 협약은 제목에 '안전'이 들어가도 안전보건 소식이 아닙니다.
NON_SAFETY_TITLE = re.compile(r"감사")


def company_section(record):
    """전사 브리핑에서 이 근거가 들어갈 칸. 싣지 않는 근거는 None입니다."""

    code = COMPANY_SECTION_FEEDS.get(record.get("feed"))
    routes = record.get("suggested_routes")

    # 배정 규칙 결과가 없는 예전 reports.json은 판단하지 않고 그대로 싣습니다.
    if record.get("feed") == "MOEL_PRESS" and routes is not None and not routes \
            and not (SAFETY_TITLE.search(title := record.get("title") or "") and not NON_SAFETY_TITLE.search(title)):
        return None

    return code


SIREN_DATE_PREFIX = re.compile(
    r"^(?:(?:[‘’']?\d{2,4}년\s*)?\d{1,2}월\s*\d{1,2}일|\d{4}-\d{2}-\d{2})"
    r"(?:\s*\([^)]{1,5}\))?(?:\s*\d{1,2}(?::\d{2}|시(?:\s*\d{1,2}분)?)\s*경?)?"
    r"\s*[,.:]?\s*"
)


def _company_excerpt(text, *, limit=240, truncate=False):
    """첫 문장을 뽑고, 요청하면 긴 문장을 어절 단위로 줄입니다."""

    lines = (re.sub(r"^(?:[가-하]|\d+)\.(?:\s+|$)", "", line.strip()) for line in text.splitlines())
    line = next((line for line in lines if line), "")
    sentence = re.split(r"(?<=[가-힣][.!?])\s+", line, maxsplit=1)[0]

    if truncate:
        sentence = " ".join(sentence.split())

    if len(sentence) <= limit:
        return sentence

    if not truncate:
        return ""

    cut = sentence[:limit - 1]
    return (cut.rsplit(" ", 1)[0] or cut).rstrip(",·") + "…"


def _company_siren_title(title, record):
    """짧은 기존 제목을 유지하고, 파일명이나 긴 제목은 작업·설비와 재해유형으로 구성합니다."""

    if (len(title) <= 32 and title != COMPANY_SECTIONS["siren"]
            and not re.match(r"^(?:\(\d+\)\s*)?중대재해\s*발생\s*알림", title)):
        return title

    description = SIREN_DATE_PREFIX.sub("", " ".join((record.get("description") or "").split()))
    equipment = record.get("cause_object")
    accident_type = (record.get("accident_type") or "").split("(")[0].strip()
    event = {"떨어짐": "추락", "무너짐": "붕괴"}.get(accident_type, accident_type)
    if event and (f"{event} 추정" in title or f"{event} 추정" in description):
        event += " 추정"

    context, separator, _ = description.partition(" 중 ")

    if separator and event:
        context = re.split(r"에서\s+", context)[-1]
        context = re.sub(r"^(?:재해자|작업자|근로자)가\s+", "", context)
        context = re.sub(r"(?: 작업)?(?:을|를) 위해 이동$", "", context)
        context = re.sub(r"\(옹벽\)", "", context)

        if 0 < len(context) <= 23:
            return f"{context} 중 {event} 사고"

    if equipment and len(equipment) <= 23 and event:
        if event == "맞음":
            return f"{equipment}에 맞은 사고"

        return f"{equipment} {event} 사고"

    if event:
        region = record.get("region") or ""
        return " ".join(part for part in (region, event, "사고") if part)

    return "중대재해 사고"


def _company_law_kind(record):
    if record["feed"] == "MOEL_REVISION":
        return "최근 제·개정"

    if record["feed"] == "MOEL_INSTRUCTION":
        return "훈령·예규·고시"

    kind = record.get("notice_kind") or ""
    title = record.get("title") or ""

    for value in ("입법", "행정"):
        if kind == value or f"{value}예고" in title:
            return f"{value}예고"

    return "입법·행정예고"


def _content_url(archive_url, code, record):
    """소식 한 건을 여는 주소입니다.

    입력: 수집 소식 주소(예: https://…/#news), 칸 코드(news·siren·law·moel), 근거 레코드
    출력: content_id가 있으면 서비스 상세 주소('#news/LAW/123'), 없으면 원문 주소, 원문도 쓸 수 없으면 수집 소식 주소
    수집 소식 주소만 주면 사용자가 마지막에 보던 탭이 열려 사람마다 다른 소식으로 가므로, 소식을 꼭 집어 엽니다.
    """

    content_id = record.get("content_id")

    if isinstance(content_id, int) and not isinstance(content_id, bool) and content_id > 0:
        return f"{archive_url.rstrip('/')}/{COMPANY_CONTENT_TYPES[code]}/{content_id}"

    source_url = record.get("source_url")
    return source_url if _safe_http_url(source_url) else archive_url


def _company_panel(code, title, entries, scale, archive_url, siren_template):
    rows = []

    for key, (_, item, record) in entries:
        url = _content_url(archive_url, code, record)
        item_title = item["title"]
        facts = item.get("facts") or record.get("description") or record.get("major_changes") or record.get("body_excerpt") or ""
        kind = f'<span class="company-kind">{_company_law_kind(record)}</span>' if code == "law" else ""
        date_line = ""

        if code == "siren":
            item_title = _company_siren_title(item_title, record)
            url = _siren_url(siren_template, _evidence_siren_id(key), url)
            facts = SIREN_DATE_PREFIX.sub("", facts.strip())
            accident_day, clock = record.get("accident_date"), record.get("accident_time")

            if accident_day:
                moment = _day(accident_day, year=True).rstrip(".") + (f" {clock[:5]}" if clock else "")
                date_line = f'<span class="company-accident-date">사고일 {escape(moment)}</span> '

        summary = _company_excerpt(facts, limit=120, truncate=True)

        if code == "siren":
            summary = re.sub(r"\b(사망|부상)(?:[.。])?$", r"\1했다.", summary)

        detail = f'<p class="company-summary">{date_line}{escape(summary)}</p>' if date_line or summary else ""
        rows.append(f'<li><h3>{kind}{_link(url, item_title)}</h3>{detail}</li>')

    body = f'<ul class="company-items">{"".join(rows)}</ul>' if rows else '<p class="company-empty">새 소식 없음</p>'
    return f"""
    <section class="company-section-{code}" aria-labelledby="{code}-title">
      <h2 id="{code}-title">{title} <span>{len(entries)}건</span></h2>
      <div class="company-meter" aria-hidden="true"><span style="width: {len(entries) / scale:.2%}"></span></div>
      {body}
    </section>"""


def render_index(bundle, *, siren_url=None):
    """보고 대상일에 게시된 근거를 출처별 네 칸에 모아 전사 브리핑을 만듭니다."""

    siren_template = check_siren_url_template(siren_url)
    archive_url = os.getenv("REPORT_ARCHIVE_URL")

    if not _safe_http_url(archive_url):
        archive_url = DEFAULT_ARCHIVE_URL
    evidence = bundle["evidence"]
    period = bundle["period"]
    combined = {code: {} for code in COMPANY_SECTIONS}

    for report in bundle["reports"].values():
        for rank, group in enumerate(GROUP_ORDER):
            for item in report[group]:
                key = item["evidence_id"]
                record = evidence[key]

                if record.get("published_date") != period["end"]:
                    continue

                code = company_section(record)

                if code is None:
                    continue

                entries = combined[code]
                previous = entries.get(key)

                # 같은 소식은 한 번만 싣고, 주 담당 분야에서 검토한 요약을 우선합니다.
                if previous is None or rank < previous[0]:
                    entries[key] = (rank, item, record)

    for key, record in evidence.items():
        code = company_section(record)

        if code is None or record.get("published_date") != period["end"] or key in combined[code]:
            continue

        summary = record.get("description") or record.get("major_changes") or record.get("body_excerpt")
        combined[code][key] = (len(GROUP_ORDER), {"title": record.get("title") or COMPANY_SECTIONS[code],
                                                 "facts": summary}, record)

    panels = []
    scale = max(1, *(len(entries) for entries in combined.values()))
    total = sum(len(entries) for entries in combined.values())

    for code, title in COMPANY_SECTIONS.items():
        ordered = _newest_first(combined[code].items(), lambda pair: pair[1][2], lambda pair: pair[0], code)
        panels.append(_company_panel(code, title, ordered, scale, archive_url, siren_template))

    target_date = _day(period["end"], year=True)
    issue_date = _day(period["as_of"], year=True)
    title = "안전보건 일일 브리핑"
    logo = b64encode(COMPANY_LOGO_PATH.read_bytes()).decode("ascii")
    return _document(title, f"""
<main class="report-company" aria-labelledby="report-title">
  <header>
    <div>
      <h1 id="report-title">{title}</h1>
      <p>{target_date} 수집 소식 <strong>{total}건</strong> <span>·</span> 발행일 {issue_date}</p>
    </div>
    <img class="company-logo" src="data:image/svg+xml;base64,{logo}" alt="SK텔레콤">
  </header>
  <div class="company-panels">{"".join(panels)}</div>
</main>""", style_path=COMPANY_STYLE_PATH)


