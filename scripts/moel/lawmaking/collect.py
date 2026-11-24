"""고용노동부 입법·행정예고 수집 실행"""
from app.collectors.moel.lawmaking import DEFAULT_ROOT, collect
from scripts.moel.law_common.cli import collect_main


def main():
    return collect_main(collect, DEFAULT_ROOT, __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
