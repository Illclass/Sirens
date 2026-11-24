"""실행 디렉터리와 무관한 프로젝트 경로"""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
EVALUATION_DIR = PROJECT_ROOT / "evaluation"
ENV_FILE = PROJECT_ROOT / ".env"
