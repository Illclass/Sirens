"""보고 대상일 근거를 출처별 네 칸에 모은 전사 안전보건 일일 브리핑 HTML을 만듭니다."""
import re
from base64 import b64encode
from html import escape

from app.reports.evidence import NEWS_FEEDS
from app.reports.render_common import (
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
    "siren": "사이렌",
    "news": "중대재해 뉴스",
    "law": "법령·제도 동향",
    "moel": "고용노동부 신규소식",
}
COMPANY_SECTION_FEEDS = {
    "KOSHA_SIRENS": "siren",
    **dict.fromkeys(NEWS_FEEDS, "news"),
    **{feed: "law" for feed, section in SECTION_FEEDS.items() if section == "law"},
    "MOEL_PRESS": "moel",
    "MOEL_ACCIDENT_INVESTIGATION": "moel",
}


SIREN_DATE_PREFIX = re.compile(
    r"^(?:(?:[‘’']?\d{2,4}년\s*)?\d{1,2}월\s*\d{1,2}일|\d{4}-\d{2}-\d{2})"
    r"(?:\s*\([^)]{1,5}\))?(?:\s*\d{1,2}(?::\d{2}|시(?:\s*\d{1,2}분)?)\s*경?)?"
    r"\s*[,.:]?\s*"
)


def _company_excerpt(text):
    """첫 문장을 사용하고, 한 칸에 담기 어려운 문장은 원문 링크로 이어 줍니다."""

    lines = (re.sub(r"^(?:[가-하]|\d+)\.(?:\s+|$)", "", line.strip()) for line in text.splitlines())
    line = next((line for line in lines if line), "")
    sentence = re.split(r"(?<=[가-힣][.!?])\s+", line, maxsplit=1)[0]
    return sentence if len(sentence) <= 240 else ""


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


def _company_siren_details(record):
    image = record.get("source_image_url")
    source = record.get("source_url") or ""

    if not image and "portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?" in source:
        image = source  # 기존 reports.json에는 카드의 URL이 source_url에만 들어 있습니다.

    image_markup = (f'<a class="company-siren-image" href="{escape(image, quote=True)}" '
                    f'target="_blank" rel="noopener noreferrer">'
                    f'<img src="{escape(image, quote=True)}" alt="중대재해 사이렌 원본 카드"></a>'
                    if _safe_http_url(image) else "")
    news = {}

    for article in record.get("related_news", []):
        label = " · 대표 기사" if article.get("relation_type") == "REPRESENTATIVE_NEWS" else ""
        news.setdefault(article["source_url"], _link(article["source_url"], article["title"] + label))

    laws = []

    for law in record.get("related_laws", []):
        title = " ".join(part for part in (law["law_name"], law["article_number"], law.get("article_title")) if part)
        basis = " · 예방 참고" if law.get("basis") == "related_work" else ""
        laws.append(_link(law["source_url"], title + basis))

    notes = "".join(f'<div class="company-references"><h4>{heading}</h4>'
                    f'<ul>{"".join(f"<li>{link}</li>" for link in links)}</ul></div>'
                    for heading, links in (("관련 뉴스", tuple(news.values())), ("관련 법령", laws)) if links)
    return image_markup + notes


def _company_panel(code, title, entries, siren_template):
    rows = []

    for key, (_, item, record) in entries:
        url = record.get("source_url")
        supporting = ""
        kind = ""
        item_title = item["title"]
        date_line = ""
        facts = item["facts"] or ""

        if code == "siren":
            item_title = _company_siren_title(item_title, record)
            url = _siren_url(siren_template, _evidence_siren_id(key), url)
            supporting = _company_siren_details(record)
            facts = SIREN_DATE_PREFIX.sub("", facts.strip())
            accident_day, clock = record.get("accident_date"), record.get("accident_time")

            if accident_day:
                moment = _day(accident_day, year=True).rstrip(".")

                if clock:
                    moment += " " + clock[:5]

                date_line = f'<p class="company-accident-date">사고일 {escape(moment)}</p>'
        elif code == "law":
            kind = f'<p class="company-kind">{_company_law_kind(record)}</p>'

        summary = _company_excerpt(facts)

        if code == "siren":
            summary = re.sub(r"\b(사망|부상)(?:[.。])?$", r"\1했다.", summary)

        detail = f'<p>{escape(summary)}</p>' if summary else ""
        rows.append(f'<li>{kind}<h3>{_link(url, item_title)}</h3>{date_line}{detail}{supporting}</li>')

    body = f'<ul class="company-items">{"".join(rows)}</ul>' if rows else '<p class="company-empty">새 소식 없음</p>'
    return f"""
    <section aria-labelledby="{code}-title">
      <h2 id="{code}-title">{title} <span>{len(entries)}건</span></h2>
      {body}
    </section>"""


def render_index(bundle, *, siren_url=None):
    """보고 대상일에 게시된 근거를 출처별 네 칸에 모아 전사 브리핑을 만듭니다."""

    siren_template = check_siren_url_template(siren_url)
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

                code = COMPANY_SECTION_FEEDS.get(record["feed"])

                if code is None:
                    continue

                entries = combined[code]
                previous = entries.get(key)

                # 같은 소식은 한 번만 싣고, 주 담당 분야에서 검토한 요약을 우선합니다.
                if previous is None or rank < previous[0]:
                    entries[key] = (rank, item, record)

    for key, record in evidence.items():
        code = COMPANY_SECTION_FEEDS.get(record["feed"])

        if code is None or record.get("published_date") != period["end"] or key in combined[code]:
            continue

        summary = record.get("description") or record.get("major_changes") or record.get("body_excerpt")
        combined[code][key] = (len(GROUP_ORDER), {"title": record.get("title") or COMPANY_SECTIONS[code],
                                                 "facts": summary}, record)

    panels = []

    for code, title in COMPANY_SECTIONS.items():
        ordered = _newest_first(combined[code].items(), lambda pair: pair[1][2], lambda pair: pair[0], code)
        panels.append(_company_panel(code, title, ordered, siren_template))

    target_date = _day(period["end"], year=True)
    issue_date = _day(period["as_of"], year=True)
    title = "안전보건 일일 브리핑"
    logo = b64encode(COMPANY_LOGO_PATH.read_bytes()).decode("ascii")
    return _document(title, f"""
<main class="report-company" aria-labelledby="report-title">
  <header>
    <div>
      <h1 id="report-title">{title}</h1>
      <p>보고 대상일 {target_date} <span>·</span> 발행일 {issue_date}</p>
    </div>
    <img class="company-logo" src="data:image/svg+xml;base64,{logo}" alt="SK텔레콤">
  </header>
  <div class="company-panels">{"".join(panels)}</div>
</main>""", style_path=COMPANY_STYLE_PATH)


