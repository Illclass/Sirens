"""최근 제·개정 법령 최초 수집과 이후 신규 글 확인"""
from app.collectors.moel.revision import DEFAULT_ROOT, collect
from scripts.moel.law_common.cli import collect_main


def main():
    return collect_main(collect, DEFAULT_ROOT, __doc__, board="revision")


if __name__ == "__main__":
    raise SystemExit(main())
