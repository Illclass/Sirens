"""일일 리포트를 한 번에 만듭니다: 근거 수집 → 심층 분석 → 초안·HTML → (선택) PDF.

사용:
  .venv/bin/python -m scripts.reports.run_daily --report-date 2026-11-27
  .venv/bin/python -m scripts.reports.run_daily --report-date 2026-11-27 --pdf

결과는 <output-root>/<발행일>/ 아래에 단계별로 남습니다.
  evidence.json(근거) · analyses.json(심층 분석) · report/(분야별 HTML, index.html, reports.json) · pdf/ · run.json(실행 기록)

- 각 단계는 기존 명령(collect_evidence, analyze_daily, generate_daily)을 그대로 부릅니다.
- 다시 실행하면 완료된 결과를 재사용합니다. 전부 실패한 심층 분석은 다시 시도합니다.
- 심층 분석이 실패해도 리포트를 만듭니다. 분석이 복구되면 저장된 초안에 붙여 HTML을 다시 만들고 PDF도 갱신 대상으로 둡니다.
- 근거 수집이나 초안 생성이 실패하면 멈추고 1을 돌려줍니다.
- --store는 같은 날짜의 리포트가 바뀌면 DB를 갱신하고, 요청한 분석이 미완료면 적재를 보류합니다.
- --pdf는 Chromium으로 로컬 파일을 생성합니다. --publish-pdf는 --store와 함께 S3에 업로드하고 PDF 키를 저장합니다.
  PDF가 없거나 업로드에 실패하면 리포트는 PDF 키 없이 적재하고 1을 돌려줍니다.
- 서버 수집 배치가 끝난 뒤 실행해야 전날 자료가 들어갑니다.
- 실행이 끝나면 발행일보다 --keep-days일(기본 7일) 넘게 지난 날짜 폴더 중 DB 적재가 끝난 폴더를 지웁니다.
  적재 전·보류·실패 폴더와 실행 중인 폴더는 남깁니다. 지난 리포트는 DB와 S3(PDF)에서 읽으므로 로컬 폴더가 필요 없습니다.
"""
import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

import psycopg
import pymupdf
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from openai import OpenAIError

from app.paths import DATA_DIR, ENV_FILE
from app.agents.daily import _connect as connect_read_only
from app.reports.agent.briefing import AGENT_FILE, archive_notes, build_agent_briefing, read_agent_file
from app.reports.agent.generation import build_case_report
from app.reports.agent.overview import build_overview
from app.reports.agent.weather import build_weather_guide
from app.collectors.kma.forecast import today_forecast
from app.reports.daily.analyses import add_impact_references, attach_analyses
from app.reports.daily.evidence import load_routing
from app.reports.home.generation import fallback_issues, generate_home_summary, home_source
from app.reports.home.insight import home_digest, home_insight, weekly_focus
from app.reports.home.sections import generate_sections, section_fingerprint, section_sources
from app.reports.home.summary import HOME_SUMMARY_FILE, briefing_items
from app.reports.daily.pdf_storage import upload_report_pdfs
from app.reports.render import SIREN_URL_ENV, check_siren_url_template, published_domains, write_report_files
from app.reports.daily.store import build_paragraphs, store_daily_report, unassigned_paragraphs
from scripts.reports import analyze_daily, collect_evidence, generate_daily

from app.logging_config import is_json_logging, run_daily_report_batch, safe_error

DEFAULT_ROOT = DATA_DIR / "reports" / "daily"
CHROME_CANDIDATES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
                     "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
# 전사 브리핑의 사이렌 카드는 KOSHA 서버 이미지를 그대로 불러옵니다. 서버가 느려도 이 시간이 지나면
# 받은 데까지 인쇄해, 이미지 하나 때문에 120초 제한에 걸려 모든 PDF가 사라지지 않게 합니다.
CHROME_PAGE_TIMEOUT_MS = 30_000
KEEP_DAYS = 7
STORED_STATUSES = ("stored", "updated", "exists")


