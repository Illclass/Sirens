# SafeSiren Infrastructure

SafeSiren 안전보건 플랫폼의 Kubernetes(AWS EKS) 매니페스트 및 배포·스케줄링 자동화 저장소입니다.  
실시간 웹·API 서비스(`react`, `spring`, `redis`)와 고부하 수집·리포트 배치(`CronJob` 3종)를 워크로드별로 격리 운영하며, 무중단 롤링 배포·시간대별 HPA 스케일링·최소 권한 시크릿 주입·정적/서버 사이드 매니페스트 검증 파이프라인을 관리합니다.

---

## 1. 아키텍처 및 운영 개요

- **클러스터 / 네임스페이스**: AWS EKS (`ap-northeast-2`, Namespace `u2-3`, 운영 쿼터 `4 vCPU / 8 GiB`)
- **트래픽 진입점 (`Ingress`)**: 단일 도메인(`https://u2-3.skala-us.com`, TLS `team-tls`) 경로 기반 분리
  - `/` → `react-svc:80` (`safe-ingress`): 정적 에셋 다중 요청이 차단되지 않도록 Rate Limit 미적용
  - `/api` → `spring-svc:8080` (`safe-api-ingress`): API 보호용 Rate Limit 적용 (`25 rps`, burst `4x`, 동시 연결 `40`)
- **컨테이너 레지스트리**: Amazon ECR (`IMMUTABLE` 불변 태그 `<service>-<commit-sha>`, 노드 IAM 권한으로 Pull)
- **데이터 및 스토리지 연동**:
  - **Amazon RDS**: PostgreSQL + `pgvector` (`secret/rds-credentials`)
  - **Amazon S3**: 원본 이미지·첨부문서·리포트 PDF 비공개 보관 (`configmap/s3-config`, `serviceAccountName: s3-access`)
  - **Redis 7**: 클러스터 내부 단일 캐시 파드 (JWT Refresh 토큰 해시 및 Spring `ShedLock` 분산 락)
  - **Amazon EBS (`gp3` PVC)**: AI 수집·리포트 배치의 상태 및 중간 산출물 영속화
- **모니터링 / 로깅**: Prometheus `ServiceMonitor`(`spring` `/actuator/prometheus`) + Grafana Loki 단일 라인 JSON 로그 수집

---

## 2. 디렉터리 및 파일 구성

```text
infra/
├── .github/workflows/
│   ├── pr-check.yml           # PR 시 YAML 문법·중복 키·중복 env·K8s 스키마(kubeconform) 정적 검증
│   ├── deploy.yml             # main 반영 시 라이브 이미지·HPA 보존 → 서버 dry-run → EKS 배포·롤아웃 검증
│   └── scale-schedule.yml     # 평일 주간(min=2) ↔ 야간·주말(min=1) HPA 자동/수동 스케일링
├── k8s/
│   ├── react-deploy.yaml      # 프론트엔드(Nginx) Deployment & ClusterIP Service
│   ├── spring-deploy.yaml     # 백엔드(Spring Boot) Deployment & ClusterIP Service
│   ├── redis-deploy.yaml      # Redis 7 캐시 Deployment(Recreate) & ClusterIP Service
│   ├── ai-batch-cronjob.yaml  # 일일 AI 수집·리포트 CronJob 3종 (sirens, moel, daily-report)
│   ├── ingress.yaml           # 웹(/) · API(/api, Rate Limit) Nginx Ingress 2종
│   ├── hpa.yaml               # 웹·API HorizontalPodAutoscaler 2종 (CPU 70%, max 3)
│   └── servicemonitor.yaml    # Spring Actuator Prometheus 수집용 ServiceMonitor (kubectl 수동 관리)
├── app-secret.yaml.example    # 클러스터 app-secret 생성용 키 템플릿 (실제 비밀값 미포함)
└── .gitignore                 # 실제 *secret.yaml 및 .env 커밋 차단
```

---

## 3. 워크로드 구성 및 리소스 기준

### 1) 상시 운영 서비스 (`Deployment` 3종)

| 워크로드 | 리소스명 | Requests (CPU / Mem) | Limits (CPU / Mem) | 주요 운영 설정 |
| :--- | :--- | :---: | :---: | :--- |
| **Frontend** | `react-deploy` | `30m` / `64Mi` | `80m` / `128Mi` | `RollingUpdate`(`maxSurge: 1`, `maxUnavailable: 0`), `podAntiAffinity` 노드 분산, `/health` Probe, `preStop`(`sleep 5 && nginx -s quit`) |
| **Backend** | `spring-deploy` | `150m` / `384Mi` | `600m` / `768Mi` | `RollingUpdate`(`maxSurge: 1`, `maxUnavailable: 0`), `podAntiAffinity`, `startupProbe`(최대 90s)·`readiness`·`liveness`, `preStop`(`sleep 5`), `s3-access` |
| **Cache** | `redis-deploy` | `20m` / `32Mi` | `50m` / `96Mi` | 단일 인스턴스(`Recreate`), 비루트(`uid 999`, 모든 Linux capability 제거), `--maxmemory 48mb --maxmemory-policy volatile-lru`, RDB/AOF 스냅샷 비활성화(fork OOM 방지), `REDIS_PASSWORD` 조건부 인증 |

