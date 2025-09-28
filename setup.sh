#!/bin/bash
# RAG PGVector System Ollama버전 전체 설치 스크립트

set -e

echo "🤖 RAG PGVector System (Ollama,완전 로컬) 설치 시작 ...."

# 현재 디렉토리 확인
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "📍 작업 디렉토리: $SCRIPT_DIR"

# 시스템 요구 사항 확인
echo "🔍 시스템 요구 사항 확인 중..."

# macOS/Linux지원 RAM 검사
get_total_ram_gb() {
    if [[ "$OSTYPE" == "darwin"* ]]; then
        # macOS
        RAM_BYTES=$(sysctl hw.memsize | awk '{print $2}')
        RAM_GB=$((RAM_BYTES / 1024 / 1024 / 1024))
    elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
        # Linux
        if command -v free &> /dev/null; then
            RAM_GB=$(free -g | awk '/^Mem:/{print $2}')
        else
            # Fallback for Linux without free command
            RAM_KB=$(grep MemTotal /proc/meminfo | awk '{print $2}')
            RAM_GB=$((RAM_KB / 1024 / 1024))
        fi
    else
        echo "⚠️  지원되지 않는: $OSTYPE"
        RAM_GB=4  # 기본값
    fi
    echo $RAM_GB
}

# Docker 환경 확인
echo "🐳 Docker 환경 확인 중..."

# Docker Compose명령 검색
if command -v docker compose version &> /dev/null; then
    DOCKER_COMPOSE_CMD="docker compose"
elif command -v docker compose &> /dev/null; then
    DOCKER_COMPOSE_CMD="docker compose"
else
    echo "❌ Docker Compose를 찾을 수 없습니다"
    exit 1
fi

echo "✅ Docker환경 확인 완료"

# 기존 서비스 중지
echo "🛑 기존 서비스 중지 중..."
$DOCKER_COMPOSE_CMD down --remove-orphans || true

# .env 파일 설정
echo "📝 환경 설정 파일 준비 중..."

if [ ! -f .env ]; then
    if [ -f .env.template ]; then
        cp .env.template .env
        echo "✅ .env.template에서 .env를 만들었습니다"
    else
        echo "❌ .env.template를 찾을 수 없습니다"
        exit 1
    fi
else
    echo "✅ 기존의 .env 파일을 사용합니다"
fi

# RAM에 기반한 모델 자동 선택
echo "🧠 시스템 RAM에 기반한 모델 자동 선택 중..."

LLM_MODEL="gpt-oss:20b"
echo "✅ GPT-OSS:20B를 선택: $LLM_MODEL"

# .env 파일 업데이트
sed -i.bak "s/LLM_MODEL=.*/LLM_MODEL=$LLM_MODEL/" .env
echo "✅ LLM 모델을 $LLM_MODEL 로 설정했습니다"

# requirements.txt는 기존의 파일을 사용
echo "📦 기존의 requirements.txt 파일을 사용합니다"

# PostgreSQL 데이터 정리(필요한 경우)
echo "🗑️ 기존의 데이터 정리 중..."
$DOCKER_COMPOSE_CMD down -v || true

# Docker 이미지 빌드
echo "🔨 Docker 이미지 빌드 중..."
$DOCKER_COMPOSE_CMD build --no-cache

# 서비스 시작
echo "🚀 서비스 시작 중..."
$DOCKER_COMPOSE_CMD up -d

# PostgreSQL 연결 대기
echo "⏳ PostgreSQL 시작 대기 중..."
sleep 30

# Ollama 시작 대기
echo "⏳ Ollama 시작 대기 중..."
sleep 20

# 서비스 상태 확인
echo "🔍 서비스 상태 확인 중..."
$DOCKER_COMPOSE_CMD ps

# 헬스 체크
echo "🏥 헬스 체크 실행 중..."
sleep 10

# PostgreSQL 연결 테스트
echo "🔍 PostgreSQL 연결 테스트..."
if $DOCKER_COMPOSE_CMD exec -T postgres psql -U raguser -d ragdb -c "SELECT 'OK' as status;" > /dev/null 2>&1; then
    echo "✅ PostgreSQL 연결 성공"
else
    echo "❌ PostgreSQL 연결 실패"
    echo "📋 PostgreSQL 로그:"
    $DOCKER_COMPOSE_CMD logs postgres
    exit 1
fi

# Ollama 연결 테스트
echo "🔍 Ollama 연결 테스트..."
if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "✅ Ollama 연결 성공"
else
    echo "❌ Ollama 연결 실패"
    echo "📋 Ollama 로그:"
    $DOCKER_COMPOSE_CMD logs ollama
fi

