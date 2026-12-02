"""담당 분야(M1~M7) 맞춤 리포트 HTML을 만듭니다."""
import re
from base64 import b64encode
from functools import lru_cache
from datetime import date
from html import escape

from app.agents.writing import HEDGE
from app.reports.allocation import analysis_order
from app.reports.evidence import NEWS_FEEDS, VERDICT_FEED, load_routing
from app.reports.pages import estimate_pages
from app.reports.render_common import (
    COMPANY_LOGO_PATH,
    GROUP_ORDER,
    SECTIONS,
    SECTION_FEEDS,
    _day,
    _document,
    _evidence_siren_id,
    _link,
    _newest_first,
    _siren_url,
    check_siren_url_template,
)


SENTENCE = re.compile(r"(?<=[.!?])\s+")
CAUSE_PREFIX = re.compile(r"^\s*추정\s*[:：]\s*")
# 사고별 최근 추세에서 표본이 적어 판단하지 않는다는 문장은 정보가 없으므로 뺍니다.
TREND_NOISE = re.compile(r"표본\s*적음")
FLAT_TREND = re.compile(r"(?:비슷|감소|표본\s*적음)\S*\s*(?:판정|으로 판정|이다)|판정(?:은|이)?\s*['‘]?(?:비슷|감소|표본\s*적음)")


def _clean(text):
    """분석 문장에서 '확인되지 않았다'·'근거는 없다' 같은 자료 한계 문장을 뺍니다.

    에이전트 작성 검사(app.agents.writing.HEDGE)와 같은 표현 목록을 씁니다. 그 검사가 생기기 전에 만든 결과에도
    이런 문장이 남아 있어 화면에서 한 번 더 거릅니다. 남는 문장이 없으면 빈 문자열입니다(원문은 reports.json에 그대로).
    """

    return " ".join(sentence for sentence in SENTENCE.split(text or "") if sentence.strip() and not HEDGE.search(sentence))


def _deadline(record):
    """의견 제출 마감일입니다. 원문에 시각이 있는 자료와 없는 자료가 섞여 있어 날짜만 통일해 표시합니다."""

    day = record["opinion_end_date"]
    return f'<time datetime="{escape(day, quote=True)}">{escape(_day(day))}</time>'


def _citations(item, record, domain, analysis=None):
    is_siren = record["feed"] == "KOSHA_SIRENS"
    label = "KOSHA 중대재해 사이렌 · 사고 개요 및 예방대책" if is_siren else "고용노동부 원문"

    if record["feed"] in (*NEWS_FEEDS, VERDICT_FEED):
        # 사이렌의 '출처 · 내용'과 같은 형식으로 기사 제목을 함께 보여줍니다.
        label = f'보도 기사 · {record["title"]}'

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


ASSIGNMENT_LABELS = {"할 일", "확인 담당·시점"}


# 분야별 필드가 여러 개면 한 행에 모으고, 각 필드 이름은 행 안의 작은 표지로 남깁니다.
DETAIL_GROUP_LABELS = {"M5": "평가·대책", "M6": "공유 방안"}


def _labeled(label, lines):
    """행 안의 한 덩어리: 작은 표지 한 줄과 그 아래 문단들(이미 escape한 HTML)입니다. 문단이 없으면 빈 문자열입니다."""

    lines = [line for line in lines if line]
    # 통계처럼 이미 문단·묶음으로 나뉜 내용은 그대로 둡니다.
    body = "".join(line if line.startswith(("<p>", "<div")) else f"<p>{line}</p>" for line in lines)
    return f'<span class="report-sub-label">{label}</span>{body}' if lines else ""


