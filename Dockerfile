FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    TZ=Asia/Seoul \
    OCR_MODEL_DIR=/app/models/ocr \
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
    OMP_NUM_THREADS=1

WORKDIR /app

# PaddlePaddle / OpenCV / 타임존 필수 시스템 패키지 설치
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    tzdata \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Python 의존성 설치 (GPU용 CUDA 3.5GB 제외를 위해 CPU 전용 torch 선설치)
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# 한국어 PP-OCRv5 모델 선다운로드 및 비루트(appuser) 설정 (일반 코드 변경 시에도 캐시 유지)
COPY app/paths.py ./app/paths.py
COPY app/ocr/local.py ./app/ocr/local.py
COPY scripts/checks/local_ocr.py ./scripts/checks/local_ocr.py
RUN python -B -m scripts.checks.local_ocr --prepare-models \
    && useradd -m -u 1000 appuser \
    && mkdir -p /app/data/sirens /app/models/ocr/.runtime \
    && chown -R appuser:appuser /app

# 나머지 소스코드 및 초기 기준 데이터 복사 (코드 변경 시 여기부터만 빠르게 재빌드)
COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser scripts ./scripts
COPY --chown=appuser:appuser tests ./tests
COPY --chown=appuser:appuser data/README.md ./data/README.md
COPY --chown=appuser:appuser data/sirens/all_accidents.json ./data/sirens/all_accidents.json

USER appuser

CMD ["python", "-B", "-m", "scripts.sirens.run", "--upload-images"]