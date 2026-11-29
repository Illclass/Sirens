"""검증된 보고서를 흰 배경 공문서 양식의 HTML로 만듭니다."""
import json
import re
from base64 import b64encode
from functools import lru_cache
from datetime import date
from html import escape
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit

from app.reports.allocation import analysis_order
from app.reports.evidence import NEWS_FEEDS, VERDICT_FEED, load_routing
from app.reports.pages import estimate_pages


STYLE_PATH = Path(__file__).with_name("report.css")
COMPANY_STYLE_PATH = STYLE_PATH.with_name("company_report.css")
# SK텔레콤 CI/BI 페이지에서 제공하는 원본 CI입니다.
COMPANY_LOGO_PATH = STYLE_PATH.with_name("sk_telecom.svg")
FONT_DIR = STYLE_PATH.with_name("fonts")
SIREN_ID_FIELD = "{siren_id}"
SIREN_URL_ENV = "REPORT_SIREN_URL_TEMPLATE"
# 리포트 섹션(출처 기준). 현장 사고는 사고일·시각 최신순이고, 관련 보도·과거 유사 사고는 각 사고 항목 안에 붙입니다.
SECTIONS = {
    "incident": "현장 사고",
    "law": "법령·제도 변경",
    "verdict": "판결·수사",
    "policy": "고용노동부 보도자료",
}
SECTION_FEEDS = {
    "KOSHA_SIRENS": "incident", "MOEL_ACCIDENT_INVESTIGATION": "incident",
    "MOEL_REVISION": "law", "MOEL_LAWMAKING": "law", "MOEL_INSTRUCTION": "law",
    **dict.fromkeys(NEWS_FEEDS, "incident"), VERDICT_FEED: "verdict",
}
GROUP_ORDER = ("primary", "references", "review")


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


def _deadline(record):
    """의견 제출 마감일입니다. 원문에 시각이 있는 자료와 없는 자료가 섞여 있어 날짜만 통일해 표시합니다."""

    day = record["opinion_end_date"]
    return f'<time datetime="{escape(day, quote=True)}">{escape(_day(day))}</time>'


def _citations(item, record, domain, analysis=None):
    is_siren = record["feed"] == "KOSHA_SIRENS"
    label = "KOSHA 중대재해 사이렌 · 사고 개요 및 예방대책" if is_siren else "고용노동부 원문"

    if record["feed"] in (*NEWS_FEEDS, VERDICT_FEED):
        label = "언론사 원문"

    if record.get("notice_number"):
        label += f' · {record["notice_number"]}'

    cited_sources = {
        citation["source"]
        for field in ("fact_citations", "action_citations")
        for citation in item[field]
    }
    attachments = {}

    for chunk in sorted(record["chunks"], key=lambda item: item.get("page_start") or 0):
        url = chunk.get("attachment_url")

        if chunk["chunk_id"] not in cited_sources or not url:
            continue

        pages = attachments.setdefault(url, [])
        start, end = chunk.get("page_start"), chunk.get("page_end")

        if start:
            page = f"{start}~{end}쪽" if end and end != start else f"{start}쪽"

            if page not in pages:
                pages.append(page)

    source_url = record["source_url"]
    source_pages = attachments.pop(source_url, [])
    citations = [_link(source_url, " · ".join([label, *source_pages]))]
    citations.extend(
        _link(url, " · ".join(["첨부 원문", *pages])) for url, pages in attachments.items()
    )
    listed = {source_url, *attachments}

    if domain == "M6" and is_siren:
        article = next(
            (news for news in record["related_news"] if news["relation_type"] == "REPRESENTATIVE_NEWS"),
            None,
        )

        if article and article["source_url"] not in listed:
            article_label = "대표 기사 본문 인용" if "representative_news" in cited_sources else "관련 보도"
            citations.append(f"{article_label} · " + _link(article["source_url"], article["title"]))
            listed.add(article["source_url"])

    # 심층 분석·개정 영향이 인용한 문서(재해조사보고서, 검증 기사, 고시 등)도 같은 근거 목록에 둡니다.
    for source in (analysis or {}).get("sources", {}).values():
        url = source.get("source_url")

        if url and url not in listed:
            listed.add(url)
            citations.append(_link(url, _source_name(source["title"])))

    return "".join(f"<li>{citation}</li>" for citation in citations), listed