- **상시 리소스 합계**:
  - 야간·주말 (`minReplicas=1`): Requests **`200m` / `480Mi`**, Limits **`730m` / `992Mi`**
  - 평일 주간 (`minReplicas=2`): Requests **`380m` / `928Mi`**, Limits **`1410m` / `1888Mi`**

### 2) 오토스케일링 (`HPA` 2종)

- 대상: `spring-hpa` (`spring-deploy`), `react-hpa` (`react-deploy`) — *단일 상태 저장소인 `redis-deploy`는 제외*
- 정책: CPU 평균 사용률 **70%** 기준 최대 **3개(`maxReplicas: 3`)** 확장 (Scale-up 안정화 `30s`, Scale-down 안정화 `300s`)
- 시간대별 탄력 운영([scale-schedule.yml](.github/workflows/scale-schedule.yml)): 평일 업무 시간(`daytime`)에는 `minReplicas: 2`로 가용성과 노드 분산을 확보하고, 야간·주말(`night`)에는 `minReplicas: 1`로 축소해 `requests` 기준 비용을 절감합니다.

### 3) 일일 AI 수집 · 리포트 배치 (`CronJob` 3종)

모든 배치는 `timeZone: Asia/Seoul`, `concurrencyPolicy: Forbid`, `activeDeadlineSeconds: 3600`, `serviceAccountName: s3-access`로 실행되며 스케줄을 분리해 리소스 경합을 방지합니다.

| CronJob | 실행 시각 (KST) | 실행 명령 | Requests | Limits | 주요 설계 포인트 |
| :--- | :---: | :--- | :---: | :---: | :--- |
| **`sirens-batch-cron`** | 매일 `01:00` | `python -B -m scripts.sirens.run --upload-images` | `200m` / `512Mi` | `1000m` / `2048Mi` | `backoffLimit: 1`, `sirens-data-pvc` 하위 5개 폴더 `subPath` 마운트 + `init-sirens-pvc`로 이미지 내 `all_accidents.json` 보존 및 `uid 1000` 권한 보장 |
| **`moel-batch-cron`** | 매일 `01:40` | `python -B -m scripts.moel.run` | `100m` / `256Mi` | `800m` / `1024Mi` | `backoffLimit: 1`, 고용노동부 5종 게시판 통합 수집(부분 실패 시 종료코드 전파), `moel-data-pvc` 마운트 |
| **`daily-report-cron`** | 매일 `05:15` | `scripts.reports.run_daily --report-date "$TODAY" --store` | `100m` / `192Mi` | `800m` / `1536Mi` | 기상청 05시 예보 반영 후 실행, `REPORT_PUBLISH_PDF=1`, **`backoffLimit: 0`** + 파드 내부 1회 즉시 재시도(`reports-data-pvc` 캐시 재사용으로 새 파드 중복 LLM 과금 방지) |

---

## 4. 시크릿 · PVC · 수동 관리 리소스

GitHub Actions OIDC Role(`gha-u2-3`)에는 보안상 **`Secret` · `PVC` · `ServiceMonitor` 생성 권한 및 리소스 `delete` 권한이 없습니다.** 아래 리소스는 캠퍼스 네트워크에서 팀 `kubectl` 계정으로 직접 관리합니다.

### 1) `secret/app-secret` 생성 및 키 갱신

전체 키 목록과 초기 생성 명령어는 [app-secret.yaml.example](app-secret.yaml.example)을 참고하세요. 각 워크로드는 `envFrom` 전체 주입 대신 **필요한 키만 `secretKeyRef`로 최소 권한 선택 주입**합니다.

| 구분 | 키 이름 | 주입 대상 워크로드 |
| :--- | :--- | :--- |
| **Redis** | `REDIS_HOST`, `REDIS_PORT` | `spring-deploy` |
| | `REDIS_PASSWORD` *(optional)* | `redis-deploy`, `spring-deploy` |
| **JWT** | `JWT_SECRET`, `JWT_ACCESS_EXPIRATION_MS`, `JWT_REFRESH_EXPIRATION_MS` | `spring-deploy` |
| **SMTP** | `MAIL_HOST`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD` | `spring-deploy` |
| **CORS** | `CORS_ALLOWED_ORIGINS` *(optional)* | `spring-deploy` |
| **AI / 검색 / 기상** | `OPENAI_API_KEY` | `sirens-batch-cron`, `moel-batch-cron`, `daily-report-cron` |
| | `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | `sirens-batch-cron` |
| | `KMA_SERVICE_KEY` *(optional)* | `daily-report-cron` |
| **수동 수집 전용** | `LAW_API_OC` | 국가법령정보센터 현행 법령 수동 수집 시 사용 |