def find_chrome():
    """PDF 인쇄에 쓸 크롬 실행 파일. REPORT_CHROME_PATH가 있으면 그것을, 없으면 흔한 이름을 찾습니다."""

    configured = os.getenv("REPORT_CHROME_PATH")

    if configured:
        return configured if Path(configured).exists() or shutil.which(configured) else None

    for candidate in CHROME_CANDIDATES:
        found = shutil.which(candidate) or (candidate if Path(candidate).exists() else None)

        if found:
            return found

    return None


def print_pdfs(chrome, html_dir, pdf_dir):
    """새 PDF를 모두 인쇄·검증한 뒤 기존 결과를 교체합니다."""

    expected = expected_pdf_names(html_dir)
    if not expected:
        raise RuntimeError("인쇄할 리포트 HTML이 없습니다.")

    pdf_dir.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=pdf_dir.parent, prefix=".pdf-") as staging, \
            tempfile.TemporaryDirectory(prefix="report-chrome-") as profile:
        flags = ["--headless=new", "--disable-gpu", "--disable-dev-shm-usage", "--no-pdf-header-footer",
                 f"--timeout={CHROME_PAGE_TIMEOUT_MS}"]
        if os.getenv("REPORT_CHROME_NO_SANDBOX") == "1":
            flags.append("--no-sandbox")

        for page in sorted(html_dir.glob("*.html")):
            target = Path(staging) / f"{page.stem}.pdf"
            subprocess.run([chrome, *flags,
                            f"--user-data-dir={profile}", f"--print-to-pdf={target}", page.resolve().as_uri()],
                           check=True, capture_output=True, timeout=120)

            if not target.exists():
                raise RuntimeError(f"PDF가 만들어지지 않았습니다: {page.name}")

        staged = Path(staging)
        if not complete_pdfs(staged, expected, html_dir):
            raise RuntimeError("생성된 리포트 PDF를 열 수 없거나 페이지가 없습니다.")

        if pdf_dir.exists() or pdf_dir.is_symlink():
            backup_dir = Path(tempfile.mkdtemp(dir=pdf_dir.parent, prefix=".pdf-previous-"))
            backup = backup_dir / pdf_dir.name
            try:
                pdf_dir.rename(backup)
                try:
                    staged.rename(pdf_dir)
                except OSError:
                    backup.rename(pdf_dir)
                    raise
            except OSError:
                # 복구 자체가 실패하면 기존 PDF는 백업 위치에 남깁니다.
                if not (backup.exists() or backup.is_symlink()):
                    backup_dir.rmdir()
                raise
            shutil.rmtree(backup_dir, ignore_errors=True)
        else:
            staged.rename(pdf_dir)

    return expected


def expected_pdf_names(html_dir):
    """이번 리포트 HTML마다 하나씩 있어야 할 PDF 이름."""

    return sorted(f"{page.stem}.pdf" for page in html_dir.glob("*.html"))


def complete_pdfs(pdf_dir, expected, html_dir):
    """현재 HTML마다 열 수 있고 페이지가 있는 PDF가 있는지 확인합니다."""

    if not expected or not pdf_dir.is_dir():
        return False

    for name in expected:
        pdf = pdf_dir / name
        html = (html_dir / name).with_suffix(".html")
        try:
            if not pdf.is_file() or pdf.stat().st_mtime_ns < html.stat().st_mtime_ns:
                return False
            with pymupdf.open(pdf) as document:
                if not document.is_pdf or document.is_repaired or document.is_encrypted or not document.page_count:
                    return False
        except (OSError, pymupdf.FileDataError):
            return False

    return True


def run_analyses(evidence, analyses, model, workers, previous=None):
    """재시도 결과를 별도 파일에 완성한 뒤 마지막 분석 기록을 갱신합니다."""

    with tempfile.TemporaryDirectory(dir=analyses.parent, prefix=".analyses-") as staging:
        output = Path(staging) / analyses.name
        argv = ["--input", str(evidence), "--output", str(output), "--model", model, "--workers", str(workers)]

        try:
            code = analyze_daily.main(argv)
        except SystemExit as error:
            # 분석 명령의 설정 오류가 이미 확보한 근거와 리포트 생성을 막지 않도록 합니다.
            if error.code != 2:
                raise

            return error.code, previous

        if not output.exists():
            return code, previous

        result = json.loads(output.read_text(encoding="utf-8"))

        if previous:
            for output_key, error_key in (("analyses", "errors"), ("insights", "insight_errors")):
                current = result.setdefault(output_key, {})
                errors = result.setdefault(error_key, {})

                for key, value in previous.get(output_key, {}).items():
                    if key not in current and (key in errors or "*" in errors):
                        current[key] = value
                        errors.pop(key, None)

            output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        output.replace(analyses)
        return code, result


