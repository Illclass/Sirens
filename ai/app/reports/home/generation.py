"""홈 'AI 전체 요약'의 화면값(①건수 ②오늘의 이슈)을 일일 리포트 배치에서 한 번 만듭니다.

- 입력은 DB에 적재되는 DAILY 본문과 같은 전사 브리핑 소식, 그리고 원본 근거(evidence.json)의 판결·입법예고입니다.
- 이슈는 코드가 고릅니다(home_issues.select_issues). 모델은 고른 이슈의 짧은 제목과 설명만 씁니다.
- 원문에 없는 숫자, 글자 수 초과, 이슈 누락·추가는 한 번 다시 요청합니다. 그래도 안 되거나 모델 호출이 실패하면
  원문 제목·첫 문장으로 채운 대체 문장(generated=false)을 저장해 홈 화면이 비지 않게 합니다.
"""
import json
import re
from datetime import date

from openai import ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI
from pydantic import BaseModel

from app.reports.daily.drafting import _completion_options, _is_reasoning_model, _numbers, _source_numbers
from app.reports.home.issues import accident_candidates, deadline_candidates, penalty_candidates, select_issues
from app.reports.home.summary import _shortened, briefing_items, section_counts
from app.reports.daily.store import build_paragraphs, unassigned_paragraphs

TITLE_CHARS = 30
# 이슈 설명 끝의 당부입니다. 홈 요약은 사실만 씁니다.
ADVICE_END = re.compile(r"(?:[가-힣]야\s*(?:한다|합니다)|필요(?:하다|합니다)|바(?:란다|랍니다))\.?$")
# 이슈 설명은 존댓말로 씁니다. "~다."로 끝나는 반말('~니다.' 제외)입니다.
PLAIN_END = re.compile(r"(?<!니)다\.?$")
SUMMARY_CHARS = 80

PROMPT = f"""너는 회사 안전보건 담당자를 위한 홈 화면 'AI 전체 요약'의 '오늘의 이슈' 문장을 쓴다.
입력 issues는 코드가 고른 이슈 1~2건이다. 고르거나 빼지 말고 같은 evidence_id마다 하나씩, 같은 순서로 쓴다.
- type: accident는 인명 피해가 큰 사고, penalty는 형량이 높은 판결, deadline은 의견 제출 마감이 임박한 입법·행정예고다.
- title: {TITLE_CHARS}자 이내 명사형. 사고는 무슨 작업 중 어떤 사고인지, 판결은 어떤 사고의 누구에게 어떤 처벌인지 쓴다.
- summary: {SUMMARY_CHARS}자 이내 한 문장(존댓말, ~했습니다/~합니다 체). "~다."로 끝나는 반말은 쓰지 않는다. 무슨 일이 있었는지 사실만 쓴다.
  '~해야 합니다', '살펴야 합니다', '점검이 필요합니다' 같은 당부로 끝내지 않는다.
  highlight(핵심 수치)는 화면에 따로 표시되므로 summary에서 되풀이하지 않아도 된다.
- 입력에 있는 사실만 쓴다. 입력에 없는 숫자, 기관명, 원인, 평가를 만들지 않는다. 지명·업체명은 꼭 필요할 때만 쓴다.
- 법령·규정·고시·지침의 이름은 입력 title에 적힌 현재 이름을 한 글자도 바꾸지 않고 쓴다.
  줄이거나, 일부만 떼어 쓰거나, 개정 후 바뀔 새 이름으로 부르지 않는다.
  글자 수가 모자라면 이름을 줄이지 말고 '집무규정 개정안'처럼 이름을 빼고 종류만 쓴다.
- 링크, 따옴표 강조, 이모지는 쓰지 않는다."""


class GeneratedIssue(BaseModel):
    evidence_id: str
    title: str
    summary: str


class GeneratedHome(BaseModel):
    issues: list[GeneratedIssue]


class HomeSummaryError(ValueError):
    pass


def home_source(bundle, payload):
    """홈 화면값의 입력. 건수는 DB에 적재될 DAILY 본문(홈 조회와 같은 함수)으로, 이슈는 원본 근거까지 보고 고릅니다."""

    period = bundle["period"]
    target = date.fromisoformat(period["end"])
    as_of = date.fromisoformat(period["as_of"])
    items = briefing_items(build_paragraphs(bundle, payload) + unassigned_paragraphs(bundle, payload), target)
    evidence = payload["evidence"]
    issues = select_issues(accident_candidates(items), penalty_candidates(evidence, target),
                           deadline_candidates(evidence, as_of))
    return {"target_date": target.isoformat(), "as_of": as_of.isoformat(), "total": len(items),
            "counts": section_counts(items), "issues": issues}