def _related_laws(record):
    groups = {}

    for law in record.get("related_laws", []):
        key = law["law_name"], law["version_effective_date"], law.get("version_url")
        label = " · ".join(part for part in (law["article_number"], law.get("article_title")) if part)
        groups.setdefault(key, []).append(f'<li>{_link(law["source_url"], label)}</li>')

    if not groups:
        return ""

    blocks = []

    for (law_name, effective_date, version_url), articles in groups.items():
        version = ""

        if version_url:
            version_label = f"{_day(effective_date, year=True)} 시행본"
            version = f'<span class="report-law-version">{_link(version_url, version_label)}</span>'

        blocks.append(f"""
        <div class="report-law-group">
          <p class="report-law-heading"><strong>{escape(law_name)}</strong>{version}</p>
          <ul>{"".join(articles)}</ul>
        </div>""")

    # 근거와 같은 두 열 행: 왼쪽 '관련 법령', 오른쪽 법령별 조문 목록
    return f'<dt>관련 법령</dt><dd class="report-laws">{"".join(blocks)}</dd>'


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
ASSIGNMENT_LABELS = {"할 일", "확인 담당·시점"}


def _action_rows(item, ai_tag, checks):
    """분야별 필드를 본문 행에 바로 표시합니다."""

    if not item.get("details"):
        return f'<dt>확인·조치</dt><dd>{escape(item["action"])}{ai_tag}{checks}</dd>'

    details = [detail for detail in item["details"] if detail["label"] not in ASSIGNMENT_LABELS]

    return "".join(
        f"<dt>{escape(detail['label'])}</dt><dd>{escape(detail['text'])}{ai_tag if index == 0 else ''}</dd>"
        for index, detail in enumerate(details)
    )


def _list(lines):
    lines = [line for line in lines if line]

    if not lines:
        return ""

    if len(lines) == 1:
        return lines[0]

    return '<ul class="report-findings">' + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"


def _source_name(title):
    """근거 제목에서 문서 이름만 남깁니다. 예: '시행규칙 개정 · 신구조문대비표 p.3' → '시행규칙 개정', '검증 기사 · 제목' → '제목'."""

    title = title.split(" p.")[0]

    if title.startswith("검증 기사 · "):
        return title.removeprefix("검증 기사 · ")

    return title.rsplit(" · ", 1)[0]


def _requirement(text):
    """조문 요구사항에서 검증용 '조문 원문' 인용을 뺀 설명 부분입니다(원문은 분석 근거 링크와 reports.json에 남음)."""

    return " ".join(text.split("조문 원문")[0].split()).rstrip(" .:") + "."


# 심층 분석 분량. 문장은 자르지 않고 보여줄 항목 수만 줄입니다. None은 전부입니다.
ANALYSIS_DETAIL = {
    "full": {"causes": None, "rules": None, "rule_text": "full", "similar": 3, "stats": None,
             "changes": None, "before": True, "effective": None, "obligations": None,
             "background": None, "applies_to": None, "penalties": None, "related_rules": None, "issues": None,
             "trends": None, "history": None},
    "standard": {"causes": 2, "rules": 4, "rule_text": "requirement", "similar": 2, "stats": 1,
                 "changes": 5, "before": False, "effective": 2, "obligations": 4,
                 "background": 1, "applies_to": 1, "penalties": 2, "related_rules": 2, "issues": 2,
                 "trends": 2, "history": 2},
    "brief": {"causes": 1, "rules": 4, "rule_text": "name", "similar": 1, "stats": 1,
              "changes": 3, "before": False, "effective": 2, "obligations": 3,
              "background": 1, "applies_to": 1, "penalties": 1, "related_rules": 0, "issues": 1,
              "trends": 1, "history": 1},
}