def _action_rows(item, ai_tag, checks, domain=None):
    """분야별 필드를 본문 행에 표시합니다. 필드가 여러 개면 한 행으로 합치고 필드 이름을 작은 표지로 둡니다."""

    if not item.get("details"):
        return f'<dt>확인·조치{ai_tag}</dt><dd>{escape(item["action"])}{checks}</dd>'

    # 자료 한계 문장만 있던 필드는 비게 되므로 싣지 않습니다.
    details = [{**detail, "text": _clean(detail["text"])} for detail in item["details"]
               if detail["label"] not in ASSIGNMENT_LABELS]
    details = [detail for detail in details if detail["text"]]

    if len(details) <= 1:
        return "".join(f"<dt>{escape(detail['label'])}{ai_tag}</dt><dd>{escape(detail['text'])}</dd>" for detail in details)

    blocks = "".join(f'<div class="report-line-sub">{_labeled(escape(detail["label"]), [escape(detail["text"])])}</div>'
                     for detail in details)
    return f'<dt>{DETAIL_GROUP_LABELS.get(domain, "확인·조치")}{ai_tag}</dt><dd>{blocks}</dd>'


def _law_link_label(law):
    return " ".join(part for part in (law["law_name"], law["article_number"]) if part) + (
        f'({law["article_title"]})' if law.get("article_title") else "")


def _law_matches(rule, law):
    """분석의 조문 이름이 연결 조문(법령명 + 조번호)과 같은 조문인지. '제10조'가 '제10조의2'·'제100조'에 걸리지 않게 봅니다."""

    key = f'{law["law_name"]} {law["article_number"]}'
    return re.search(re.escape(key) + r"(?![0-9의])", rule) is not None


def _list(lines):
    lines = [line for line in lines if line]

    if not lines:
        return ""

    if len(lines) == 1:
        return lines[0]

    # '개정 이유'·'적용 대상'처럼 작은 제목이 붙은 묶음은 글머리표 없이 제목과 본문을 같은 왼쪽 선에 맞춥니다.
    if all(line.startswith('<span class="report-sub-label">') for line in lines):
        return "".join(f'<div class="report-block">{line}</div>' for line in lines)

    return '<ul class="report-findings">' + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"


# 예전 분석의 재해조사 사례 이름('재해조사보고서 2023-03-24 맞음 제조업')을 읽기 쉬운 이름으로 바꿉니다.
CASE_NAME = re.compile(r"재해조사보고서 (\d{4})-(\d{2})-(\d{2}) (.+?) (기타|건설업|제조업)")


def _case_name(text):
    """'재해조사보고서 2023-03-24 맞음 제조업' → '재해조사보고서(2023. 3. 24. 제조업 맞음 사고)'."""

    def readable(match):
        year, month, day, kind, industry = match.groups()
        industry = "기타 업종" if industry == "기타" else industry
        return f"재해조사보고서({year}. {int(month)}. {int(day)}. {industry} {kind} 사고)"

    return CASE_NAME.sub(readable, text or "")


def _source_name(title):
    """근거 제목에서 문서 이름만 남깁니다. 예: '시행규칙 개정 · 신구조문대비표 p.3' → '시행규칙 개정', '검증 기사 · 제목' → '제목'."""

    title = _case_name(title.split(" p.")[0])

    if title.startswith("검증 기사 · "):
        return title.removeprefix("검증 기사 · ")

    return title.rsplit(" · ", 1)[0]


def _requirement(text):
    """조문이 정한 내용에서 검증용 원문 인용('조문 원문'·'원문:' 뒤)을 뺀 설명 부분입니다(원문은 근거 링크와 reports.json에 남음)."""

    text = re.split(r"조문 원문|원문\s*[:：]", text, maxsplit=1)[0]
    # 조문 이름 바로 아래에 쓰므로 문장 앞의 '조문은'·'이 조문은'은 뺍니다.
    text = re.sub(r"^\s*(?:이\s*)?조문은\s*", "", text)
    return " ".join(text.split()).rstrip(" .:") + "."


