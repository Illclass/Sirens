"""일일 리포트를 한 번에 만듭니다: 근거 수집 → 심층 분석 → 초안·HTML → (선택) PDF.

사용:
  .venv/bin/python -m scripts.reports.run_daily --report-date 2026-11-27
  .venv/bin/python -m scripts.reports.run_daily --report-date 2026-11-27 --pdf

결과는 <output-root>/<발행일>/ 아래에 단계별로 남습니다.
  evidence.json(근거) · analyses.json(심층 분석) · report/(분야별 HTML, index.html, reports.json) · pdf/ · run.json(실행 기록)

- 각 단계는 기존 명령(collect_evidence, analyze_daily, generate_daily)을 그대로 부릅니다.
- 다시 실행하면 결과 파일이 이미 있는 단계는 건너뛰고 없는 단계부터 이어갑니다. 결과 파일은 덮어쓰지 않습니다.
- 심층 분석이 실패해도 리포트는 분석 없이 만듭니다. 근거 수집이나 초안 생성이 실패하면 멈추고 1을 돌려줍니다.
- PDF는 크롬(크로미움)으로 인쇄합니다. REPORT_CHROME_PATH 또는 PATH에서 찾고, 없으면 PDF 단계만 건너뜁니다.
- 스케줄과 서버 환경(크롬 설치, 비밀값)은 인프라에서 정합니다. 서버 수집 배치가 끝난 뒤 실행해야 전날 자료가 들어갑니다.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

from app.paths import DATA_DIR
from app.reports.evidence import load_routing
from scripts.reports import analyze_daily, collect_evidence, generate_daily


DEFAULT_ROOT = DATA_DIR / "reports" / "daily"
CHROME_CANDIDATES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
                     "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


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
    """HTML마다 A4 PDF를 만듭니다. 모두 임시 폴더에 만든 뒤 pdf_dir로 옮겨, 중간에 실패하면 pdf_dir을 남기지 않습니다."""

    pdf_dir.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=pdf_dir.parent, prefix=".pdf-") as staging, \
            tempfile.TemporaryDirectory(prefix="report-chrome-") as profile:
        for page in sorted(html_dir.glob("*.html")):
            target = Path(staging) / f"{page.stem}.pdf"
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            f"--user-data-dir={profile}", f"--print-to-pdf={target}", page.resolve().as_uri()],
                           check=True, capture_output=True, timeout=120)

            if not target.exists():
                raise RuntimeError(f"PDF가 만들어지지 않았습니다: {page.name}")

        Path(staging).rename(pdf_dir)

    return sorted(path.name for path in pdf_dir.glob("*.pdf"))


class Run:
    """실행 기록(run.json)을 단계마다 갱신합니다. 기록 파일만 갱신하고 단계 결과 파일은 덮어쓰지 않습니다."""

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
    parser.add_argument("--pdf", action="store_true", help="크롬으로 분야별 PDF를 만듭니다")
    args = parser.parse_args(argv)

    folder = args.output_root / args.report_date.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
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
    use_analyses = False

    if args.no_analysis:
        run.step("analyses", "skipped", reason="--no-analysis")
    elif analyses.exists():
        run.step("analyses", "reused", output=str(analyses))
        use_analyses = True
    else:
        started = time.monotonic()
        code = analyze_daily.main(["--input", str(evidence), "--output", str(analyses), "--model", args.model,
                                   "--workers", str(args.workers)])
        use_analyses = analyses.exists()
        result = json.loads(analyses.read_text(encoding="utf-8")) if use_analyses else {}
        run.step("analyses", "done" if code == 0 else "failed", started, output=str(analyses) if use_analyses else None,
                 targets=len(result.get("targets", [])), completed=len(result.get("analyses", {})),
                 errors=len(result.get("errors", {})))

    # 3) 초안 작성과 HTML(분야별 리포트, index.html, reports.json)
    if report.exists():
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

    # 4) PDF(선택)
    if not args.pdf:
        run.step("pdf", "skipped", reason="--pdf 없음")
    elif pdf.exists():
        run.step("pdf", "reused", output=str(pdf))
    elif not (chrome := find_chrome()):
        run.step("pdf", "skipped", reason="크롬을 찾지 못했습니다(REPORT_CHROME_PATH)")
        print("경고: 크롬을 찾지 못해 PDF를 만들지 않았습니다.", file=sys.stderr)
    else:
        started = time.monotonic()

        try:
            files = print_pdfs(chrome, report, pdf)
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            run.step("pdf", "failed", started, error=f"{type(error).__name__}: {error}")
            print(f"경고: PDF 생성 실패 ({error})", file=sys.stderr)
        else:
            run.step("pdf", "done", started, output=str(pdf), files=files)

    run.record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run.save()
    print(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