def _stderr_error_tag(value) -> str:
    """JSON 로깅 모드에서 stderr 경고 괄호 안에 넣을 예외 유형·오류 코드만 만듭니다."""

    fields = (
        safe_error(value.get("error"))
        if isinstance(value, dict)
        else safe_error(value)
    )
    parts = [fields.get("error_type") or "Error"]
    sqlstate = (value.get("sqlstate") if isinstance(value, dict) else None) or fields.get("sqlstate")
    http_status = (value.get("http_status") if isinstance(value, dict) else None) or fields.get("http_status")
    exit_code = (value.get("exit_code") if isinstance(value, dict) else None) or fields.get("exit_code")
    if isinstance(sqlstate, str) and sqlstate:
        parts.append(sqlstate)
    if isinstance(http_status, int) and not isinstance(http_status, bool):
        parts.append(f"HTTP={http_status}")
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        parts.append(f"exit_code={exit_code}")
    return ", ".join(parts)


def home_insight_for(payload, source, database_url=None):
    """홈 '오늘의 인사이트' 한 줄입니다. DB가 있으면 주 단위 비교·판결 흐름까지 보고, 없거나 실패하면 근거 파일만 봅니다."""

    # 인사이트는 부가 한 줄이라 어떤 문제(입력 형식, DB)도 홈 요약 전체를 막지 않게 합니다.
    try:
        target, as_of = date.fromisoformat(source["target_date"]), date.fromisoformat(source["as_of"])
        evidence = payload["evidence"]
    except (KeyError, TypeError, ValueError):
        return None

    database_url = database_url or os.getenv("DATABASE_URL")

    if database_url:
        try:
            with connect_read_only(database_url) as connection:
                return home_insight(evidence, target, as_of, connection)
        except Exception:  # noqa: BLE001
            pass

    try:
        return home_insight(evidence, target, as_of)
    except Exception:  # noqa: BLE001
        return None


def home_week_for(source, database_url=None):
    """에이전트 화면용 이번 주 최다 사이렌 유형 한 줄(weekly_focus)입니다. DB가 없거나 실패하면 None입니다."""

    database_url = database_url or os.getenv("DATABASE_URL")

    if not database_url:
        return None

    try:
        with connect_read_only(database_url) as connection:
            return weekly_focus(connection, date.fromisoformat(source["target_date"]))
    except Exception:  # noqa: BLE001 - 부가 한 줄이라 홈 요약 전체를 막지 않습니다.
        return None