def fallback_issues(source):
    """모델 없이 원문 제목·첫 문장으로 채운 이슈 문장입니다."""

    return [{"evidence_id": issue["evidence_id"], "title": _shortened(issue["title"], TITLE_CHARS),
             "summary": _shortened(issue["brief"], SUMMARY_CHARS)} for issue in source["issues"]]


def validate_home(parsed, source):
    """모델 응답을 검사해 저장할 이슈 문장 목록으로 바꿉니다. 문제가 있으면 HomeSummaryError를 냅니다."""

    expected = [issue["evidence_id"] for issue in source["issues"]]
    ids = [issue.evidence_id for issue in parsed.issues]
    problems = [] if ids == expected else [f"issues의 근거 ID는 {expected}와 같은 순서여야 합니다(현재 {ids})."]
    target = date.fromisoformat(source["target_date"])
    as_of = date.fromisoformat(source["as_of"])
    dates = {str(value) for day in (target, as_of) for value in (day.year, day.year % 100, day.month, day.day)}
    results = []

    for written, issue in zip(parsed.issues, source["issues"]):
        # 이슈마다 자기 원문(제목·본문·핵심 수치·마감일)에 있는 숫자만 씁니다.
        allowed = _source_numbers(" ".join(filter(None, (issue["title"], issue["text"], issue["highlight"],
                                                          issue.get("deadline"))))) | dates

        def check(label, text, limit):
            text = " ".join(text.split())

            if not text:
                problems.append(f"{label}이 비었습니다.")
            elif len(text) > limit:
                problems.append(f"{label}이 {limit}자를 넘었습니다(현재 {len(text)}자).")

            if unknown := sorted(_numbers(text) - allowed):
                problems.append(f"{label}에 입력에 없는 숫자({', '.join(unknown)})가 있습니다.")

            if "http" in text:
                problems.append(f"{label}에 링크를 쓰지 마세요.")

            if ADVICE_END.search(text):
                problems.append(f"{label}이 당부로 끝납니다. 무슨 일이 있었는지 사실만 쓰세요.")
            elif label.endswith("summary") and PLAIN_END.search(text):
                problems.append(f"{label}이 반말로 끝납니다. '~했습니다/~합니다'로 쓰세요.")

            return text

        results.append({"evidence_id": written.evidence_id,
                        "title": check(f"{written.evidence_id} title", written.title, TITLE_CHARS),
                        "summary": check(f"{written.evidence_id} summary", written.summary, SUMMARY_CHARS)})

    if problems:
        raise HomeSummaryError(" ".join(problems))

    return results


def generate_home_summary(source, *, client=None, model):
    """이슈 문장을 만듭니다. 이슈가 없는 날은 모델을 부르지 않습니다.

    출력: {"source", "model", "issues", "generated"}. 재시도 후에도 검사에 실패하면 HomeSummaryError를 냅니다.
    """

    if not source["issues"]:
        return {"source": source, "model": None, "issues": [], "generated": False}

    client = client or OpenAI(timeout=180 if _is_reasoning_model(model) else 55, max_retries=1)
    prompt = PROMPT
    request = {"target_date": source["target_date"],
               "issues": [{key: issue.get(key) for key in ("evidence_id", "type", "title", "highlight", "deadline", "text")}
                          for issue in source["issues"]]}
    error = None

    for _ in range(2):
        try:
            response = client.chat.completions.parse(
                model=model, store=False, **_completion_options(model),
                messages=[{"role": "system", "content": prompt},
                          {"role": "user", "content": json.dumps(request, ensure_ascii=False)}],
                response_format=GeneratedHome,
            )
            parsed = response.choices[0].message.parsed

            if parsed is None:
                raise HomeSummaryError("모델이 구조화 응답을 반환하지 않았습니다.")

            return {"source": source, "model": model, "issues": validate_home(parsed, source), "generated": True}
        except (HomeSummaryError, LengthFinishReasonError, ContentFilterFinishReasonError) as caught:
            error = caught
            prompt = PROMPT + f"\n직전 응답 검사에서 다음 문제가 발생했다. 모두 정정하라. {caught}"

    raise HomeSummaryError(f"홈 요약 생성 실패: {error}")
