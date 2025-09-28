FROM python:3.13-slim

# 시스템 종속성 설치
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python의 종속성을 설치
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 애플리케이션의 소스 코드를 복사
COPY . .

# 필요한 디렉토리 만들기
RUN mkdir -p /app/uploads

EXPOSE 8501

CMD ["streamlit", "run", "app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