def _lines(head, *labeled):
    """한 항목을 줄 단위로 씁니다. 첫 줄은 머리(사례명·조문·조항), 다음 줄부터 '공통점', '현행' 같은 작은 표지와 내용입니다.

    입력: head(이미 escape한 HTML), labeled[(표지, escape한 내용)]. 내용이 빈 줄은 생략합니다.
    """

    lines = [f'<p class="report-line-head">{head}</p>'] if head else []
    lines.extend(f'<p class="report-line-sub"><span class="report-sub-label">{label}</span><span>{text}</span></p>'
                 for label, text in labeled if text)
    return "".join(lines)


PERIOD_START = re.compile(r"(?:[,，:：])\s*(?=(?:\d{4}[-.]\s?\d{1,2}[-.]\s?\d{1,2}|\d{4}년))")
SENTENCE_END = re.compile(r"(?<=[가-힣]\.)\s+")


def _statistics_lines(text):
    """통계 문장을 기간마다 한 줄로 나눕니다. 예: '…13명, 2024-01-01~…' → 기간별 줄, 덧붙인 설명 문장은 따로 한 줄."""

    lines = [part.strip() for sentence in SENTENCE_END.split(text) for part in PERIOD_START.split(sentence)]
    return "".join(f"<p>{escape(line)}</p>" for line in lines if line)


def _analysis_rows(analysis, domain, ai_tag, detail="standard"):
    """조사 에이전트의 심층 분석(사고) 또는 개정 영향(법령) 행입니다.

    detail(full·standard·brief)에 따라 보여줄 항목 수만 달라지고, 각 항목의 문장은 그대로 씁니다.
    분석이 인용한 문서 링크는 항목의 '근거' 행에 합칩니다.
    """

    if not analysis or detail is None:
        return ""

    spec = ANALYSIS_DETAIL[detail]
    result = analysis["result"]

    def take(items, key):
        return items if spec[key] is None else items[:spec[key]]

    if analysis["kind"] == "incident":
        title = "심층 분석"

        def rule(item):
            if spec["rule_text"] == "name":
                return escape(item["rule"])

            return _lines(escape(item["rule"]), ("요구", escape(_requirement(item["requirement"]))),
                          ("이 사고", escape(item["relevance"]) if spec["rule_text"] == "full" else ""))

        rows = [
            ("원인 추정", [escape(item["text"]) for item in take(result["suspected_causes"], "causes")]),
            ("적용 기준", [rule(item) for item in take(result["applicable_rules"], "rules")]),
            ("유사 사례", [_lines(escape(item["case"]), ("공통점", escape(item["common"])), ("차이점", escape(item["different"])))
                          for item in take(result["similar_cases"], "similar")]),
            ("관련 통계", [_statistics_lines(item["text"]) for item in take(result["statistics"], "stats")]),
            # 예전 분석 결과에는 최근 추세·과거 기록이 없으므로 빈 목록으로 봅니다.
            ("최근 추세", [escape(item["text"]) for item in take(result.get("trends", []), "trends")]),
            ("과거 기록", [escape(item["text"]) for item in take(result.get("history", []), "history")]),
        ]
    else:
        title = "개정 영향"

        def change(item):
            before = escape(item["before"]) if spec["before"] and item["before"] else ""
            return _lines(escape(item["what"]), ("현행", before), ("개정", escape(item["after"])),
                          ("실무 의미", escape(item.get("meaning") or "")))

        def texts(key):
            # 예전 분석 결과에는 개정 이유·적용 대상·제재·관련 규정·쟁점이 없으므로 빈 목록으로 봅니다.
            return [escape(item["text"]) for item in take(result.get(key, []), key)]

        # 분야별 영향은 확인·조치의 '업무 영향'으로 보여주므로 여기서는 개정 자체의 분석만 둡니다.
        rows = [
            ("개정 이유", texts("background")),
            ("적용 대상", texts("applies_to")),
            ("바뀐 내용", [change(item) for item in take(result["changes"], "changes")]),
            ("새 의무", [f"[{escape(item['category'])}] {escape(item['text'])}" for item in take(result["obligations"], "obligations")]),
            ("위반 시 제재", texts("penalties")),
            ("함께 볼 규정", texts("related_rules")),
            ("개정 이력", texts("history")),
            ("시행·기한", [escape(item["text"]) for item in take(result["effective"], "effective")]),
            ("검토 쟁점", texts("issues")),
        ]

    # 확인하지 못한 점(gaps)과 비교 근거, 재발 방지는 화면에 싣지 않고 reports.json의 analyses에 남깁니다.
    # 재발 방지는 리포트 초안의 감소대책·할 일과, 인용 문서는 '근거' 행과 겹치기 때문입니다.
    body = "".join(f"<dt>{label}</dt><dd>{_list(lines)}</dd>" for label, lines in rows if any(lines))
    return f'<dt class="report-group">{title}{ai_tag}</dt>{body}' if body else ""