# 심층 분석 분량. 문장은 자르지 않고 보여줄 항목 수만 줄입니다. None은 전부입니다.
# 법령 개정 영향은 조항별 변경이 '바뀐 내용'에 이미 있으므로, 단계와 관계없이 개요·제재·쟁점을 한두 개로 묶어 짧게 둡니다.
LAW_DETAIL = {"effective": 1, "obligations": 0, "background": 1, "applies_to": 1, "penalties": 1, "related_rules": 0,
              "issues": 1, "history": 1}
ANALYSIS_DETAIL = {
    "full": {"causes": None, "rules": None, "rule_text": "full", "similar": 3, "stats": None, "changes": None,
             "trends": None, **LAW_DETAIL},
    "standard": {"causes": 2, "rules": 4, "rule_text": "requirement", "similar": 2, "stats": 1, "changes": 5,
                 "trends": 2, **LAW_DETAIL},
    "brief": {"causes": 1, "rules": 4, "rule_text": "name", "similar": 1, "stats": 1, "changes": 3,
              "trends": 1, **LAW_DETAIL},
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


def _analysis_rows(analysis, domain, ai_tag, detail="standard", record=None, similar=()):
    """조사 에이전트의 심층 분석(사고) 또는 개정 영향(법령) 행입니다.

    detail(full·standard·brief)에 따라 보여줄 항목 수만 달라지고, 각 항목의 문장은 그대로 씁니다.
    분석이 인용한 문서 링크는 항목의 '근거' 행에 합칩니다.
    사고 분석의 '적용 법령'에는 사이렌에 연결된 조문(record의 related_laws)을 합칩니다. 같은 조문은 분석 쪽 제목에
    링크로 붙이고, 분석에 없는 조문은 '그 밖의 연결 조문'으로 덧붙입니다.
    사고 분석의 '유사 사례'에는 사이렌의 최근 비슷한 사고 링크(similar)를 '최근 비슷한 사고' 표지로 덧붙입니다.

    출력: (행 HTML, 연결 조문을 이 행에 합쳤는지, 최근 비슷한 사고를 이 행에 합쳤는지)
    """

    if not analysis or detail is None:
        return "", False, False

    spec = ANALYSIS_DETAIL[detail]
    result = analysis["result"]
    merged_laws = merged_similar = False

    def take(items, key):
        return items if spec[key] is None else items[:spec[key]]

    if analysis["kind"] == "incident":
        rules = take(result["applicable_rules"], "rules")
        linked = list((record or {}).get("related_laws", ()))
        matched = set()

        def rule(item):
            law = next((law for law in linked if _law_matches(item["rule"], law)), None)
            head = escape(item["rule"])

            if law is not None:
                matched.add(id(law))
                head = _link(law["source_url"], item["rule"])

            if spec["rule_text"] == "name":
                return head

            # 조문 이름 아래에 그 조문이 정한 내용만 씁니다(표지·사고와의 연결 문장은 싣지 않음).
            return _lines(head) + f'<p class="report-line-sub">{escape(_requirement(item["requirement"]))}</p>'

        law_lines = [rule(item) for item in rules]

        if law_lines:
            merged_laws = True
            others = [_link(law["source_url"], _law_link_label(law)) for law in linked if id(law) not in matched]
            law_lines.append(_labeled("그 밖의 연결 조문", others))

        # 원인 추정은 글머리표 없이 한 덩어리 분석으로 보여줍니다(행 제목이 '추정'이므로 문장 앞 '추정:'은 뺍니다).
        causes = [escape(CAUSE_PREFIX.sub("", _clean(item["text"]))) for item in take(result["suspected_causes"], "causes")]
        rows = [
            ("원인 추정", ["".join(f"<p>{text}</p>" for text in causes if text)]),
            ("적용 법령", law_lines),
            # 분석한 재해조사 사례 아래에 사이렌의 최근 비슷한 사고 목록을 작은 표지로 붙입니다.
            ("유사 사례", [*(_lines(escape(_case_name(item["case"])), ("공통점", escape(_clean(item["common"]))),
                                   ("차이점", escape(_clean(item["different"]))))
                            for item in take(result["similar_cases"], "similar")),
                          _labeled("최근 비슷한 사고", similar)]),
            # 통계·최근 추세·과거 기록은 한 행에 모으고 종류는 작은 표지로 둡니다.
            # 예전 분석 결과에는 최근 추세·과거 기록이 없으므로 빈 목록으로 봅니다.
            ("통계·추세", [
                _labeled("관련 통계", [f'<div class="report-stats">{_statistics_lines(_clean(item["text"]))}</div>'
                                    for item in take(result["statistics"], "stats")]),
                _labeled("최근 추세", [escape(" ".join(sentence for sentence in SENTENCE.split(_clean(item["text"]))
                                                      if sentence and not TREND_NOISE.search(sentence)))
                                   for item in take(result.get("trends", []), "trends")]),
                _labeled("과거 기록", [escape(_clean(item["text"])) for item in take(result.get("history", []), "history")]),
            ]),
        ]
        merged_similar = bool(similar)
    elif analysis["kind"] == "press":
        # 보도자료 업무 영향: 발표 내용(적발 항목·핵심 조치, 대상, 일정), 같은 위반·작업 사고, 이 분야에서 대조할 것, 근거 조문.
        def texts(key):
            return [escape(item["text"]) for item in result.get(key, [])]

        found = "적발 항목" if analysis.get("press_kind") == "감독·적발" else "핵심 조치"
        impacts = [_lines(escape(item["task"]), ("영향", escape(item["impact"])), ("대조할 것", escape(item["action"])))
                   for item in result.get("domain_impacts", []) if item["domain"] == domain]
        rows = [
            ("발표 내용", [_labeled(found, texts("findings")), _labeled("적용 대상", texts("applies_to")),
                         _labeled("일정", texts("dates"))]),
            ("사고와 연결", texts("linked_cases")),
            ("내 업무 영향", impacts),
            # 아래 '관련 법령'(연결 조문 링크)과 겹치지 않게 조문이 정한 내용은 '근거 조문'으로 둡니다.
            ("근거 조문", texts("related_rules")),
        ]
    else:

        def texts(key):
            # 예전 분석 결과에는 개정 이유·적용 대상·제재·관련 규정·쟁점이 없으므로 빈 목록으로 봅니다.
            return [escape(item["text"]) for item in take(result.get(key, []), key)]

        # 조항별 현행·개정은 항목의 '바뀐 내용'에 있으므로 여기서는 개요·제재·쟁점만 둡니다.
        # 조항별 실무 의미와 분야별 영향은 analyses.json에 남깁니다.
        # 갈래를 세 행으로 모으고, 원래 갈래 이름은 행 안의 작은 제목으로 둡니다.
        rows = [
            ("개정 개요", [_labeled("개정 이유", texts("background")), _labeled("적용 대상", texts("applies_to")),
                         _labeled("시행·기한", [escape(item["text"]) for item in take(result["effective"], "effective")])]),
            ("의무·제재", [
                _labeled("새 의무", [f"[{escape(item['category'])}] {escape(item['text'])}"
                                   for item in take(result["obligations"], "obligations")]),
                _labeled("위반 시 제재", texts("penalties")),
            ]),
            ("검토할 점", [_labeled("함께 볼 규정", texts("related_rules")), _labeled("개정 이력", texts("history")),
                         _labeled("검토 쟁점", texts("issues"))]),
        ]

    # 확인하지 못한 점(gaps)과 비교 근거, 재발 방지는 화면에 싣지 않고 reports.json의 analyses에 남깁니다.
    # 재발 방지는 리포트 초안의 감소대책·할 일과, 인용 문서는 '근거' 행과 겹치기 때문입니다.
    # 분석 행은 '바뀐 내용'과 같은 위계의 라벨로 나란히 두고, 별도 큰 제목('개정 영향'·'심층 분석')은 두지 않습니다.
    # AI 별은 첫 분석 행 라벨 뒤에 붙입니다.
    shown = [(label, lines) for label, lines in rows if any(lines)]
    body = "".join(f"<dt>{label}{ai_tag if index == 0 else ''}</dt><dd>{_list(lines)}</dd>"
                   for index, (label, lines) in enumerate(shown))
    return body, merged_laws, merged_similar and bool(body)


# 입법·행정예고 '주요내용' 원문의 글머리(가. 나. …, 1. 2. …)와 주석(*, ※)입니다.
# 글머리는 가나다 14자만 봅니다([가-하]는 그 사이 모든 음절이라 '예) …'·'주) …'의 첫 글자를 잘라 냄).
ORIGINAL_ITEM = re.compile(r"^\s*(?:[가나다라마바사아자차카타파하]|\d{1,2})[.)]\s*")
ORIGINAL_NOTE = re.compile(r"^\s*[*※]\s*")
# 항목 첫머리의 범위 표시('(제1장 총칙)', '(제2장 감독 및 조사)')는 소제목으로 씁니다.
ORIGINAL_HEADING = re.compile(r"^\(([^()]{2,30})\)\s*")
# 곧은 큰따옴표(")는 여닫는 모양이 같아 따로 켜고 끕니다(괄호 안 '("A, B")'에서 괄호가 닫힌 것으로 보지 않게 함).
OPEN_MARKS, CLOSE_MARKS = "(「『[｢《“‘", ")」』]｣》”’"


# 변경 사항 하나가 끝나는 동작 말입니다. 이 말로 끝나지 않는 조각('신고사건 처리원칙, 접수·관할·조사, … 규정')은
# 뒤 조각과 한 항목으로 합칩니다(앞 조각들이 뒤 동작의 대상이라 나누면 뜻이 끊김).
ACTION_END = re.compile(
    r"(?:신설|보완|전환|변경|규정|의무화|마련|구분|정비|개정|삭제|강화|완화|추가|폐지|수정|개편|반영|징수|도입|확대|축소|"
    r"연장|상향|하향|명확화|조정|지정|통합|분리|이관|일원화|간소화)"
    r"(?:\s*등)?(?:\s*(?:개편|정비))?\s*(?:\([^()]*\))?$"
)


def _split_points(text):
    """쉼표로 이어 쓴 변경 사항을 나눕니다. 괄호·낫표·따옴표 안의 쉼표에서는 나누지 않고,
    동작 말로 끝나지 않는 조각은 다음 조각과 합칩니다."""

    pieces, depth, quoted, start = [], 0, False, 0

    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char in OPEN_MARKS:
            depth += 1
        elif char in CLOSE_MARKS:
            depth = max(0, depth - 1)
        elif char == "," and depth == 0 and not quoted:
            pieces.append(text[start:index])
            start = index + 1

    pieces.append(text[start:])
    points, pending = [], []

    for piece in (piece.strip() for piece in pieces if piece.strip()):
        pending.append(piece)

        if ACTION_END.search(piece):
            points.append(", ".join(pending))
            pending = []

    if pending:
        points.append(", ".join(pending))

    return points


def parse_major_changes(text):
    """입법·행정예고 '주요내용' 원문을 화면용 묶음으로 나눕니다(문구는 바꾸지 않음).

    출력: [{"heading": 소제목 또는 None, "points": [변경 사항...], "notes": [주석...]}]
          글머리가 없는 원문은 줄마다 한 묶음(points에 그 줄)입니다.
    """

    groups = []

    for line in (text or "").splitlines():
        line = line.strip()

        if not line:
            continue

        if ORIGINAL_NOTE.match(line) and groups:
            groups[-1]["notes"].append(ORIGINAL_NOTE.sub("", line))
            continue

        if ORIGINAL_ITEM.match(line) or not groups:
            body = ORIGINAL_ITEM.sub("", line)
            heading = ORIGINAL_HEADING.match(body)
            body = body[heading.end():] if heading else body
            groups.append({"heading": heading.group(1).strip() if heading else None,
                           "points": _split_points(body) if ORIGINAL_ITEM.match(line) else [body], "notes": []})
        else:
            groups[-1]["points"].append(line)

    return groups


def _original_changes(record):
    """입법·행정예고의 '주요내용' 원문을 읽기 좋게 풀어 씁니다. 원문이 없으면 빈 문자열입니다.

    모델이 다시 쓴 문장이 아니라 원문 그대로이므로 AI 표시를 붙이지 않습니다. 새로 생기거나 없어지는 사항은
    '신설'·'삭제' 표시를 앞에 둡니다.
    """

    groups = parse_major_changes(record.get("major_changes"))

    if not groups:
        return ""

    def point(text):
        tag = "신설" if "신설" in text else "삭제" if "삭제" in text else None
        mark = f'<span class="report-original-tag">{tag}</span>' if tag else ""
        return f"<li>{mark}{escape(text)}</li>"

    blocks = []

    for group in groups:
        heading = f'<strong class="report-original-heading">{escape(group["heading"])}</strong>' if group["heading"] else ""
        notes = "".join(f'<li class="report-original-note">{escape(note)}</li>' for note in group["notes"])
        blocks.append(f'<li>{heading}<ul>{"".join(point(text) for text in group["points"])}{notes}</ul></li>')

    return (f'<div class="report-original"><span class="report-sub-label">원문 주요내용</span>'
            f'<ul class="report-original-list">{"".join(blocks)}</ul></div>')


def _law_changes(analysis, detail):
    """법령 개정 영향의 조항별 변경을 '조항 — 바뀐 내용' 목록 항목으로 만듭니다. 분석이 없으면 빈 문자열입니다.

    원문에 '주요내용'이 없는 문서(훈령·고시 전문 등)에 씁니다. 현행·개정을 나란히 두지 않고 바뀐 내용만 둡니다.
    """

    if not analysis or analysis["kind"] != "law" or detail is None:
        return ""

    limit = ANALYSIS_DETAIL[detail]["changes"]
    items = [item for item in analysis["result"].get("changes", []) if item.get("after")]
    items = items if limit is None else items[:limit]

    lines = "".join(f'<li><strong>{escape(item["what"])}</strong>'
                    f'<span class="report-change-row">{escape(item["after"])}</span></li>' for item in items)
    return f'<ul class="report-changes">{lines}</ul>' if lines else ""


def _ai_mark(label):
    """AI가 쓴 내용 표시. 글자 대신 반짝이(✦) 모양 아이콘을 두고, 'AI 제안' 같은 뜻은 툴팁·스크린리더로 전합니다."""

    # 별은 언제나 라벨·제목 글자 바로 뒤에 둡니다(간격은 CSS margin 하나로 통일).
    return (f'<span class="report-ai-tag" title="{label}" role="img" aria-label="{label}">'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2C12.6 7.2 16.8 11.4 22 12C16.8 12.6 12.6 16.8 12 22'
            'C11.4 16.8 7.2 12.6 2 12C7.2 11.4 11.4 7.2 12 2Z"/></svg></span>')


# 항목의 첫 칸 이름. 담당자 리포트는 법령·정책 변화 중심이라 '바뀐 내용 → 마감일' 순서로 보여줍니다.
FACT_LABELS = {"law": "바뀐 내용", "policy": "주요 내용", "verdict": "판결 내용", "incident": "핵심 내용"}
CHECK_LABEL = "확인할 점"


def _entry(item, record, domain, anchor, group, *, title_url=None, analysis=None, analysis_detail="standard", compact=False,
           siren_template=None):
    title = _link(title_url, item["title"]) if title_url else escape(item["title"])
    label = '<span class="review-label">· 검토 후보</span>' if group == "review" else ""

    # 모델이 쓰지 않은 원문 기반 항목(generated=False)에는 'AI 제안'을 붙이지 않습니다.
    ai_tag = _ai_mark("AI 제안") if item.get("generated", True) else ""
    # 법령·정책·판결 항목은 '확인할 점' 칸을 싣지 않습니다(바뀐 내용·개정 영향으로 충분). 사고 항목만 분야별 필드를 둡니다.
    # 초안 모델의 확인할 점은 reports.json에 남고 '먼저 확인' 목록 문장으로 계속 쓰입니다.
    show_action = SECTION_FEEDS.get(record.get("feed")) == "incident"
    # 사고일은 제목 아래에, 의견 제출 마감일은 바뀐 내용 다음에 둡니다.
    detail = f'<p class="report-date">사고일 {_day(record["accident_date"])}</p>' if record.get("accident_date") else ""
    deadline = (f'<dt>마감일</dt><dd class="report-deadline">공식 의견 제출 {_deadline(record)}</dd>'
                if record.get("opinion_end_date") else "")
    fact_label = FACT_LABELS.get(SECTION_FEEDS.get(record.get("feed"), "policy"), "핵심 내용")
    facts = item["facts"].splitlines()
    fact_body = escape(item["facts"])

    if len(facts) > 1:
        fact_body = '<ul class="report-findings">' + "".join(f"<li>{escape(line)}</li>" for line in facts if line.strip()) + "</ul>"

    # '바뀐 내용'은 요약 한 문단 아래에 바뀐 내용을 붙입니다. 입법·행정예고는 원문 '주요내용'을 그대로 풀어 쓰고,
    # 원문 요약이 없는 문서만 법령 에이전트가 찾은 조항별 바뀐 내용을 씁니다(현행·개정 대비는 두지 않음).
    # 개정 영향의 조항 행에는 실무 의미만 남겨 같은 문장이 두 번 나오지 않게 합니다.
    changes = _original_changes(record) or _law_changes(analysis, analysis_detail)

    if changes:
        fact_body = f'<p>{fact_body}</p>{changes}' if item["facts"].strip() else changes

    # 모델이 분야별 관점으로 조치를 쓴 항목에는 공식 예방대책 목록을 다시 붙이지 않습니다(분야·모델마다 같은 목록이 반복됨).
    # 원문은 근거의 KOSHA 링크와 reports.json의 prevention_checks에 남고, 원문 발췌로 대체한 항목에서만 목록을 보여줍니다.
    shown = item["prevention_checks"] if not item.get("generated", True) else []
    points = "".join(f"<li>{escape(line)}</li>" for line in shown)
    checks = f'<ul class="report-checks">{points}</ul>' if points else ""
    # 관련 보도와 최근 비슷한 사고는 별도 섹션 대신 그 사고 항목 안에 붙입니다.
    citations, cited_urls = _citations(item, record, domain, analysis)
    similar = [] if compact else _similar_links(record, siren_template)
    analysis_rows, merged_laws, merged_similar = _analysis_rows(
        analysis, domain, _ai_mark("AI 조사"), analysis_detail, record, similar)
    # 심층 분석의 '적용 법령'에 연결 조문을 합쳤으면 따로 '관련 법령' 행을 두지 않습니다.
    law_rows = "" if compact or merged_laws else _related_laws(record)
    return f"""
    <article id="{anchor}" class="report-item" aria-labelledby="{anchor}-title">
      <h3 id="{anchor}-title">{title} {label}</h3>
      {detail}
      <dl class="report-entry-data">
        <dt>{fact_label}{ai_tag}</dt><dd>{fact_body}</dd>
        {"" if compact or not show_action else _action_rows(item, ai_tag, checks, domain)}
        {deadline}
        {analysis_rows}
        {"" if compact else _news_rows(record, cited_urls, [] if merged_similar else similar)}
        {law_rows}
        <dt>근거</dt><dd class="report-source"><ul class="report-news-list">{citations}</ul></dd>
      </dl>
    </article>"""


def _similar_links(record, siren_template):
    """사이렌 근거에 붙은 최근 비슷한 사고(과거 사이렌) 링크 목록입니다. 각 줄은 '날짜 요약'입니다."""

    return ['<p class="report-similar">' + _link(_siren_url(siren_template, accident["siren_id"], accident["source_url"]),
                                                  f'{_day(accident["accident_date"], year=True)} {accident["summary"]}') + "</p>"
            for accident in record.get("similar_accidents", ())]


def _news_rows(record, listed=(), similar=()):
    """현장 사고 항목 안에 붙이는 '관련 보도'(검증 기사 링크) 행과, 심층 분석이 없을 때의 '유사 사례' 행입니다.

    입력: record(사이렌 근거), listed(이미 근거 행에 넣은 URL), similar(심층 분석에 합치지 못한 최근 비슷한 사고 링크)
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

    rows = f'<dt>관련 보도</dt><dd class="report-source"><ul class="report-news-list">{"".join(news)}</ul></dd>' if news else ""

    if similar:
        rows += f'<dt>유사 사례</dt><dd>{_labeled("최근 비슷한 사고", similar)}</dd>'

    return rows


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

    sources = flow.get("sources", {})
    kept = []

    for insight in flow["insights"]:
        # 리포트 항목 수 집계나 '비슷'·'감소'·'표본 적음' 판정을 옮긴 문장은 각 사고의 '통계·추세'와 겹치므로 뺍니다.
        text = " ".join(sentence for sentence in SENTENCE.split(_clean(insight["text"]))
                        if sentence and "집계" not in sentence and not FLAT_TREND.search(sentence))
        kinds = {sources.get(key, {}).get("kind") for key in insight.get("evidence_ids", ())}

        # 과거 리포트와 이어지거나 실제로 '증가'한 추세일 때만 인사이트로 봅니다. '비슷'·'감소' 추세나 집계만 옮긴
        # 문장은 각 사고의 '통계·추세'와 겹치므로 싣지 않습니다.
        if text and ("past_report" in kinds or ("trend" in kinds and "증가" in text)):
            kept.append(text)

    if not kept:
        return ""

    # 글머리표 없이 인사이트마다 문단으로 둡니다.
    items = "".join(f"<p>{escape(text)}</p>" for text in kept)
    return f"""
  <section aria-labelledby="flow-title">
    <h2 id="flow-title">최근 동향{_ai_mark("AI 분석")}</h2>
    <div class="report-item report-flow">{items}</div>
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
    """담당 분야 리포트를 공문서 양식으로 그립니다. '먼저 확인' 아래에 출처 기준 4개 섹션(현장 사고·법령·판결·고용노동부 보도자료)을 둡니다.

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
            # 마감 임박 건은 머리글의 '주요 마감일' 표에 이미 있으므로 '먼저 확인'에 다시 싣지 않습니다.
            continue

        anchor = anchors[key]

        priority_lines.append(f'<li><a href="#{anchor}">{escape(item["title"])}</a> — {text}</li>')

    if priority_lines:
        priority_body = f'<ul>{"".join(priority_lines)}</ul>'
    else:
        status = "우선 조치 항목이 없습니다." if entries else "전날 게시분 기준으로 새로 배정된 소식이 없습니다."
        priority_body = f'<p>{status}</p>'

    # 먼저 확인할 항목이 없는 날은 빈 칸을 두지 않습니다. 소식이 아예 없는 리포트는 안내 문구를 남깁니다.
    priority_section = "" if not priority_lines and entries else f"""
  <section aria-labelledby="priority-title">
    <h2 id="priority-title">먼저 확인 {_count(len(priority_lines))}</h2>
    <div class="report-item report-priority">{priority_body}</div>
  </section>"""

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
{priority_section}{sections}{_flow_section(bundle.get("insights", {}).get(domain))}
</article>""")