def write_home_summary(folder, evidence, report, model):
    """홈 AI 요약(건수·오늘의 인사이트·오늘의 이슈)을 만들어 실행 폴더에 둡니다. 입력이 같고 모델이 쓴 결과면 재사용합니다.

    출력: (상태, run.json 상세). 모델이 실패하면 원문 제목·첫 문장으로 채운 대체 문장을 저장해 홈이 비지 않게 하고
    상태는 failed로 남깁니다. 입력 자체를 읽지 못하면 이전 결과가 다른 입력으로 만든 것일 수 있어 지웁니다.
    """

    path = folder / HOME_SUMMARY_FILE

    try:
        bundle = json.loads((report / "reports.json").read_text(encoding="utf-8"))
        payload = json.loads(evidence.read_text(encoding="utf-8"))
        source = home_source(bundle, payload)
        source["insight"] = home_insight_for(payload, source)
        # 인사이트가 없는 날만 이번 주 흐름을 봅니다(있으면 digest는 인사이트 그대로).
        week = None if source["insight"] else home_week_for(source)
        source["digest"] = home_digest(source["insight"], week, source.get("total", 0), source.get("counts", []))
        # 분야 요약은 홈 도넛 건수와 같은 소식(전사 브리핑에 실린 것)만 씁니다.
        target = source.get("target_date")
        briefed = {item["evidence_id"] for item in briefing_items(
            build_paragraphs(bundle, payload) + unassigned_paragraphs(bundle, payload),
            date.fromisoformat(target))} if target else set()
        sections = section_sources(payload.get("evidence", {}), source.get("target_date"), briefed)
        section_key = section_fingerprint(sections, model)
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, KeyError, ValueError) as error:
        path.unlink(missing_ok=True)
        return "failed", {"error": f"{type(error).__name__}: {error}"}

    live = ("insight", "digest")

    def without_insight(value):
        return {key: item for key, item in (value or {}).items() if key not in live}

    # 인사이트·digest는 DB 상태(늦게 들어온 사이렌, 연결 실패)에 따라 달라질 수 있어 재사용 판단에서 빼고,
    # 모델이 쓴 이슈 문장은 그대로 두면서 이 둘만 새 값으로 바꿉니다.
    if previous and without_insight(previous.get("source")) == without_insight(source) \
            and (previous.get("generated") or not source["issues"]):
        result, status, detail = {**previous, "source": source}, "reused", {}
    else:
        try:
            result, status, detail = generate_home_summary(source, model=model), "done", {}
        except (OSError, KeyError, ValueError, OpenAIError) as error:
            result = {"source": source, "model": None, "issues": fallback_issues(source), "generated": False}
            status_code = getattr(error, "status_code", None)
            extra = {"http_status": status_code} if isinstance(status_code, int) and not isinstance(status_code, bool) else {}
            status, detail = "failed", {"error": f"{type(error).__name__}: {error}", **extra}

    if previous and previous.get("section_fingerprint") == section_key and "section_summaries" in previous:
        result.update(section_fingerprint=section_key, section_summaries=previous["section_summaries"])
    elif sections:
        try:
            result["section_summaries"] = generate_sections(sections, model=model)
            result["section_fingerprint"] = section_key
            if status == "reused":
                status = "done"
        except (ValueError, OpenAIError) as error:
            # 분야 요약은 부가 칸이라 실패해도 이슈 문장 단계의 상태는 그대로 두고 사유만 남깁니다(다음 실행에서 다시 시도).
            result.pop("section_fingerprint", None)
            result["section_summaries"] = []
            status = "done" if status == "reused" else status
            status_code = getattr(error, "status_code", None)
            detail["section_error"] = (f"{type(error).__name__} (HTTP {status_code})"
                                       if isinstance(status_code, int) else type(error).__name__)
    else:
        result.update(section_fingerprint=section_key, section_summaries=[])

    if status == "reused" and result == previous:
        return status, {"output": str(path), "insight": (source.get("insight") or {}).get("kind") or "none"}

    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    insight = (result["source"].get("insight") or {}).get("kind") or "none"
    return status, {"output": str(path), "issues": len(result["issues"]), "sections": len(result["section_summaries"]),
                    "insight": insight, **detail}


def weather_log(weather, source="new"):
    """배치 로그용 오늘 날씨 요약입니다. 값은 정해진 짧은 글자·건수만 씁니다(원문 오류는 run.json에만).

    weather_today: ok(예보 받음) · failed(17개 시도 모두 실패) · skipped(키 없음·과거 날짜) ·
                   previous(날씨 블록을 만들지 못해 직전 블록을 다시 실음) · none(날씨 블록 없음)
    """

    if not weather:
        return {"weather_today": "none"}

    # 직전 블록을 다시 실은 날은 그 안의 today가 다른 날짜 것이라 오늘 조회 결과로 세지 않습니다.
    if source != "new":
        return {"weather_today": "previous"}

    today = weather.get("today")

    if today:
        return {"weather_today": "ok", "weather_checked": today.get("checked", 0),
                "weather_flagged": len(today.get("provinces") or []), "weather_hazards":
                    sorted({code for item in today.get("provinces") or [] for code in item.get("hazards", [])})}

    if weather.get("today_error"):
        return {"weather_today": "failed", "weather_error": weather["today_error"]}

    return {"weather_today": "skipped"}