def _entry(item, record, domain, anchor, group, *, title_url=None, analysis=None, analysis_detail="standard", compact=False,
           siren_template=None):
    title = _link(title_url, item["title"]) if title_url else escape(item["title"])
    label = '<span class="review-label">· 검토 후보</span>' if group == "review" else ""

    # 모델이 쓰지 않은 원문 기반 항목(generated=False)에는 'AI 제안'을 붙이지 않습니다.
    ai_tag = ' <span class="report-ai-tag">AI 제안</span>' if item.get("generated", True) else ""
    own_impacts = [impact for impact in analysis["result"].get("domain_impacts", []) if impact["domain"] == domain] \
        if analysis and analysis["kind"] == "law" else []

    if own_impacts:
        # 법령 에이전트가 신구조문으로 판단한 이 분야 영향이 있으면 '업무 영향'을 그 내용으로 씁니다.
        # 초안 모델 문장은 문서 요약만 보고 쓴 것이라 화면에서는 대체하고 reports.json에는 그대로 남깁니다.
        item = {**item, "details": [{"label": "업무 영향", "text": " ".join(impact["impact"] for impact in own_impacts)}]}
        ai_tag = ' <span class="report-ai-tag">AI 조사</span>'
    dates = []

    if record.get("accident_date"):
        dates.append("사고일 " + _day(record["accident_date"]))

    if record.get("opinion_end_date"):
        dates.append("공식 의견 제출 " + _deadline(record))

    detail = f'<p class="report-date">{" · ".join(dates)}</p>' if dates else ""
    facts = item["facts"].splitlines()
    fact_body = escape(item["facts"])

    if len(facts) > 1:
        fact_body = '<ul class="report-findings">' + "".join(f"<li>{escape(line)}</li>" for line in facts if line.strip()) + "</ul>"

    # 모델이 분야별 관점으로 조치를 쓴 항목에는 공식 예방대책 목록을 다시 붙이지 않습니다(분야·모델마다 같은 목록이 반복됨).
    # 원문은 근거의 KOSHA 링크와 reports.json의 prevention_checks에 남고, 원문 발췌로 대체한 항목에서만 목록을 보여줍니다.
    shown = item["prevention_checks"] if not item.get("generated", True) else []
    points = "".join(f"<li>{escape(line)}</li>" for line in shown)
    checks = f'<ul class="report-checks">{points}</ul>' if points else ""
    # 관련 보도와 과거 유사 사고는 별도 섹션 대신 그 사고 항목의 근거 아래에 붙입니다.
    citations, cited_urls = _citations(item, record, domain, analysis)
    return f"""
    <article id="{anchor}" class="report-item" aria-labelledby="{anchor}-title">
      <h3 id="{anchor}-title">{title} {label}</h3>
      {detail}
      <dl class="report-entry-data">
        <dt>핵심 내용</dt><dd>{fact_body}</dd>
        {"" if compact else _action_rows(item, ai_tag, checks)}
        {_analysis_rows(analysis, domain, ' <span class="report-ai-tag">AI 조사</span>', analysis_detail)}
        <dt>근거</dt><dd class="report-source"><ul class="report-news-list">{citations}</ul></dd>
        {"" if compact else _news_rows(record, siren_template, cited_urls)}
        {"" if compact else _related_laws(record)}
      </dl>
    </article>"""


