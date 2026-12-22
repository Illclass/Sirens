# SafeSiren

![SafeSiren 대표 배너](./docs/images/hero-banner.png)

**중대재해 사이렌 · 고용노동부 · 안전보건 법령 · 산재/판결 뉴스**를 매일 새벽 배치가 자동 수집·분석하고,  
**실시간 웹 대시보드 · AI 에이전트 브리핑 · 담당 업무 분야(`M1`~`M7`) 맞춤형 일일 리포트 PDF 및 정기 메일 발송**까지 자동화하는 안전보건 통합 플랫폼입니다.

---

## 시스템 아키텍처

![SafeSiren 시스템 아키텍처](./docs/images/architecture.jpg)

---

## 핵심 기능

### 1. 업무 브리핑 홈 & 4종 수집 소식 아카이빙 (`#home` · `#news`)
- **데일리 수집 대시보드**: 월별 수집 달력·일자별 수집 도넛 차트로 당일 수집된 중대재해 사이렌, 법령, 뉴스, 고용노동부 소식을 한눈에 파악합니다.
- **통합 소식 아카이빙**: 4종 출처 필터·기간·키워드 검색으로 원문 상세, 제·개정 조문, AI 요약 및 연관 법령·판결 뉴스를 조회합니다.

![업무 브리핑 홈 및 수집 소식 아카이빙](./docs/images/01-home-news.gif)

---

### 2. Sirens Agent 실시간 브리핑 (`#ax`)
- **사고 패턴 추출 & 통계 대조**: 신규 중대재해 사이렌 사고를 심층 분석해 아이소메트릭 일러스트·현장 수칙·관련 법령을 제시하고, 3개년 같은 분기 공식 사망사고 통계와 대조합니다.
- **재해 전망 & 날씨별 현장 위험**: 분기별 사망자 전망, 전년 대비 업종·재해유형 증감(`올해 흐름`), 기상청 예보 기반 계절·날씨별 현장 대비 항목을 한 화면에서 브리핑하고 PDF로 내보냅니다.

![Sirens Agent 실시간 브리핑](./docs/images/02-agent-briefing.gif)

---

### 3. 공식 중대재해 통계 분석 (`#stats`)
- **고용노동부 공식 사망사고 통계 시각화**: 연도·누적 분기별로 업종·재해유형·규모·지역 순위와 전년 동기 대비 증감(`사망사고 건수` · `사망자 수` 도넛 게이지)을 비교합니다.
- **AI 통계 요약 & 날씨별 위험**: 단순 수치 나열 대신 핵심 증감 원인을 AI가 요약해 제공하고, 당월 계절·기상 위험 요소를 상단에 함께 표시합니다.

![공식 중대재해 통계](./docs/images/03-stats.gif)

---

### 4. AI 전사 일일 브리핑 vs 담당자(`M1`~`M7`) 맞춤 리포트 (`#inbox`)
- **전사 데일리 리포트 (`DAILY`)**: 모든 담당자가 공통으로 확인해야 할 당일 법령 제·개정, 중대재해 사이렌, 고용노동부 안전보건 소식과 오늘의 인사이트를 종합합니다.
- **담당자 맞춤 리포트 (`CUSTOM`, `M1`~`M7`)**: 담당 업무 분야에 배정된 판결·법령·정책 변화만 선별해 **최근 동향 → 확인할 점 → 핵심 내용** 구조로 매일 오전 08:20 정기 메일과 받은 소식함으로 전달합니다.

| 전사 데일리 리포트 (`DAILY`) | 담당자 맞춤 리포트 (`M1 CUSTOM`) |
| :---: | :---: |
| ![전사 데일리 리포트](./docs/images/04-report-daily.gif) | ![담당자 맞춤 리포트](./docs/images/05-report-custom-m1.gif) |

---

### 5. 기획담당자(`ADMIN`) 정기 메일 발송 현황 관리 (`#dispatch`)
- **발송 결과 및 열람 추적**: 날짜별 전사(`DAILY`) 리포트 발송 성공률·실패 사유와 `M1`~`M7` 담당 분야별 맞춤 리포트 발행·열람 현황을 한눈에 관리합니다.
- **분산 락 & 자동 재시도**: Spring Scheduling + Redis `ShedLock`으로 다중 파드 중복 발송을 차단하고, S3 PDF 준비 대기 및 지수 백오프(`5분 → 15분 → 60분`) 자동 재시도를 수행합니다.

![기획담당자 발송 현황 관리](./docs/images/06-admin-dispatch.gif)

---

## 기술 스택 & 품질 검증

| 영역 | 주요 기술 |
| :--- | :--- |
| **AI / Pipeline** | Python 3.11, OpenAI API (`gpt-6-luna`, `text-embedding-3-small`), LangGraph, PaddleOCR (`PP-OCRv5`), Chromium PDF, PostgreSQL `pgvector` |
| **Backend** | Java 21, Spring Boot 3.3.5, Spring Security 6, JJWT, Spring Data JPA, Redis 7 (Lettuce), ShedLock, AWS SDK v2 (S3), Spring Mail |
| **Frontend** | React 19, TypeScript 5.7, Vite 6, Tailwind CSS 4, Axios, Lenis, jsPDF, Nginx |
| **Infra / CI·CD** | AWS EKS, ECR, RDS, S3, EBS (`gp3`), Kubernetes (HPA · CronJob · Ingress), Prometheus · Grafana Loki, GitHub Actions (AWS OIDC) |
| **테스트 · 품질** | Backend JUnit 249개 · AI unittest 956개 · Playwright E2E 40개 · k6 부하 테스트 (`P95 161.5ms`) · Swagger OpenAPI |

---

## 레포지토리 구조 및 상세 문서

이 저장소는 4개의 서비스 레포지토리를 하나로 통합한 모노레포입니다. 각 모듈의 로컬 실행 방법, 환경변수, API 명세 및 EKS 운영 가이드는 하위 README에서 확인할 수 있습니다.

```text
sirens/
├── ai/        # 데이터 수집 · OCR · LangGraph 분석 · 일일/맞춤 리포트 PDF 생성 배치
├── backend/   # Spring Boot REST API · JWT/Redis 인증 · 정기 리포트 메일 발송 서버
├── front/     # React 웹 대시보드 · 에이전트 브리핑 UI · 통계 시각화
├── infra/     # AWS EKS Kubernetes 매니페스트 · HPA · CronJob · CI/CD 워크플로
└── docs/      # 루트 README용 대표 배너 · 아키텍처 · 기능별 데모 GIF
```

- [AI 파이프라인 · 에이전트 리포트 가이드 (`ai/README.md`)](./ai/README.md)
- [Backend API · 인증 · 메일 배치 가이드 (`backend/README.md`)](./backend/README.md)
- [Frontend 화면 구조 · 로컬 실행 가이드 (`front/README.md`)](./front/README.md)
- [Infra EKS 아키텍처 · 배포 운영 가이드 (`infra/README.md`)](./infra/README.md)
