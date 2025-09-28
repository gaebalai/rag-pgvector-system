FROM python:3.13-slim

# 시스템 종속성 설치
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    libreoffice \
    poppler-utils \
    tesseract-ocr \
    tesseract-ocr-jpn \
    tesseract-ocr-eng \
    wget \
    libgl1 \
    libglib2.0-0 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /var/cache/apt/archives/*

WORKDIR /app

# Python의 종속성을 설치
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 애플리케이션 소스 코드 복사
COPY . .

# 필요한 디렉토리 만들기
RUN mkdir -p /app/uploads /app/processed

EXPOSE 8001

CMD ["python", "app.py"]