def _news_rows(record, siren_template, listed=()):
    """현장 사고 항목 안에 붙이는 '관련 보도'(검증 기사 링크)와 '과거 유사 사고' 행입니다.

    입력: record(사이렌 근거), siren_template, listed(이미 근거 행에 넣은 URL)
    출력: <dt>/<dd> 행 HTML. 보도와 유사 사고가 모두 없으면 빈 문자열입니다.
    """

    news, seen = [], set(listed)

    for article in record.get("related_news", ()):
        url = article["source_url"]

        if url in seen:
            continue

        seen.add(url)
        label = ' <span class="report-date">· 대표 기사</span>' if article["relation_type"] == "REPRESENTATIVE_NEWS" else ""
        news.append(f'<li>{_link(url, article["title"])}{label}</li>')

    similar = [
        "<li>" + _link(
            _siren_url(siren_template, accident["siren_id"], accident["source_url"]),
            f'{_day(accident["accident_date"], year=True)} {accident["summary"]}',
        ) + "</li>"
        for accident in record.get("similar_accidents", ())
    ]
    return "".join(f'<dt>{label}</dt><dd class="report-source"><ul class="report-news-list">{"".join(links)}</ul></dd>'
                   for label, links in (("관련 보도", news), ("과거 유사 사고", similar)) if links)


def _deadline_rows(entries, report, evidence, as_of):
    """주요 마감일 표의 행과 행 앵커입니다. 검토 후보도 함께 올리고, 배정 구분 글자는 표시하지 않습니다."""

    deadlines = {item["evidence_id"]: item for item in report["deadline_reminders"]}

    for item in entries:
        key = item["evidence_id"]
        record = evidence[key]

        if record["deadline_not_elapsed"] and record["opinion_end_date"]:
            days = (date.fromisoformat(record["opinion_end_date"]) - date.fromisoformat(as_of)).days
            status = "review" if item in report["review"] else "suggested"
            deadlines[key] = {"days_remaining": days, "routing_status": status}

    rows = []
    ordered = sorted(deadlines, key=lambda key: (evidence[key]["opinion_end_date"], key))

    for index, key in enumerate(ordered, 1):
        item = deadlines[key]
        source = evidence[key]
        title = _link(source["source_url"], source["title"] or "의견 제출 안내")
        proof = next((entry for entry in source["deadline_sources"] or []
                      if entry["date"] == source["opinion_end_date"] and entry["source_url"]), None)
        guide = ""

        if proof:
            page = f' {proof["page_number"]}쪽' if proof["page_number"] else ""
            guide = _link(proof["source_url"], "제출 안내" + page)

        rows.append(_deadline_row(f"deadline-{index}", source, item["days_remaining"], title, guide))

    return "".join(rows), {key: f"deadline-{index}" for index, key in enumerate(ordered, 1)}


def _newest_first(items, record_of, key_of, code):
    """섹션 안의 항목을 최신순으로 정렬합니다. 같은 값이면 근거 ID 순서입니다.

    현장 사고는 사고일·시각, 그 외 섹션은 게시일을 기준으로 합니다.
    """

    def moment(item):
        record = record_of(item)

        if code == "incident":
            return record.get("accident_date") or record.get("published_date") or "", record.get("accident_time") or ""

        return record.get("published_date") or "", ""

    return sorted(sorted(items, key=key_of), key=moment, reverse=True)


def _domain_layout(report, evidence, as_of):
    """한 분야의 배정 항목을 출처 기준 섹션으로 나누고 섹션별 앵커를 정합니다.

    입력: report(분야 리포트), evidence(근거 레코드), as_of(발행 기준일)
    출력: entries, buckets{섹션: [(앵커, 구분, 항목, 레코드)]}, anchors{근거 ID: 앵커},
          deadline_rows(마감 표 HTML), deadlines{근거 ID: 마감 행 앵커}
    분야별 리포트와 전사 종합이 같은 함수를 써서 종합 화면의 링크가 분야 리포트의 카드와 맞습니다.
    """

    entries = [(group, item) for group in GROUP_ORDER for item in report[group]]
    deadline_rows, deadlines = _deadline_rows([item for _, item in entries], report, evidence, as_of)
    grouped = {code: [] for code in SECTIONS}

    for group, item in entries:
        record = evidence[item["evidence_id"]]
        grouped[SECTION_FEEDS.get(record["feed"], "policy")].append((group, item, record))

    grouped["incident"] = _newest_first(
        grouped["incident"], lambda entry: entry[2], lambda entry: entry[1]["evidence_id"], "incident",
    )
    buckets, anchors = {}, {}

    for code, bucket in grouped.items():
        buckets[code] = []

        for index, (group, item, record) in enumerate(bucket, 1):
            anchor = f"{code}-{index}"
            anchors[item["evidence_id"]] = anchor
            buckets[code].append((anchor, group, item, record))

    return {"entries": entries, "buckets": buckets, "anchors": anchors,
            "deadline_rows": deadline_rows, "deadlines": deadlines}