def write_agent_briefing(folder, report_date, model, workers, database_url=None, *, case_writer=build_case_report,
                         overview_writer=build_overview, forecast_fetcher=today_forecast):
    """에이전트 브리핑(사고 분석 보고서 묶음, 재해 통계와 전망)을 실행 폴더에 둡니다.

    사고마다 별도 읽기 전용 연결로 병렬 실행합니다. 일부만 실패하면 성공한 것만 저장하고 상태를 failed로 남겨,
    다시 실행할 때 실패한 것만 다시 씁니다. 출력: (상태, run.json 상세)
    """

    path = folder / AGENT_FILE
    database_url = database_url or os.getenv("DATABASE_URL")

    if not database_url:
        return "skipped", {"reason": "DATABASE_URL 없음"}

    previous = read_agent_file(path)

    def write_case(case, statistics):
        with connect_read_only(database_url) as connection:
            return case_writer(connection, case, statistics, model=model, as_of=report_date)

    # 기상청 조회(17개 시도, 느리면 수 분)는 DB 연결을 열기 전에 끝내 연결을 오래 붙잡지 않게 합니다.
    try:
        forecast, forecast_error = forecast_fetcher(report_date), None
    except Exception as error:  # noqa: BLE001 - 날씨 블록 안에서 today_error로 남깁니다.
        forecast, forecast_error = None, error

    def cached_forecast(as_of):
        if forecast_error is not None:
            raise forecast_error
        return forecast

    try:
        with connect_read_only(database_url) as connection:
            result = build_agent_briefing(
                connection, as_of=report_date, write_case=write_case, previous_file=previous, workers=workers,
                write_overview=lambda statistics: overview_writer(connection, statistics, report_date, model=model),
                write_weather=lambda connection, as_of: build_weather_guide(connection, as_of, forecast=cached_forecast))
    except Exception as error:  # noqa: BLE001 - 부가 단계라 어떤 오류도 PDF·DB 적재를 멈추지 않게 합니다.
        return "failed", {"error": f"{type(error).__name__}: {error}"}

    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)
    cases = result["blocks"]["cases"]
    weather = result["blocks"].get("weather") or {}
    detail = {"output": str(path), "new_cases": result["new_cases"], "sources": result["sources"],
              "cases": sum(len(group["cases"]) for group in cases["groups"]) if cases else 0,
              "archive_notes": len(archive_notes(result, result["target_date"])),
              **weather_log(weather, result["sources"].get("weather", "new"))}

    if result["errors"]:
        # run.json에는 대상별 원문(error_details)을, 배치 로그에는 건수와 예외 유형만 남깁니다.
        types = sorted({message.split(":", 1)[0] for message in result["errors"].values()})
        return "failed", {**detail, "errors": len(result["errors"]), "error_types": types,
                          "error_details": result["errors"]}

    # 날씨 블록을 새로 만들었으면(기상청 조회 포함) 재사용이 아니라 실행한 것으로 기록합니다.
    reused = all(result["sources"].get(name) != "new" for name in ("cases", "overview", "weather"))
    return "reused" if reused else "done", detail


def analysis_pending(result):
    return (result is None or bool(set(result.get("targets", ())) - result.get("analyses", {}).keys())
            or bool(result.get("insight_errors")))


def refresh_report(report, bundle, result):
    """복구된 분석을 기존 초안에 붙이고, 새 HTML이 준비된 뒤 이전 산출물을 교체합니다."""

    previous = (bundle.get("analyses", {}), bundle.get("insights", {}))
    attach_analyses(bundle, result)

    if (bundle["analyses"], bundle["insights"]) == previous:
        return False

    add_impact_references(bundle)
    load_dotenv(ENV_FILE)
    siren_url = check_siren_url_template(os.getenv(SIREN_URL_ENV))

    with tempfile.TemporaryDirectory(dir=report.parent, prefix=".refresh-") as staging:
        folder = Path(staging)
        refreshed = folder / "refreshed"
        previous_report = folder / report.name
        write_report_files(refreshed, bundle, siren_url=siren_url)
        report.rename(previous_report)

        try:
            refreshed.rename(report)
        except OSError:
            previous_report.rename(report)
            raise

    return True


