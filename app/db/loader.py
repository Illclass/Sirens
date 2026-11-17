import json
from pathlib import Path

from app.paths import DATA_DIR

def load_sirens(file_path: str | Path = DATA_DIR / "sirens/all_accidents.json") -> list[dict]:
    
    with Path(file_path).open("r", encoding="utf-8") as f:
        accidents = json.load(f)

    if not isinstance(accidents, list):
        raise ValueError("통합 JSON은 리스트 형태여야 합니다.")

    return accidents
    