def _deadline_row(row_id, record, days, title, extra):
    """마감 표의 한 행: 마감일·D-n | 자료 제목 | 제출 안내(또는 분야 링크)."""

    marker = "당일" if days == 0 else f"D-{days}"
    row_id = f' id="{row_id}"' if row_id else ""
    return (f'<tr{row_id}><td class="deadline-date">{_deadline(record)} <span class="deadline-dday">{marker}</span></td>'
            f'<td class="deadline-title">{title}</td><td class="deadline-links">{extra}</td></tr>')


def _deadline_table(rows):
    """머리글 아래 전체 폭으로 두는 '주요 마감일 · 의견 제출' 섹션입니다. 마감이 없으면 섹션을 만들지 않습니다."""

    if not rows:
        return ""

    return f"""
  <section class="report-deadlines" aria-labelledby="deadline-title">
    <h2 id="deadline-title">주요 마감일 · 의견 제출 {_count(rows.count("<tr"))}</h2>
    <table class="report-deadline-table" aria-label="주요 마감일"><tbody>{rows}</tbody></table>
  </section>"""


def _flow_section(flow):
    """'먼저 확인' 아래의 '최근 동향' 섹션: 오늘 소식을 과거 리포트·추세와 이은 인사이트 2~3줄. 없으면 섹션을 만들지 않습니다."""

    if not flow or not flow.get("insights"):
        return ""

    items = "".join(f"<li>{escape(insight['text'])}</li>" for insight in flow["insights"])
    return f"""
  <section aria-labelledby="flow-title">
    <h2 id="flow-title">최근 동향 <span class="report-ai-tag">AI 분석</span></h2>
    <div class="report-item report-flow"><ul class="report-findings">{items}</ul></div>
  </section>"""


@lru_cache(maxsize=1)
def _section_orders():
    return {code: tuple(spec.get("section_order", ())) for code, spec in load_routing()["domains"].items()}


def section_order(domain=None):
    """섹션 순서. 분야는 routing.json의 section_order(역할에 맞는 순서)를 따르고, 빠진 섹션은 기본 순서로 뒤에 둡니다."""

    order = _section_orders().get(domain, ()) if domain else ()
    return [code for code in order if code in SECTIONS] + [code for code in SECTIONS if code not in order]


def _count(count):
    """섹션 제목 오른쪽의 건수 표시입니다(전사 브리핑과 같은 모양)."""
    return f'<span class="report-count">{count}건</span>'


def _section(code, body, count=0):
    """같은 출처의 소식을 한 섹션에 표시합니다."""
    return f"""
  <section class="report-section-{code}" aria-labelledby="{code}-title">
    <h2 id="{code}-title">{SECTIONS[code]} {_count(count)}</h2>
    {body or '<div class="report-item"><p>소식 없음</p></div>'}
  </section>"""

# 쪽수 제한은 기본으로 두지 않습니다(심층 분석을 모두 가장 자세한 단계로 싣습니다). max_pages를 주면 그 안에 맞춥니다.
MAX_PAGES = None
# 쪽수 추정 오차(최대 0.31쪽)를 감안해 max_pages에서 이만큼 뺀 값 이하로 추정되면 max_pages 안에 든다고 봅니다.
PAGE_MARGIN = 0.45
DETAIL_STEPS = ("brief", "standard", "full")