def remove_old_reports(root, report_date, keep_days=KEEP_DAYS):
    """발행일보다 keep_days일 넘게 지난 날짜 폴더 중 DB 적재가 끝난 폴더를 지우고 지운 날짜를 돌려줍니다."""

    removed = []

    for folder in sorted(root.iterdir()) if root.is_dir() else ():
        try:
            day = date.fromisoformat(folder.name)
        except ValueError:
            continue

        if not folder.is_dir() or (report_date - day).days <= keep_days:
            continue

        try:
            record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        if record.get("steps", {}).get("store", {}).get("status") not in STORED_STATUSES:
            continue

        try:
            with (folder / ".run.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                shutil.rmtree(folder)
        except OSError as error:
            print(f"경고: 지난 리포트 폴더 정리 실패 ({folder.name}: {type(error).__name__})", file=sys.stderr)
            continue

        removed.append(folder.name)

    return removed


class Run:
    """실행 기록(run.json)을 단계마다 갱신합니다."""

    def __init__(self, folder, report_date):
        self.path = folder / "run.json"
        previous = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.record = {"report_date": report_date.isoformat(), "runs": previous.get("runs", 0) + 1,
                       "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "steps": {}}

    def step(self, name, status, started=None, **detail):
        seconds = round(time.monotonic() - started, 1) if started else None
        self.record["steps"][name] = {"status": status, **({"seconds": seconds} if seconds is not None else {}), **detail}
        self.save()

    def save(self):
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self.record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-date", type=date.fromisoformat, required=True, help="리포트 발행일(KST). 전날 게시 자료를 씁니다.")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_ROOT, help=f"결과 상위 폴더(기본 {DEFAULT_ROOT})")
    parser.add_argument("--model", default=generate_daily.DEFAULT_MODEL)
    parser.add_argument("--workers", type=int, default=3, help="심층 분석 동시 실행 수")
    parser.add_argument("--no-analysis", action="store_true", help="심층 분석 없이 리포트를 만듭니다")
    parser.add_argument("--no-agent", action="store_true", help="에이전트 브리핑(사고 분석 보고서·통계 분석)을 만들지 않습니다")
    parser.add_argument("--pdf", action="store_true", help="크롬으로 분야별 PDF를 만듭니다")
    parser.add_argument("--store", action="store_true", help="리포트를 DB(report·report_content·content_domain)에 적재합니다")
    parser.add_argument("--publish-pdf", action=argparse.BooleanOptionalAction,
                        help="PDF를 S3에 올리고 DB에 키를 저장합니다. --store와 함께 사용합니다.")
    parser.add_argument("--keep-days", type=int, default=KEEP_DAYS,
                        help=f"DB 적재가 끝난 지난 날짜 폴더를 며칠 남길지(기본 {KEEP_DAYS}일)")
    args = parser.parse_args(argv)
    load_dotenv(ENV_FILE)

    if args.publish_pdf is None:
        args.publish_pdf = args.store and os.getenv("REPORT_PUBLISH_PDF") == "1"

    if args.publish_pdf and not args.store:
        parser.error("--publish-pdf는 --store와 함께 사용하세요.")

    if not args.no_analysis and args.workers < 1:
        parser.error("--workers는 1 이상이어야 합니다.")

    if args.keep_days < 1:
        parser.error("--keep-days는 1 이상이어야 합니다.")

    folder = args.output_root / args.report_date.isoformat()
    folder.mkdir(parents=True, exist_ok=True)

    def _run():
        with (folder / ".run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code = run_day(args, folder)

        removed = remove_old_reports(args.output_root, args.report_date, args.keep_days)

        if removed:
            print(f"지난 리포트 폴더 {len(removed)}개 정리: {removed[0]} ~ {removed[-1]}")

        return code

    return run_daily_report_batch(
        args.report_date.isoformat(),
        folder,
        _run,
        logger_name=__name__,
        pdf_requested=bool(args.pdf or args.publish_pdf),
    )

def run_day(args, folder):
    evidence, analyses, report, pdf = (folder / "evidence.json", folder / "analyses.json", folder / "report",
                                       folder / "pdf")
    run = Run(folder, args.report_date)

    # 1) 근거 수집(DB 읽기 전용)
    if evidence.exists():
        run.step("evidence", "reused", output=str(evidence))
    else:
        started = time.monotonic()
        domains = [part for code in load_routing()["domains"] for part in ("--domain", code)]

        if collect_evidence.main(["--report-date", args.report_date.isoformat(), *domains, "--output", str(evidence)]):
            run.step("evidence", "failed", started)
            return 1

        run.step("evidence", "done", started, output=str(evidence))

    # 2) 심층 분석(실패해도 리포트는 분석 없이 만듭니다)
    result = None
    use_analyses = False

    if args.no_analysis:
        run.step("analyses", "skipped", reason="--no-analysis")
    else:
        if analyses.exists():
            result = json.loads(analyses.read_text(encoding="utf-8"))

        if result is not None and not analysis_pending(result):
            run.step("analyses", "reused", output=str(analyses))
            use_analyses = True
        else:
            started = time.monotonic()
            code, result = run_analyses(evidence, analyses, args.model, args.workers, result)
            use_analyses = bool(result and (result.get("analyses") or result.get("insights") or code == 0))
            counts = result or {}
            run.step("analyses", "done" if code == 0 else "failed", started,
                     output=str(analyses) if analyses.exists() else None, exit_code=code,
                     targets=len(counts.get("targets", [])), completed=len(counts.get("analyses", {})),
                     errors=len(counts.get("errors", {})))

    # 3) 초안 작성과 HTML(분야별 리포트, index.html, reports.json)
    if report.exists():
        started = time.monotonic()
        refreshed = False

        try:
            if use_analyses and (result.get("analyses") or result.get("insights")):
                bundle = json.loads((report / "reports.json").read_text(encoding="utf-8"))

                refreshed = refresh_report(report, bundle, result)
        except (OSError, ValueError) as error:
            run.step("report", "failed", started, error=type(error).__name__)
            reason = _stderr_error_tag(error) if is_json_logging() else error
            print(f"경고: 복구한 분석을 리포트에 붙이지 못했습니다. ({reason})", file=sys.stderr)
            return 1

        if refreshed:
            run.step("report", "refreshed", started, output=str(report))
        else:
            run.step("report", "reused", output=str(report))
    else:
        started = time.monotonic()
        argv = ["--input", str(evidence), "--output-dir", str(report), "--model", args.model]

        if generate_daily.main(argv + (["--analyses", str(analyses)] if use_analyses else [])):
            run.step("report", "failed", started)
            return 1

        bundle = json.loads((report / "reports.json").read_text(encoding="utf-8"))
        run.step("report", "done", started, output=str(report), draft_failures=len(bundle.get("draft_failures", [])),
                 draft_omissions=len(bundle.get("draft_omissions", [])))

    # 3-1) 홈 'AI 전체 요약'(건수·오늘의 이슈). 실패해도 PDF·적재는 계속하고, 이슈는 원문 문장으로 대체합니다.
    started = time.monotonic()
    status, detail = write_home_summary(folder, evidence, report, args.model)
    run.step("home_summary", status, None if status == "reused" else started, **detail)

    if status == "failed":
        reason = _stderr_error_tag(detail) if is_json_logging() else detail["error"]
        print(f"경고: 홈 AI 요약 문장을 만들지 못했습니다. 원문 문장으로 대체합니다. ({reason})", file=sys.stderr)

    if detail.get("section_error"):
        print(f"경고: 분야별 소식 요약을 만들지 못했습니다. 다음 실행에서 다시 시도합니다. ({detail['section_error']})",
              file=sys.stderr)

    # 3-2) 에이전트 브리핑(사고 분석 보고서 묶음, 재해 통계와 전망). 실패해도 리포트 적재는 계속합니다.
    if args.no_agent:
        run.step("agent_briefing", "skipped", reason="--no-agent")
    else:
        started = time.monotonic()
        status, detail = write_agent_briefing(folder, args.report_date, args.model, args.workers)
        run.step("agent_briefing", status, None if status in ("reused", "skipped") else started, **detail)

        if status == "failed":
            reason = (", ".join(detail["error_types"]) if detail.get("error_types")
                      else _stderr_error_tag(detail) if is_json_logging() else detail.get("error"))
            print(f"경고: 에이전트 브리핑 일부를 만들지 못했습니다. ({reason})", file=sys.stderr)

        if detail.get("weather_today") == "failed":
            # 키 오입력·기상청 장애를 바로 알 수 있게 따로 경고합니다(오늘 날씨 칸은 비움).
            reason = _stderr_error_tag(detail["weather_error"]) if is_json_logging() else detail["weather_error"]
            print(f"경고: 오늘 기상청 예보를 받지 못했습니다. ({reason})", file=sys.stderr)

    # 4) PDF(선택). 분석이 미완료면 발행용 인쇄를 보류합니다.
    store_deferred = args.store and not args.no_analysis and analysis_pending(result)
    pdf_ready = False

    if store_deferred and args.publish_pdf and not args.pdf:
        run.step("pdf", "deferred", reason="심층 분석 또는 최근 동향 미완료")
    elif not (args.pdf or args.publish_pdf):
        run.step("pdf", "skipped", reason="--pdf 없음")
    elif complete_pdfs(pdf, expected := expected_pdf_names(report), report):
        pdf_ready = True
        run.step("pdf", "reused", output=str(pdf), files=expected)
    elif not (chrome := find_chrome()):
        run.step("pdf", "skipped", reason="크롬을 찾지 못했습니다(REPORT_CHROME_PATH)")
        print("경고: 크롬을 찾지 못해 PDF를 만들지 않았습니다.", file=sys.stderr)
    else:
        started = time.monotonic()

        try:
            files = print_pdfs(chrome, report, pdf)
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            returncode = getattr(error, "returncode", None)
            extra = {"exit_code": returncode} if isinstance(returncode, int) and not isinstance(returncode, bool) else {}
            run.step("pdf", "failed", started, error=f"{type(error).__name__}: {error}", **extra)
            reason = _stderr_error_tag(error) if is_json_logging() else error
            print(f"경고: PDF 생성 실패 ({reason})", file=sys.stderr)
        else:
            pdf_ready = True
            run.step("pdf", "done", started, output=str(pdf), files=files)

    # 5) DB 적재(선택). 다음 리포트의 에이전트가 과거 리포트로 읽습니다.
    publish_failed = False

    if not args.store:
        run.step("store", "skipped", reason="--store 없음")
    elif store_deferred:
        run.step("store", "deferred", reason="심층 분석 또는 최근 동향 미완료")
    else:
        store_options = {}

        # PDF 발행이 실패해도 리포트 본문은 적재합니다. PDF 키는 업로드가 확인된 경우에만 넘깁니다.
        if args.publish_pdf:
            started = time.monotonic()

            try:
                if not pdf_ready:
                    raise ValueError("발행할 최신 PDF가 없습니다.")
                bundle = json.loads((report / "reports.json").read_text(encoding="utf-8"))
                store_options["pdf_keys"] = upload_report_pdfs(pdf, args.report_date, published_domains(bundle))
            except (KeyError, OSError, ValueError, BotoCoreError, ClientError) as error:
                publish_failed = True
                run.step("publish", "failed", started, error=f"{type(error).__name__}: {error}")
                print(f"경고: 리포트 PDF 발행 실패 ({type(error).__name__}). PDF 키 없이 적재합니다.", file=sys.stderr)
            else:
                run.step("publish", "done", started, files=len(store_options["pdf_keys"]))

        started = time.monotonic()

        try:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
                stored = store_daily_report(connection, folder, **store_options)
        except (KeyError, OSError, ValueError, psycopg.Error) as error:
            sqlstate = getattr(error, "sqlstate", None)
            extra = {"sqlstate": sqlstate} if sqlstate else {}
            run.step("store", "failed", started, error=f"{type(error).__name__}: {error}", **extra)
            reason = _stderr_error_tag(error) if is_json_logging() else type(error).__name__
            print(f"경고: 리포트 DB 적재 실패 ({reason})", file=sys.stderr)
            return 1

        run.step("store", stored.pop("status"), started, **stored)

    run.record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run.save()
    print(folder)
    # PDF 발행 실패는 본문을 적재한 뒤에도 실패 코드로 알려 배치 모니터링에 보이게 합니다.
    return int(store_deferred or publish_failed)


if __name__ == "__main__":
    raise SystemExit(main())
