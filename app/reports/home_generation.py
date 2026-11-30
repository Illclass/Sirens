"""홈 'AI 전체 요약' 카드 문장을 일일 리포트 배치에서 한 번 생성합니다.

- 입력은 전사 브리핑에 실린 보고 대상일 소식(제목·요약 문장)입니다. DB에 적재되는 DAILY 본문과 같은 자료를 씁니다.
- 모델은 네 섹션을 아우르는 한 줄 요약(overview)과, 섹션별 대표 소식 카드의 짧은 제목·요약을 씁니다.
  대표 소식은 코드가 고릅니다(home_summary.pick_highlights). 모델은 고르지 않습니다.
- 원문에 없는 숫자, 글자 수 초과, 카드 누락·추가는 한 번 다시 요청하고, 그래도 안 되면 실패로 돌려줍니다.
  실패하면 홈 카드는 브리핑 문장을 그대로 씁니다.
"""
import json
from datetime import date

from openai import ContentFilterFinishReasonError, LengthFinishReasonError, OpenAI
from pydantic import BaseModel

from app.reports.drafting import _completion_options, _is_reasoning_model, _numbers, _source_numbers
from app.reports.home_summary import HOME_SECTIONS, briefing_items, pick_highlights
from app.reports.store import build_paragraphs, unassigned_paragraphs

OVERVIEW_CHARS = 120
TITLE_CHARS = 30
SUMMARY_CHARS = 80

PROMPT = f"""너는 회사 안전보건 담당자를 위한 홈 화면 'AI 전체 요약'을 쓴다.
입력은 하루 동안 모은 안전보건 소식(중대재해 뉴스·사이렌·법령·고용노동부 소식)과 그중 카드로 보여 줄 대표 소식 목록이다.
- overview: 그날 소식 전체를 아우르는 1~2문장, {OVERVIEW_CHARS}자 이내. 섹션별 건수를 나열하지 말고 무엇이 중요한지 쓴다.
  사망 사고가 있으면 사고 유형을 먼저 언급한다.
- topics: 입력의 topic_ids와 같은 근거 ID마다 하나씩, 같은 순서로 쓴다.
  title은 {TITLE_CHARS}자 이내 명사형, summary는 {SUMMARY_CHARS}자 이내 한 문장(~했다/~한다 체)이다.
- 입력에 있는 사실만 쓴다. 입력에 없는 숫자, 기관명, 원인, 평가를 만들지 않는다. 지명·업체명은 꼭 필요할 때만 쓴다.
- 법령·규정·고시·지침의 이름은 입력 title에 적힌 현재 이름을 한 글자도 바꾸지 않고 쓴다.
  줄이거나, 일부만 떼어 쓰거나, 개정 후 바뀔 새 이름으로 부르지 않는다.
  글자 수가 모자라면 이름을 줄이지 말고 '집무규정 개정안'처럼 이름을 빼고 종류만 쓴다.
- 링크, 따옴표 강조, 이모지는 쓰지 않는다."""


class GeneratedTopic(BaseModel):
    evidence_id: str
    title: str
    summary: str


class GeneratedHome(BaseModel):
    overview: str
    topics: list[GeneratedTopic]


class HomeSummaryError(ValueError):
    pass


def home_source(bundle, payload):
    """모델 입력. DB에 적재될 DAILY 본문으로 브리핑 소식과 대표 소식을 고릅니다(홈 조회와 같은 함수)."""

    target = date.fromisoformat(bundle["period"]["end"])
    items = briefing_items(build_paragraphs(bundle, payload) + unassigned_paragraphs(bundle, payload), target)
    topics = pick_highlights(items)
    counts = {label: sum(item["section"] == code for item in items) for code, label in HOME_SECTIONS.items()}
    return {
        "target_date": target.isoformat(),
        "counts": counts,
        "items": [{"evidence_id": item["evidence_id"], "section": item["section_name"], "title": item["title"],
                   "summary": item["summary"], "fatal": item["fatal"]} for item in items],
        "topic_ids": [topic["evidence_id"] for topic in topics],
    }


def validate_home(parsed, source):
    """모델 응답을 검사해 저장할 dict로 바꿉니다. 문제가 있으면 HomeSummaryError를 냅니다."""

    allowed = set().union(*(_source_numbers(f"{item['title']} {item['summary']}") for item in source["items"]))
    # 섹션별·전체 건수와 보고 대상일(연·월·일)은 모델이 요약에 쓸 수 있는 숫자입니다.
    allowed |= {str(count) for count in source["counts"].values()} | {str(len(source["items"]))}
    target = date.fromisoformat(source["target_date"])
    allowed |= {str(target.year), str(target.year % 100), str(target.month), str(target.day)}
    problems = []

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

        return text

    overview = check("overview", parsed.overview, OVERVIEW_CHARS)
    ids = [topic.evidence_id for topic in parsed.topics]

    if ids != source["topic_ids"]:
        problems.append(f"topics의 근거 ID는 {source['topic_ids']}와 같은 순서여야 합니다(현재 {ids}).")

    topics = [{"evidence_id": topic.evidence_id,
               "title": check(f"{topic.evidence_id} title", topic.title, TITLE_CHARS),
               "summary": check(f"{topic.evidence_id} summary", topic.summary, SUMMARY_CHARS)}
              for topic in parsed.topics]

    if problems:
        raise HomeSummaryError(" ".join(problems))

    return {"overview": overview, "topics": topics}


def generate_home_summary(source, *, client=None, model):
    """홈 요약 문장을 만듭니다. 소식이 없는 날은 모델을 부르지 않습니다.

    출력: {"source", "model", "overview", "topics"}. 재시도 후에도 검사에 실패하면 HomeSummaryError를 냅니다.
    """

    if not source["items"]:
        return {"source": source, "model": None, "overview": "보고 대상일에 새로 모은 안전보건 소식이 없습니다.",
                "topics": []}

    client = client or OpenAI(timeout=180 if _is_reasoning_model(model) else 55, max_retries=1)
    prompt = PROMPT
    error = None

    for _ in range(2):
        try:
            response = client.chat.completions.parse(
                model=model, store=False, **_completion_options(model),
                messages=[{"role": "system", "content": prompt},
                          {"role": "user", "content": json.dumps(source, ensure_ascii=False)}],
                response_format=GeneratedHome,
            )
            parsed = response.choices[0].message.parsed

            if parsed is None:
                raise HomeSummaryError("모델이 구조화 응답을 반환하지 않았습니다.")

            return {"source": source, "model": model, **validate_home(parsed, source)}
        except (HomeSummaryError, LengthFinishReasonError, ContentFilterFinishReasonError) as caught:
            error = caught
            prompt = PROMPT + f"\n직전 응답 검사에서 다음 문제가 발생했다. 모두 정정하라. {caught}"

    raise HomeSummaryError(f"홈 요약 생성 실패: {error}")
