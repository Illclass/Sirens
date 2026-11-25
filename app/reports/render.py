"""검증된 보고서를 흰 배경 공문서 양식의 HTML로 만듭니다."""
import json
from datetime import date
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit


STYLE_PATH = Path(__file__).with_name("report.css")
SIREN_ID_FIELD = "{siren_id}"
SIREN_URL_ENV = "REPORT_SIREN_URL_TEMPLATE"
QUADRANTS = {
    "incident": ("현장 사고", "KOSHA 중대재해 사이렌 · 재해조사보고서 · 사고일 최신순"),
    "law": ("법령·제도 변경", "제·개정 · 입법·행정예고 · 훈령·예규·고시 · 의견 제출 마감"),
    "policy": ("정책·감독 결과", "고용노동부 보도자료"),
    "news": ("뉴스·유사 사고", "현장 사고의 관련 보도와 과거 유사 사고"),
}
QUADRANT_FEEDS = {
    "KOSHA_SIRENS": "incident", "MOEL_ACCIDENT_INVESTIGATION": "incident",
    "MOEL_REVISION": "law", "MOEL_LAWMAKING": "law", "MOEL_INSTRUCTION": "law",
}
GROUP_LABELS = {"primary": "주 담당", "references": "참조", "review": "검토 후보"}


def _day(value, *, year=False):
    return date.fromisoformat(value).strftime("%Y. %m. %d." if year else "%m. %d.")


def _link(url, title):
    safe_title = escape(title)

    try:
        parsed = urlsplit(url or "")
        safe = parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password
    except ValueError:
        safe = False

    if not safe:
        return safe_title

    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{safe_title}</a>'


def _document(title, article):
    style = STYLE_PATH.read_text(encoding="utf-8")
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
    day = record["opinion_end_date"]
    clock = record.get("deadline_time")
    label = _day(day) + (f" {clock}" if clock else "")
    machine_date = day + ("T" + clock if clock else "")
    return f'<time datetime="{escape(machine_date, quote=True)}">{escape(label)}</time>'


def _citations(item, record, domain):
    is_siren = record["feed"] == "KOSHA_SIRENS"
    label = "KOSHA 중대재해 사이렌 · 사고 개요 및 예방대책" if is_siren else "고용노동부 원문"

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

    if domain == "M6" and is_siren:
        article = next(
            (news for news in record["related_news"] if news["relation_type"] == "REPRESENTATIVE_NEWS"),
            None,
        )

        if article and article["source_url"] != source_url and article["source_url"] not in attachments:
            article_label = "대표 기사 본문 인용" if "representative_news" in cited_sources else "관련 보도"
            citations.append(f"{article_label} · " + _link(article["source_url"], article["title"]))

    return "".join(f"<li>{citation}</li>" for citation in citations)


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

    return f'<div class="report-laws"><h4>관련 법령</h4>{"".join(blocks)}</div>'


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


def _entry(item, record, domain, anchor, group, *, title_url=None):
    title = _link(title_url, item["title"]) if title_url else escape(item["title"])
    badge = f'<span class="report-badge report-badge-{group}">{GROUP_LABELS[group]}</span>'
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

    points = "".join(f"<li>{escape(line)}</li>" for line in item["prevention_checks"])
    checks = (f'<p class="report-checks-label">원문 예방대책</p><ul class="report-checks">{points}</ul>'
              if points else "")
    return f"""
    <article id="{anchor}" class="report-item" aria-labelledby="{anchor}-title">
      <h3 id="{anchor}-title">{badge} {title}</h3>
      {detail}
      <dl class="report-entry-data">
        <dt>핵심 내용</dt><dd>{fact_body}</dd>
        <dt>확인·조치 <span class="report-ai-tag">AI 제안</span></dt><dd>{escape(item["action"])}{checks}</dd>
      </dl>
      <div class="report-source"><h4>근거</h4><ul>{_citations(item, record, domain)}</ul></div>
      {_related_laws(record)}
    </article>"""


def _news_groups(incidents, siren_template):
    """현장 사고 칸의 각 사고에 연결된 보도와 과거 유사 사고를 사고별로 묶습니다."""

    groups = []

    for anchor, item, record in incidents:
        news = [
            "<li>" + _link(article["source_url"], article["title"])
            + (' <span class="report-date">· 대표 기사</span>' if article["relation_type"] == "REPRESENTATIVE_NEWS" else "")
            + "</li>"
            for article in record.get("related_news", ())
        ]
        similar = [
            "<li>" + _link(
                _siren_url(siren_template, accident["siren_id"], accident["source_url"]),
                f'{_day(accident["accident_date"], year=True)} {accident["summary"]}',
            ) + "</li>"
            for accident in record.get("similar_accidents", ())
        ]

        if not news and not similar:
            continue

        blocks = [f'<div class="report-source"><h4>{label}</h4><ul>{"".join(links)}</ul></div>'
                  for label, links in (("관련 보도", news), ("과거 유사 사고", similar)) if links]
        groups.append(f"""
    <div class="report-item report-news-group">
      <h3><a href="#{anchor}">{escape(item["title"])}</a></h3>
      {"".join(blocks)}
    </div>""")

    return "".join(groups)


def _deadline_rows(entries, report, evidence, as_of):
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

        if proof:
            page = f' {proof["page_number"]}쪽' if proof["page_number"] else ""
            title += " · " + _link(proof["source_url"], "제출 안내" + page)

        days = item["days_remaining"]
        marker = "당일" if days == 0 else f"D-{days}"

        if item["routing_status"] == "review":
            title += ' <span class="review-label">· 검토 후보</span>'

        rows.append(f'<tr id="deadline-{index}"><td>{title}</td>'
                    f'<td class="deadline-date">{_deadline(source)} ({marker})</td></tr>')

    return "".join(rows), {key: f"deadline-{index}" for index, key in enumerate(ordered, 1)}


