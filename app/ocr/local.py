"""Korean PP-OCRv5 inference using explicitly prepared local model files."""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image

from app.paths import DATA_DIR, ENV_FILE, PROJECT_ROOT

DETECTION_MODEL = "PP-OCRv5_server_det"
RECOGNITION_MODEL = "korean_PP-OCRv5_mobile_rec"
ENGINE = "paddleocr-ppocrv5-korean"
MODEL_FILES = ("inference.json", "inference.pdiparams", "inference.yml")


def model_root() -> Path:
    load_dotenv(ENV_FILE)
    path = Path(os.getenv("OCR_MODEL_DIR") or DATA_DIR / "models/ocr")
    return path if path.is_absolute() else PROJECT_ROOT / path


def validate_models(root: Path) -> None:
    for name in (DETECTION_MODEL, RECOGNITION_MODEL):
        for filename in MODEL_FILES:
            if not (root / name / filename).is_file():
                raise FileNotFoundError(
                    f"OCR 모델 파일이 없습니다: {root / name / filename}. "
                    ".venv/bin/python -m scripts.checks.local_ocr --prepare-models 로 준비하세요."
                )


@lru_cache(maxsize=2)
def _reader(root: Path):
    # Fail before importing PaddleX: never let inference download missing models.
    validate_models(root)
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(root / ".runtime/paddlex"))
    os.environ.setdefault("PADDLE_HOME", str(root / ".runtime/paddle"))
    from paddleocr import PaddleOCR

    return PaddleOCR(
        text_detection_model_name=DETECTION_MODEL,
        text_detection_model_dir=str(root / DETECTION_MODEL),
        text_recognition_model_name=RECOGNITION_MODEL,
        text_recognition_model_dir=str(root / RECOGNITION_MODEL),
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        device="cpu",
        enable_mkldnn=False,
        cpu_threads=4,
    )


def run_local_ocr(image_path: str | Path) -> dict:
    image_path = Path(image_path)
    if not image_path.is_file():
        raise FileNotFoundError(f"이미지가 없습니다: {image_path}")
    if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("PNG/JPEG 이미지만 지원합니다.")

    results = list(_reader(model_root().resolve()).predict(str(image_path)))
    if len(results) != 1:
        raise ValueError("단일 이미지 OCR 결과가 필요합니다.")
    result = results[0]
    fields = []
    for text, score, polygon in zip(
        result["rec_texts"], result["rec_scores"], result["rec_polys"], strict=True
    ):
        text = text.strip()
        if text:
            fields.append({
                "inferText": text,
                "inferConfidence": float(score),
                "lineBreak": True,
                "boundingPoly": {"vertices": [
                    {"x": float(x), "y": float(y)} for x, y in polygon
                ]},
            })
    if not fields:
        raise ValueError("OCR 텍스트가 비어 있습니다.")
    # Preserve the structure module's interface, with explicit local provenance.
    raw = {
        "engine": ENGINE,
        "models": {"detection": DETECTION_MODEL, "recognition": RECOGNITION_MODEL},
        "images": [{"name": image_path.stem, "inferResult": "SUCCESS", "fields": fields}],
    }
    return prepare_local_ocr(raw, image_path)


def prepare_local_ocr(raw: dict, image_path: str | Path, *, recover_dates: bool = True, recover_text: bool = True) -> dict:
    """Sort regions, recover mandatory dates, and try to repair prose by rereading."""
    from copy import deepcopy
    from app.ocr.validation import prepare_document

    if raw.get("engine") != ENGINE or len(raw.get("images", [])) != 1:
        raise ValueError("성공한 단일 로컬 OCR 결과가 필요합니다.")
    output = deepcopy(raw)
    with Image.open(image_path) as image:
        width, height = image.size
    output["images"][0]["convertedImageInfo"] = {"width": width, "height": height}
    output = prepare_document(output, width, height)
    problems = {e["code"] for e in output["prepared"]["validation"]["errors"]}
    sections = output["prepared"]["sections"]
    recognized_template = all(sections[key] for key in ("body", "industry", "accident_type"))
    if recover_dates and recognized_template and "unsupported_layout" not in problems and problems:
        regions = []
        if any(code.startswith("release_datetime_") for code in problems) or "accident_after_release" in problems:
            regions.append("release")
        if any(code.startswith("accident_datetime_") for code in problems) or "accident_after_release" in problems:
            regions.append("accident")
        if regions:
            output["date_recovery"] = [recognize_date_crops(image_path, region) for region in regions]
            output = prepare_document(output, width, height)
    if recover_text and recognized_template and "unsupported_layout" not in problems and "line_recovery" not in output:
        try:
            output["line_recovery"] = recognize_text_lines(image_path, output["prepared"]["line_boxes"])
        except (RuntimeError, ValueError, OSError) as error:
            output["line_recovery"] = []
            output["line_recovery_error"] = f"{type(error).__name__}: {error}"
        output = prepare_document(output, width, height)
    return output