def render_daily_report(bundle, domain, *, siren_url=None, max_pages=MAX_PAGES):
    """담당 분야 리포트를 공문서 양식으로 그립니다. '먼저 확인' 아래에 출처 기준 4개 섹션(현장 사고·법령·판결·수사·고용노동부 보도자료)을 둡니다.

    입력: bundle(reports.json 형식), domain(M1~M7), siren_url(프론트엔드 사이렌 상세 URL 규칙, 선택),
          max_pages(A4 최대 쪽수, None이면 제한 없음)
    출력: HTML 문자열. 섹션은 분야의 section_order 순서로 두고, 항목이 없는 섹션은 싣지 않습니다.

    심층 분석 분량은 A4 쪽수 추정으로 정합니다. 분석이 있는 항목을 analysis_priority 순서로 한 단계씩
    (없음→brief→standard→full) 올리고, max_pages 안에 들 때만 그 단계를 유지합니다. 문장은 자르지 않습니다.
    분석 없이도 넘치면 참조·검토 후보 항목을 핵심 내용·근거만 남겨 줄입니다. 항목별 단계와 추정 쪽수는
    article의 data-analysis-detail·data-estimated-pages에 남깁니다.
    """

    report = bundle["reports"][domain]
    analyses = bundle.get("analyses", {})
    # 분량을 먼저 받을 순서는 routing.json의 analysis_priority 기준('먼저 확인', 주 담당, 인명 피해, 새 의무, 기한 등)입니다.
    order = analysis_order(report, bundle["evidence"], analyses, load_routing()["analysis_priority"], bundle["period"]["as_of"])
    compact = False

    if max_pages is None:
        details = dict.fromkeys(order, DETAIL_STEPS[-1])
        budget = float("inf")
    else:
        details = dict.fromkeys(order)
        budget = max_pages - PAGE_MARGIN

    markup = _render_domain(bundle, domain, siren_url, details, compact)
    pages = estimate_pages(markup)

    if pages > budget:
        compact = True
        markup = _render_domain(bundle, domain, siren_url, details, compact)
        pages = estimate_pages(markup)
    elif max_pages is not None:
        for step in DETAIL_STEPS:
            for key in order:
                previous, details[key] = details[key], step
                candidate = _render_domain(bundle, domain, siren_url, details, compact)
                candidate_pages = estimate_pages(candidate)

                if candidate_pages <= budget:
                    markup, pages = candidate, candidate_pages
                else:
                    details[key] = previous

    chosen = ",".join(f"{key}={details[key] or 'none'}" for key in order) + (";compact" if compact else "")
    return markup.replace('<article class="report-sheet"',
                          f'<article class="report-sheet" data-analysis-detail="{escape(chosen, quote=True)}" '
                          f'data-estimated-pages="{pages:.1f}"', 1)


