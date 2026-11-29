"""고용노동부 자료 다섯 종류를 순차 수집·적재합니다."""
import argparse
import json
import subprocess
import sys


PIPELINES = (
    ("scripts.moel.press.run",),
    ("scripts.moel.revision.run",),
    ("scripts.moel.lawmaking.run",),
    ("scripts.moel.instruction.run",),
    ("scripts.moel.investigation.run", "pipeline"),
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)

    collection = {
        command[0]: subprocess.run([sys.executable, "-B", "-m", *command], check=False).returncode
        for command in PIPELINES
    }
    print(json.dumps({"collection": collection}, ensure_ascii=False, indent=2))
    return int(any(collection.values()))


if __name__ == "__main__":
    raise SystemExit(main())