운영 중 기존 시크릿을 유지한 채 특정 키만 추가·변경할 때:

```bash
# 1) 변경할 값 Base64 인코딩 (줄바꿈 제거 -n 필수)
printf '%s' '<NEW_VALUE>' | base64

# 2) 해당 키만 병합 패치 후 대상 Deployment 롤링 재시작
kubectl -n u2-3 patch secret app-secret --type merge \
  -p '{"data":{"REDIS_PASSWORD":"<BASE64_ENCODED_VALUE>"}}'
kubectl -n u2-3 rollout restart deployment/redis-deploy deployment/spring-deploy
```

### 2) 배치용 PVC 3종 (`StorageClass: gp3`, `ReadWriteOnce`)

- `sirens-data-pvc` (`2Gi`): `sirens-batch-cron`의 `/app/data/sirens/{collection,failures,downloaded_cards,raw_local,structured}` `subPath` 마운트
- `moel-data-pvc` (`5Gi`): `moel-batch-cron`의 `/app/data/moel` 마운트
- `reports-data-pvc`: `daily-report-cron`의 `/app/data/reports` 마운트

### 3) `ServiceMonitor` 적용

```bash
kubectl apply -f k8s/servicemonitor.yaml
```

---

## 5. CI/CD 및 자동화 파이프라인

### 1) PR 정적 검증 ([.github/workflows/pr-check.yml](.github/workflows/pr-check.yml))
Pull Request 시 `ubuntu-latest`에서 다음 3단계를 자동 검사합니다:
1. `yamllint` 기반 YAML 문법 및 중복 키(`key-duplicates`) 검사
2. 컨테이너·초기화 컨테이너 내 중복 환경변수 이름(`env[].name`) 검사
3. `kubeconform -strict` 기반 Kubernetes 매니페스트 스키마 검증

### 2) 매니페스트 자동 배포 ([.github/workflows/deploy.yml](.github/workflows/deploy.yml))
`main` 브랜치의 `k8s/**` 변경 시(`k8s/servicemonitor.yaml` 제외) 실행됩니다:
1. **`test` (`ubuntu-latest`)**: PR 검증과 동일한 정적 검증 수행
2. **`deploy` (`self-hosted`)**: 캠퍼스 Self-Hosted Runner에서 AWS OIDC 인증 및 임시 `KUBECONFIG` 격리 후
   - **라이브 이미지 보존 (`preserve_image`)**: 각 앱 레포(`front`, `backend`, `ai`)가 배포해 둔 클러스터의 현재 실행 이미지 5종을 조회해 임시 매니페스트에 치환 (인프라 배포가 앱 버전을 구버전 태그로 되돌리는 문제 방지)
   - **운영 HPA 보존 (`preserve_hpa_min`)**: 시간대 스케줄러가 설정한 현재 `spring-hpa`·`react-hpa`의 `minReplicas` 값을 그대로 유지
   - **서버 사이드 검증 및 반영**: `kubectl apply --dry-run=server` 통과 후 매니페스트 6종 반영 및 `spring-deploy` · `react-deploy` · `redis-deploy` 롤아웃 완료 확인 (실패 시 파드 상태·이벤트 자동 출력)

### 3) 주간/야간 HPA 스케일링 ([.github/workflows/scale-schedule.yml](.github/workflows/scale-schedule.yml))
- 캠퍼스 Self-Hosted Runner의 `crontab`(평일 주간 `daytime` / 야간 `night`) 또는 GitHub Actions 수동 실행(`workflow_dispatch`)으로 트리거됩니다.
- `deploy-infra` 동시성 그룹(`concurrency`)을 공유해 매니페스트 배포와 패치가 겹치지 않도록 순차 실행됩니다.

---

## 6. 자주 쓰는 운영 명령어

```bash
# 전체 워크로드 · HPA · PVC · 쿼터 사용량 확인
kubectl -n u2-3 get all,ingress,hpa,pvc,cronjob
kubectl -n u2-3 describe resourcequota
kubectl -n u2-3 top pods

# 실시간 로그 확인 (Spring / AI 배치)
kubectl -n u2-3 logs -f -l app=spring --tail=100
kubectl -n u2-3 logs -f -l app=ai-batch --tail=100

# 무중단 재시작 및 직전 버전 롤백
kubectl -n u2-3 rollout restart deployment/spring-deploy
kubectl -n u2-3 rollout status deployment/spring-deploy
kubectl -n u2-3 rollout undo deployment/spring-deploy

# AI 배치 CronJob 수동 1회 실행 및 정리
kubectl -n u2-3 create job --from=cronjob/sirens-batch-cron manual-sirens-1
kubectl -n u2-3 logs -f job/manual-sirens-1
kubectl -n u2-3 delete job manual-sirens-1 --ignore-not-found
```
