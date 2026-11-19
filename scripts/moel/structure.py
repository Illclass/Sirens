"""기존 보도자료 실행·import 경로를 유지하는 호환 진입점입니다."""
import sys

from scripts.moel.press import structure as _module


if __name__ == "__main__":
    raise SystemExit(_module.main())
else:
    sys.modules[__name__] = _module