def _incident_order(entries):
    """현장 사고를 사고일·시각 최신순으로 정렬합니다. 같은 시각이면 근거 ID 순서입니다."""

    entries = sorted(entries, key=lambda entry: entry[1]["evidence_id"])
    return sorted(entries, reverse=True, key=lambda entry: (
        entry[2].get("accident_date") or entry[2].get("published_date") or "",
        entry[2].get("accident_time") or "",
    ))


def _quadrant(code, body):
    title, note = QUADRANTS[code]
    return f"""
  <section class="report-quadrant report-quadrant-{code}" aria-labelledby="{code}-title">
    <h2 id="{code}-title">{title}</h2>
    <p class="report-quadrant-note">{note}</p>
    {body or '<p class="report-empty">소식 없음</p>'}
  </section>"""


def render_daily_report(bundle, domain, *, siren_url=None):
    """담당 분야 리포트를 '먼저 확인' 배너와 출처 기준 4분할(현장 사고·법령·정책·뉴스)로 그립니다.

    입력: bundle(reports.json 형식), domain(M1~M7), siren_url(프론트엔드 사이렌 상세 URL 규칙, 선택)
    출력: HTML 문자열. 항목이 없는 칸은 '소식 없음'으로 표시합니다.
    """

    siren_template = check_siren_url_template(siren_url)
    report = bundle["reports"][domain]
    evidence = bundle["evidence"]
    period = bundle["period"]
    entries = [(group, item) for group in GROUP_LABELS for item in report[group]]
    deadline_rows, deadlines = _deadline_rows([item for _, item in entries], report, evidence, period["as_of"])
    buckets = {code: [] for code in QUADRANTS if code != "news"}

    for group, item in entries:
        record = evidence[item["evidence_id"]]
        buckets[QUADRANT_FEEDS.get(record["feed"], "policy")].append((group, item, record))

    buckets["incident"] = _incident_order(buckets["incident"])
    anchors, bodies, incidents = {}, {}, []

    for code, bucket in buckets.items():
        cards = []

        for index, (group, item, record) in enumerate(bucket, 1):
            key = item["evidence_id"]
            anchor = f"{code}-{index}"
            anchors[key] = anchor
            title_url = None

            if record["feed"] == "KOSHA_SIRENS":
                # KOSHA 원본은 근거란에 이미 연결되므로 제목은 프론트엔드 상세 화면에만 연결합니다.
                title_url = _siren_url(siren_template, _evidence_siren_id(key), None)
                incidents.append((anchor, item, record))

            cards.append(_entry(item, record, domain, anchor, group, title_url=title_url))

        bodies[code] = "".join(cards)

    if deadline_rows:
        bodies["law"] = f"""
    <table class="report-deadlines" aria-label="의견 제출 마감">
      <thead><tr><th colspan="2">의견 제출 마감</th></tr></thead>
      <tbody>{deadline_rows}</tbody>
    </table>{bodies["law"]}"""

    bodies["news"] = _news_groups(incidents, siren_template)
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

    quadrants = "".join(_quadrant(code, bodies[code]) for code in QUADRANTS)
    return _document(f"{domain} 안전보건 담당자 맞춤 리포트", f"""
<article class="report-sheet report-dashboard" aria-labelledby="report-title">
  <header class="report-header">
    <div>
      <h1 id="report-title">안전보건 담당자 맞춤 리포트</h1>
      <p class="report-aside">검토용 초안 · {_day(period["as_of"], year=True)} 발행 기준(KST)</p>
    </div>
    <table class="report-info" aria-label="리포트 기본 정보">
      <tbody>
        <tr><th scope="row">담당자</th><td>{escape(domain)}</td></tr>
        <tr><th scope="row">업무명</th><td>{escape(report["name"])}</td></tr>
        <tr><th scope="row">보고 대상일</th><td>{_day(period["end"], year=True)}</td></tr>
      </tbody>
    </table>
  </header>
  <section class="report-priority-band" aria-labelledby="priority-title">
    <h2 id="priority-title">먼저 확인</h2>
    <div class="report-priority">{priority_body}</div>
  </section>
  <div class="report-grid">{quadrants}
  </div>
</article>""")


def render_index(bundle):
    titles = []

    for domain, report in bundle["reports"].items():
        assigned = sum(len(report[section]) for section in ("primary", "references", "review"))
        reminders = len(report["deadline_reminders"])
        titles.append(
            f'<tr><th scope="row"><a href="{escape(domain)}.html">{escape(domain)}</a></th>'
            f'<td>{escape(report["name"])}</td><td>{assigned}건</td><td>{reminders}건</td></tr>'
        )

    return _document("안전보건 담당자 맞춤 리포트", f"""
<main class="report-sheet" aria-labelledby="report-title">
  <h1 id="report-title">안전보건 담당자 맞춤 리포트</h1>
  <p class="report-aside">검토용 초안 · {_day(bundle["period"]["as_of"], year=True)} 발행 기준(KST)</p>
  <table aria-label="담당 분야별 리포트">
    <thead><tr><th>담당자</th><th>업무명</th><th>본문</th><th>마감 알림</th></tr></thead>
    <tbody>{"".join(titles)}</tbody>
  </table>
</main>""")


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

        for domain in bundle["reports"]:
            (directory / f"{domain}.html").write_text(render_daily_report(bundle, domain, siren_url=siren_url), encoding="utf-8")

        (directory / "index.html").write_text(render_index(bundle), encoding="utf-8")
        (directory / "reports.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        directory.rename(output_dir)