@lru_cache(maxsize=2)
def _date_recognizer(root: Path):
    validate_models(root)
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(root / ".runtime/paddlex"))
    os.environ.setdefault("PADDLE_HOME", str(root / ".runtime/paddle"))
    from paddleocr import TextRecognition

    return TextRecognition(
        model_name=RECOGNITION_MODEL,
        model_dir=str(root / RECOGNITION_MODEL),
        device="cpu", enable_mkldnn=False, cpu_threads=4,
    )


def recognize_date_crops(image_path: str | Path, region: str) -> dict:
    """Recognize actual pixels at two scales and two widths; never use filenames."""
    import numpy as np
    from PIL import ImageOps

    boxes = {
        "accident": {"narrow": (100, 440, 550, 505), "wide": (100, 440, 900, 505)},
        "release": {"narrow": (405, 185, 710, 225), "wide": (290, 185, 710, 225)},
    }
    if region not in boxes:
        raise ValueError("지원하지 않는 날짜 영역입니다.")
    reader = _date_recognizer(model_root().resolve())
    candidates = []
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        for view, coordinates in boxes[region].items():
            box = tuple(round(c * (image.width / 992 if i % 2 == 0 else image.height / 1403)) for i, c in enumerate(coordinates))
            crop = image.crop(box)
            for scale in (1, 2):
                resized = crop.resize((crop.width * scale, crop.height * scale), Image.Resampling.LANCZOS)
                pixels = np.array(ImageOps.expand(resized, border=4, fill="white"))[:, :, ::-1].copy()
                results = reader.predict(pixels)
                if len(results) != 1:
                    raise ValueError("단일 날짜 크롭 인식 결과가 필요합니다.")
                candidates.append({"view": view, "scale": scale, "crop_box": box,
                                   "text": results[0]["rec_text"], "confidence": float(results[0]["rec_score"])})
    return {"region": region, "model": RECOGNITION_MODEL, "candidates": candidates}


def recognize_text_lines(image_path: str | Path, line_boxes: dict) -> list[dict]:
    """Try to repair prose too, keeping all candidate readings for audit."""
    import numpy as np
    from PIL import ImageOps

    reader = _date_recognizer(model_root().resolve())
    attempts = []
    with Image.open(image_path) as image:
        image = image.convert("RGB")
        for region, rows in line_boxes.items():
            for index, row in enumerate(rows):
                if region == "body" and index == 0:
                    continue  # Dates have their own two-width recovery and validation.
                left, top, right, bottom = row["bounds"]
                box = (max(0, int(left)-4), max(0, int(top)-3), min(image.width, int(right)+4), min(image.height, int(bottom)+3))
                crop = image.crop(box)
                candidates = []
                for scale in (1, 2, 3):
                    resized = crop.resize((crop.width*scale, crop.height*scale), Image.Resampling.LANCZOS)
                    pixels = np.array(ImageOps.expand(resized, border=4, fill="white"))[:, :, ::-1].copy()
                    results = reader.predict(pixels)
                    if len(results) != 1:
                        raise ValueError("단일 본문 줄 재인식 결과가 필요합니다.")
                    candidates.append({"scale": scale, "text": results[0]["rec_text"], "confidence": float(results[0]["rec_score"])})
                attempts.append({"region": region, "row": index, "crop_box": box,
                                 "original_confidence": row["confidence"], "candidates": candidates})
    return attempts
