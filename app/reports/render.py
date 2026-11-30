"""검증된 보고서로 분야별 맞춤 리포트와 전사 브리핑 HTML 파일을 만듭니다.

맞춤 리포트는 render_domain, 전사 브리핑은 render_company, 둘이 함께 쓰는 정의·도우미는 render_common에 있습니다.
기존 import 경로(app.reports.render)를 그대로 쓸 수 있도록 다른 모듈이 쓰던 이름을 여기서 다시 내보냅니다.
"""
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from app.reports.render_common import (  # noqa: F401 (재내보내기)
    FONT_DIR,
    GROUP_ORDER,
    SECTION_FEEDS,
    SECTIONS,
    SIREN_URL_ENV,
    check_siren_url_template,
    published_domains,
)
from app.reports.render_company import render_index
from app.reports.render_domain import (  # noqa: F401 (재내보내기)
    ASSIGNMENT_LABELS,
    MAX_PAGES,
    PAGE_MARGIN,
    _render_domain,
    _statistics_lines,
    render_daily_report,
    section_order,
)


def write_report_files(output_dir, bundle, *, siren_url=None):
    """리포트 bundle로 분야별 HTML, index.html, reports.json을 새 디렉터리에 한 번에 씁니다.

    입력: output_dir(아직 없는 경로), bundle(generate_daily_reports 결과 또는 저장된 reports.json),
          siren_url(프론트엔드 사이렌 상세 URL 규칙, 전사 기본 링크는 서비스 아카이빙)
    출력: 없음. 모든 파일을 임시 디렉터리에 쓴 뒤 output_dir로 이름을 바꾸므로,
    렌더링 중 오류가 나면 output_dir은 만들어지지 않습니다. 이미 있는 경로는 덮어쓰지 않습니다.
    """

    output_dir = Path(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output_dir.parent, prefix=".report-") as staging:
        directory = Path(staging)
        copytree(FONT_DIR, directory / FONT_DIR.name)

        for domain in published_domains(bundle):
            (directory / f"{domain}.html").write_text(render_daily_report(bundle, domain, siren_url=siren_url), encoding="utf-8")

        (directory / "index.html").write_text(render_index(bundle, siren_url=siren_url), encoding="utf-8")
        (directory / "reports.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        directory.rename(output_dir)
