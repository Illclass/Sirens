"""고용노동부 자료 다섯 종류를 순차 수집·적재합니다."""
import argparse
import subprocess
import sys

from app.logging_config import run_moel_batch


# 운영 크론잡(infra k8s/ai-batch-cronjob.yaml의 moel-batch-cron)과 같은 명령입니다.
# 훈령·예규·고시와 재해조사보고서는 수집 기록이 없는 첫 실행에서 최근 10건만 기준선으로 받습니다.
PIPELINES = (
    ("scripts.moel.press.run",),
    ("scripts.moel.revision.run",),
    ("scripts.moel.lawmaking.run",),
    ("scripts.moel.instruction.run", "--baseline-size", "10"),
    ("scripts.moel.investigation.run", "pipeline", "--baseline-size", "10"),
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    return run_moel_batch(
        PIPELINES,
        lambda command: subprocess.run([sys.executable, "-B", "-m", *command], check=False).returncode,
        logger_name=__name__,
    )


if __name__ == "__main__":
    raise SystemExit(main())