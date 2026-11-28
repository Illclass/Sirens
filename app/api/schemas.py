"""조회 API의 응답 형식입니다. 스웨거(/ai/docs)에 스키마와 예시로 표시됩니다.

리포트 항목(ReportItem)은 app/reports/store.py가 report.body_paragraphs에 적재하는 형식을 그대로 돌려주며,
여기에 없는 필드도 그대로 통과시킵니다(extra="allow").
"""
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


ITEM_EXAMPLE = {
    "kind": "SECTION",
    "evidence_id": "siren:6d21acf4-2ba3-5de9-b77e-234592f7b311",
    "content_id": 1015,
    "domain": "M5",
    "group": "primary",
    "section": "incident",
    "feed": "KOSHA_SIRENS",
    "title": "지붕패널 설치 작업 중 채광창을 밟고 떨어져 사망",
    "facts": "경남 김해시 물류창고 지붕 위에서 지붕패널 설치 작업을 위해 이동하던 중 채광창을 밟고 떨어져 사망했다.",
    "details": [
        {"label": "위험성평가 재검토", "text": "지붕 작업 위험성평가에서 이동 중 채광창을 밟거나 추락할 위험이 빠지지 않았는지 확인합니다."},
        {"label": "감소대책", "text": "채광창에는 견고한 구조의 덮개를 설치하고 안전대 부착설비를 평가표에 반영합니다."},
    ],
    "body": "경남 김해시 물류창고 지붕 위에서 지붕패널 설치 작업을 위해 이동하던 중 채광창을 밟고 떨어져 사망했다.\n\n"
            "위험성평가 재검토 — 지붕 작업 위험성평가에서 이동 중 채광창을 밟거나 추락할 위험이 빠지지 않았는지 확인합니다.",
    "imageContentId": 1015,
    "citations": [{"source": "description", "quote": "채광창을 밟고 떨어져 사망", "chunk_id": None, "page_number": None,
                   "source_url": "https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?atcflNo=CSA2026111715082759515022&atcflSeq=1"}],
    "priority_line": "지붕 작업 전 채광창 덮개와 추락 위험 장소의 안전대 부착설비·착용·체결을 확인합니다.",
    "ai_impact": None,
    "accident_date": "2026-11-11",
    "published_date": "2026-11-12",
    "accident_type": "떨어짐",
    "region": "경남 김해시",
    "cause_object": None,
    "source_url": "https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?atcflNo=CSA2026111715082759515022&atcflSeq=1",
    "analysis": {
        "kind": "incident",
        "causes": ["추정: 채광창에 견고한 덮개나 안전한 이동용 발판이 설치되지 않았을 가능성이 있다."],
        "rules": ["산업안전보건기준에 관한 규칙 제45조(지붕 위에서의 위험 방지)"],
        "similar": ["재해조사보고서 2023-07-17 부산 사하구 태양광발전소 지붕 추락 사고"],
        "trends": [],
        "history": [],
    },
}


class HealthResponse(BaseModel):
    status: str = Field(examples=["ok"])


class ErrorResponse(BaseModel):
    status: str = Field(examples=["error"])
    error: str = Field(description="오류 종류(접속 정보는 담지 않음)", examples=["OperationalError"])


class NotFoundResponse(BaseModel):
    detail: str = Field(examples=["해당 날짜의 일일 리포트가 없습니다."])


class TrendBlock(BaseModel):
    """'최근 동향' 블록. 전사 리포트에서는 제목에 분야가 붙습니다(예: 'M5 최근 동향')."""

    title: str = Field(examples=["최근 동향"])
    body: str = Field(examples=["최근 30일 사이렌 '떨어짐'은 16건으로 직전 10건보다 증가했다. 고소 작업 전 추락 방호 상태를 확인하는 데 특별히 신경 써야 한다."])


