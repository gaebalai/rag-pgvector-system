FROM python:3.13-slim

# 시스템의 종속성을 설치
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python 3.13 지원 : piptools, setuptools, wheel, setuptools-rust를 최신 버전으로 업데이트
RUN pip install --upgrade pip setuptools==75.6.0 wheel setuptools-rust

# Python 3.13 호환성 환경 변수 설정
ENV PIP_NO_BUILD_ISOLATION=0
ENV PIP_USE_PEP517=1

# Python의 종속성을 설치（바이너리의 경우만 사용 시도）
COPY requirements.txt .
RUN pip install --no-cache-dir --prefer-binary -r requirements.txt

# 애플리케이션 소스 코드 복사
COPY . .

EXPOSE 8000

CMD ["python", "app.py"]
