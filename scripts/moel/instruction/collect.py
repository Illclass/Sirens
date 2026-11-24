"""고용노동부 훈령·예규·고시 수집 실행"""
from app.collectors.moel.instruction import DEFAULT_ROOT, collect
from scripts.moel.law_common.cli import collect_main


def main():
    return collect_main(collect, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