def _render_domain(bundle, domain, siren_url, details, compact_others):
    siren_template = check_siren_url_template(siren_url)
    report = bundle["reports"][domain]
    evidence = bundle["evidence"]
    period = bundle["period"]
    layout = _domain_layout(report, evidence, period["as_of"])
    entries, anchors, deadlines = layout["entries"], layout["anchors"], layout["deadlines"]
    bodies = {}

    for code, bucket in layout["buckets"].items():
        cards = []

        for anchor, group, item, record in bucket:
            title_url = None

            if record["feed"] == "KOSHA_SIRENS":
                # KOSHA 원본은 근거란에 이미 연결되므로 제목은 프론트엔드 상세 화면에만 연결합니다.
                title_url = _siren_url(siren_template, _evidence_siren_id(item["evidence_id"]), None)

            card = _entry(item, record, domain, anchor, group, title_url=title_url,
                          analysis=bundle.get("analyses", {}).get(item["evidence_id"]),
                          analysis_detail=details.get(item["evidence_id"]),
                          compact=compact_others and group != "primary", siren_template=siren_template)
            cards.append(card)

        bodies[code] = "".join(cards)

    priority_lines = []

    for item in report["priorities"]:
        key = item["evidence_id"]
        text = escape(item["text"])

        if item["reason"] == "due_soon":
            anchor = deadlines[key]
            text = "공식 의견 제출 " + _deadline(evidence[key])
        else:
            anchor = anchors[key]

        priority_lines.append(f'<li><a href="#{anchor}">{escape(item["title"])}</a> — {text}</li>')

    if priority_lines:
        priority_body = f'<ul>{"".join(priority_lines)}</ul>'
    else:
        status = "우선 조치 항목이 없습니다." if entries else "전날 게시분 기준으로 새로 배정된 소식이 없습니다."
        priority_body = f'<p>{status}</p>'

    # 분야 리포트는 역할에 맞는 순서로 두고, 소식이 없는 섹션은 싣지 않습니다(전사 종합은 모든 섹션을 보여줍니다).
    sections = "".join(_section(code, bodies[code], len(layout["buckets"][code]))
                       for code in section_order(domain) if bodies[code])
    logo = b64encode(COMPANY_LOGO_PATH.read_bytes()).decode("ascii")
    # 머리글은 전사 브리핑과 같은 모양(그라데이션 줄·제목·날짜 한 줄·로고)이고, 담당자·업무명을 한 줄 더 둡니다.
    return _document(f"{domain} 안전보건 담당자 맞춤 리포트", f"""
<article class="report-sheet" aria-labelledby="report-title">
  <header class="report-header">
    <div>
      <h1 id="report-title">안전보건 담당자 맞춤 리포트</h1>
      <p class="report-owner"><strong>담당자 {escape(domain)}</strong> <span>·</span> {escape(report["name"])}</p>
      <p>보고 대상일 {_day(period["end"], year=True)} <span>·</span> 발행일 {_day(period["as_of"], year=True)}</p>
    </div>
    <img class="report-logo" src="data:image/svg+xml;base64,{logo}" alt="SK텔레콤">
  </header>{_deadline_table(layout["deadline_rows"])}
  <section aria-labelledby="priority-title">
    <h2 id="priority-title">먼저 확인 {_count(len(priority_lines))}</h2>
    <div class="report-item report-priority">{priority_body}</div>
  </section>{_flow_section(bundle.get("insights", {}).get(domain))}{sections}
</article>""")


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


def _company_excerpt(text):
    """첫 문장을 사용하고, 한 칸에 담기 어려운 문장은 원문 링크로 이어 줍니다."""

    lines = (re.sub(r"^(?:[가-하]|\d+)\.(?:\s+|$)", "", line.strip()) for line in text.splitlines())
    line = next((line for line in lines if line), "")
    sentence = re.split(r"(?<=[가-힣][.!?])\s+", line, maxsplit=1)[0]
    return sentence if len(sentence) <= 240 else ""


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

    image_markup = (f'<a class="company-siren-image" href="{escape(image, quote=True)}">'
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

        if code == "siren":
            url = _siren_url(siren_template, _evidence_siren_id(key), url)
            supporting = _company_siren_details(record)
        elif code == "law":
            kind = f'<p class="company-kind">{_company_law_kind(record)}</p>'

        summary = _company_excerpt(item["facts"] or "")
        detail = f'<p>{escape(summary)}</p>' if summary else ""
        rows.append(f'<li>{kind}<h3>{_link(url, item["title"])}</h3>{detail}{supporting}</li>')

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


def write_report_files(output_dir, bundle, *, siren_url=None):
    """리포트 bundle로 분야별 HTML, index.html, reports.json을 새 디렉터리에 한 번에 씁니다.

    입력: output_dir(아직 없는 경로), bundle(generate_daily_reports 결과 또는 저장된 reports.json),
          siren_url(프론트엔드 사이렌 상세 URL 규칙, 없으면 KOSHA 원본으로 연결)
    출력: 없음. 모든 파일을 임시 디렉터리에 쓴 뒤 output_dir로 이름을 바꾸므로,
    렌더링 중 오류가 나면 output_dir은 만들어지지 않습니다. 이미 있는 경로는 덮어쓰지 않습니다.
    """

    output_dir = Path(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output_dir.parent, prefix=".report-") as staging:
        directory = Path(staging)
        copytree(FONT_DIR, directory / FONT_DIR.name)

        for domain in bundle["reports"]:
            (directory / f"{domain}.html").write_text(render_daily_report(bundle, domain, siren_url=siren_url), encoding="utf-8")

        (directory / "index.html").write_text(render_index(bundle, siren_url=siren_url), encoding="utf-8")
        (directory / "reports.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        directory.rename(output_dir)