class DailyReportSummary(BaseModel):
    report_id: int = Field(examples=[6])
    report_date: date = Field(examples=["2026-11-18"])
    title: str = Field(examples=["안전보건 일일 리포트 2026-11-18"])
    headline: str | None = Field(description="분야별 항목 수 한 줄", examples=["M1 0건 · M2 1건 · M3 1건 · M4 1건 · M5 5건 · M6 5건 · M7 0건"])
    summary: str | None = Field(description="'먼저 확인' 항목(분야 · 제목, 줄마다 하나)",
                                examples=["M2 · 고용노동부와 그 소속기관 직제 시행규칙 일부개정령(안) 입법예고\nM5 · 크레인 인양 중 해체한 클램프가 구조물에 걸려 튕긴 사고"])
    domains: dict[str, int] = Field(description="분야별 항목 수(주 담당 + 참조, 검토 후보 제외)",
                                    examples=[{"M1": 0, "M2": 1, "M3": 1, "M4": 1, "M5": 5, "M6": 5, "M7": 0}])
    trends: list[TrendBlock] = Field(default_factory=list, description="분야별 '최근 동향'")


class Detail(BaseModel):
    label: str
    text: str


class Citation(BaseModel):
    source: str = Field(description="인용한 원문 위치(description, body, 청크 ID 등)")
    quote: str | None = None
    chunk_id: str | None = None
    page_number: int | None = None
    source_url: str | None = None


class AiImpact(BaseModel):
    task: str = Field(description="AI가 판단한 영향 업무")
    reason: str = Field(description="판단 이유")


class ReportItem(BaseModel):
    """리포트 항목 하나. 사고·법령·판결·보도자료 공통 형식이며 출처에 따라 일부 필드는 비어 있습니다."""

    model_config = ConfigDict(extra="allow", json_schema_extra={"examples": [ITEM_EXAMPLE]})

    kind: str | None = Field(default=None, description="블록 종류(항목은 SECTION)")
    evidence_id: str = Field(description="근거 ID(siren:<UUID> 또는 document:<ID>)")
    content_id: int | None = None
    domain: str = Field(description="담당 분야 M1~M7")
    group: str = Field(description="primary(주 담당) 또는 references(참조)")
    section: str = Field(description="incident(현장 사고)·law(법령·제도)·verdict(판결·수사)·policy(보도자료)")
    feed: str | None = Field(default=None, description="원천 피드 코드(KOSHA_SIRENS, MOEL_PRESS 등)")
    title: str
    facts: str = Field(description="핵심 내용")
    body: str | None = Field(default=None, description="화면용 본문(핵심 내용, 확인 항목, 심층 분석 요약을 문단으로 이은 것)")
    imageContentId: int | None = Field(default=None, description="사이렌 카드 이미지를 가진 콘텐츠 ID(사이렌만)")
    citations: list[Citation] = Field(default_factory=list, description="본문 근거로 인용한 원문 대목")
    details: list[Detail] = Field(default_factory=list, description="분야별 확인 항목(업무 영향 등)")
    priority_line: str = Field(default="", description="'먼저 확인'에 오른 경우 그 문장")
    ai_impact: AiImpact | None = Field(default=None, description="AI 업무 영향 판단으로 붙은 참조일 때 그 이유")
    accident_date: date | None = None
    published_date: date | None = None
    accident_type: str | None = None
    region: str | None = None
    cause_object: str | None = None
    source_url: str | None = None
    analysis: dict | None = Field(default=None, description="심층 분석 요약(사고: 원인·조문·유사 사례, 법령: 배경·변경·의무)")


class DomainReport(BaseModel):
    report_id: int = Field(description="분야별 리포트(CUSTOM) ID. 분야별 리포트가 없는 날짜는 전사 리포트 ID", examples=[3])
    report_date: date = Field(examples=["2026-11-13"])
    domain: str = Field(examples=["M5"])
    title: str | None = Field(default=None, examples=["M5 위험성평가·중대재해 대응 일일 리포트 2026-11-13"])
    headline: str | None = Field(default=None, examples=["M5 4건"])
    summary: str | None = Field(default=None, description="'먼저 확인' 항목 제목(줄마다 하나)",
                                examples=["지붕패널 설치 작업 중 채광창을 밟고 떨어져 사망"])
    trends: list[TrendBlock] = Field(default_factory=list, description="'최근 동향'")
    items: list[ReportItem]


ERRORS = {
    503: {"model": ErrorResponse, "description": "DB 연결·조회 실패"},
}
NOT_FOUND = {
    404: {"model": NotFoundResponse, "description": "리포트가 없거나 분야 코드가 잘못됨"},
}