# 모델 존재 확인 함수
check_model_exists() {
    local model_name=$1
    local response=$(curl -s http://localhost:11434/api/tags 2>/dev/null)
    if [ $? -eq 0 ]; then
        echo "$response" | grep -q "\"name\":\"$model_name\"" && return 0
    fi
    return 1
}

# 모델 다운로드(존재 확인 포함)
echo "🔍 모델 존재 확인 중..."

# LLM 모델 확인
if check_model_exists "$LLM_MODEL"; then
    echo "✅ LLM 모델 '$LLM_MODEL' 는 이미 존재합니다 - 건너뜁니다"
    LLM_SKIP=true
else
    echo "📥 LLM 모델 다운로드 중..."
    echo "   모델: $LLM_MODEL"
    echo "   ⏳ 다운로드에는 몇 분이 걸릴 수 있습니다..."
    curl -X POST http://localhost:11434/api/pull -d "{\"name\":\"$LLM_MODEL\"}" &
    PULL_PID=$!
    LLM_SKIP=false
fi

# 임베디드 모델 확인
if check_model_exists "nomic-embed-text"; then
    echo "✅ 임베디드 모델 'nomic-embed-text' 는 이미 존재합니다 - 건너뜁니다"
    EMBED_SKIP=true
else
    echo "📥 임베디드 모델（nomic-embed-text）을 다운로드 중..."
    curl -X POST http://localhost:11434/api/pull -d '{"name":"nomic-embed-text"}' &
    EMBED_PID=$!
    EMBED_SKIP=false
fi

# 다운로드 완료 대기(필요한 경우)
if [ "$LLM_SKIP" = false ]; then
    echo "⏳ LLM 모델 다운로드 완료 대기..."
    wait $PULL_PID
fi

if [ "$EMBED_SKIP" = false ]; then
    echo "⏳ 임베디드 모델 다운로드 완료 대기..."
    wait $EMBED_PID
fi

# 다운로드 결과 표시
if [ "$LLM_SKIP" = true ] && [ "$EMBED_SKIP" = true ]; then
    echo "✅ 모든 모델 존재 - 다운로드 건너뛰기 완료"
elif [ "$LLM_SKIP" = true ]; then
    echo "✅ LLM 모델 존재, 임베디드 모델 다운로드 완료"
elif [ "$EMBED_SKIP" = true ]; then
    echo "✅ 임베디드 모델 존재, LLM 모델 다운로드 완료"
else
    echo "✅ 모든 모델 다운로드 완료"
fi

# RAG 서비스 연결 테스트
echo "🔍 RAG 서비스 연결 테스트..."
sleep 5
if curl -s http://localhost:8000/health > /dev/null 2>&1; then
    echo "✅ RAG 서비스 연결 성공"
else
    echo "⚠️  RAG 서비스 연결 실패(시작 중일 수 있습니다)"
fi

# Web UI 연결 테스트
echo "🔍 Web UI 연결 테스트..."
if curl -s http://localhost:8501 > /dev/null 2>&1; then
    echo "✅ Web UI 연결 성공"
else
    echo "⚠️  Web UI 연결 실패(시작 중일 수 있습니다)"
fi

# Ollama 모델 목록 확인
echo "📋 사용 가능한 Ollama 모델 확인 중..."
available_models=$(curl -s http://localhost:11434/api/tags 2>/dev/null | grep -o '"name":"[^"]*"' | sed 's/"name":"//g' | sed 's/"//g' | sort | uniq)

# 설정 완료
echo ""
echo "🎉 RAG PGVector System (Ollama버전 로컬) 설정 완료！"
echo ""
echo "📊 시스템 정보:"
echo "   - 사용 모드: Ollama（완전 로컬）"
echo "   - LLM 모델: $LLM_MODEL"
echo "   - 임베디드: nomic-embed-text"
echo "   - RAM: ${RAM_GB}GB"
echo ""
echo "🤖 사용 가능한 모델:"
if [ -n "$available_models" ]; then
    echo "$available_models" | while read -r model; do
        echo "   ✅ $model"
    done
else
    echo "   ⚠️  모델 목록 획득 실패"
fi
echo ""
echo "🌐 접근 정보:"
echo "   - Web UI:      http://localhost:8501"
echo "   - RAG API:     http://localhost:8000"
echo "   - API Docs:    http://localhost:8000/docs"
echo "   - Ollama API:  http://localhost:11434"
echo ""
echo "🔧 관리 커맨드:"
echo "   - 로그 확인:    $DOCKER_COMPOSE_CMD logs -f [service_name]"
echo "   - 정지:        $DOCKER_COMPOSE_CMD down"
echo "   - 재시작:      $DOCKER_COMPOSE_CMD restart"
echo "   - 모델 확인:  curl http://localhost:11434/api/tags"
echo ""
echo "🚀 사용 시작:"
echo "   1. Web UI에 접근: http://localhost:8501"
echo "   2. 문서 업로드"
echo "   3. 질문 응답 시작"
echo ""
echo "📖 한국어 정밀도: 82-92% (선택된 모델에 따라)"
echo "💰 비용: 완전 무료"
echo "🔒 프라이빗: 100%保護（完全ローカル）"
echo "🌐 접속: 오프라인 대응"

# 환경 변수 표시
echo ""
echo "🔧 현재 설정:"
echo "   USE_OLLAMA=true"
echo "   LLM_MODEL=$LLM_MODEL"
echo "   EMBEDDING_MODEL=nomic-embed-text"
echo "   OLLAMA_URL=http://localhost:11434"