# 🤖 RAG System - Ollama 전용 한국어 문서 질문 응답 시스템

PostgreSQL 15 + pg_vector를 사용한 고성능 한국어 대응 RAG(Retrieval Augmented Generation) 시스템입니다. **Ollama**를 사용하여 **완전 로컬 실행**으로 개인 정보를 보호하면서 정밀한 질문 응답을 제공합니다.

## ✨ 주요 기능

- **📄 다양한 파일 형식 대응**: PDF, Word(.docx), PowerPoint(.pptx), Excel(.xlsx), 텍스트 파일
- **🇰🇷 한국어 최적화**: 한국어 문서의 적절한 분할 및 벡터화(KoNLPy 사용)
- **🔍 빠른 검색**: pg_vector를 사용하여 코사인 유사도 검색(768차원 벡터)
- **💬 직관적 인 UI** : Streamlit 기반의 사용하기 쉬운 웹 인터페이스
- **📊 통계·분석**: 문서 처리 상황과 대화 통계의 시각화
- **🔄 실시간 처리**: 백그라운드에서 비동기 문서 처리
- **🔒 개인 정보 보호** : 완전 로컬 처리로 데이터가 외부로 전송되지 않음
- **🌐 오프라인 지원** : 인터넷 연결이 필요하지 않음
- **🚀 RESTful API**: 검색, 질문 응답, 통계 취득을 위한 API 엔드포인트

## 🎯 사용 모델

### 🤖 LLM 모델

- **gpt-oss:20b**: 메인 언어 모델(Ollama 경유)
- 한국어 대응의 고성능 오픈 소스 모델

### 🔍 임베디드 모델

- **nomic-embed-text:latest**: 768차원 벡터 생성
- 고정밀한 의미적 검색을 실현
- 한국어 텍스트에 최적화됨

### 📊 모델 성능 비교

| 항목 | 본 시스템 | 기존 시스템 |
|------|------------|--------------|
| **🎯 한국어 정밀도** | 고정밀도 | 표준 |
| **💰 운영 비용** | 무료 | 무료 |
| **⚡ 응답** | 5-10초 | 3-8초 |
| **🔒 개인 정보 보호** | 전체 로컬 | 전체 로컬 |
| **🌐 오프라인** | 가능 | 가능 |
| **📊 리소스** | 30GB+ RAM 권장 | 16GB+ RAM |
| **🔧 사용자 정의** | 완전 자유 | 완전 자유 |

## 🏗️ 시스템 구성

```mermaid
graph TB
    subgraph "🌐 프론트엔드 레이어"
        UI[🖥️ Web UI<br/>Streamlit<br/>포트: 8501]
    end
    
    subgraph "⚙️ 애플리케이션 레이어"
        RAG[🧠 RAG サービス<br/>FastAPI<br/>포트: 8000<br/>• 쿼리처리<br/>• LLM통합<br/>• 백터검색]
        DOC[📄 문서처리<br/>FastAPI<br/>포트: 8001<br/>• 파일업로드<br/>• 텍스트추출<br/>• LibreOffice + OCR]
    end
    
    subgraph "🤖 AI/ML레이어"
        OLLAMA[🦙 Ollama 서비스<br/>포트: 11434<br/>• LLM: gpt-oss:20b<br/>• 임베디드: nomic-embed-text<br/>• 로컬추론]
    end
    
    subgraph "🗄️ 데이터레이어"
        DB[(🐘 PostgreSQL 15<br/>포트: 5432<br/>• 벡터데이터베이스<br/>• pg_vector확장<br/>• 문서 메타데이터)]
        FILES[📁 파일스토리지<br/>• 업로드 디렉토리<br/>• 처리된 파일]
    end
    
    subgraph "🔧 개발환경"
        VOLUMES[📦 볼륨마운트<br/>• 핫리로드<br/>• 소스코드동기화<br/>• 개발모드]
    end
    
    %% 사용자조작
    UI -->|질문응답 및 검색| RAG
    UI -->|파일 업로드| DOC
    UI -->|문서 관리| DOC
    
    %% 서비스간 통신
    RAG -->|쿼리포함| OLLAMA
    RAG -->|LLM응답생성| OLLAMA
    RAG -->|벡터검색| DB
    
    DOC -->|텍스트포함| OLLAMA
    DOC -->|메타데이터 저장| DB
    DOC -->|파일저장| FILES
    
    %% 개발지원
    VOLUMES -.->|소스마운트| UI
    VOLUMES -.->|소스마운트| RAG
    VOLUMES -.->|소스마운트| DOC
    
    %% Styling
    classDef frontend fill:#e1f5fe,stroke:#01579b,stroke-width:2px
    classDef application fill:#f3e5f5,stroke:#4a148c,stroke-width:2px
    classDef ai fill:#e8f5e8,stroke:#1b5e20,stroke-width:2px
    classDef data fill:#fff3e0,stroke:#e65100,stroke-width:2px
    classDef dev fill:#fce4ec,stroke:#880e4f,stroke-width:2px
    
    class UI frontend
    class RAG,DOC application
    class OLLAMA ai
    class DB,FILES data
    class VOLUMES dev
```

## 🚀 빠른시작

### 전제조건

- Docker Desktop이 설치되어 있어야 함
- **30GB이사으이 RAM권장**（Ollama LLM모델용）
- 50GB이상의 여유디스크공간（모델파일용）

### 📋 설정

```bash
cd rag-pgvector-system

# 시스템설정
./setup.sh
```
### 🌐 오프라인 환경

- **권장**: 모든 모델 지원
- **특징**: 인터넷 연결 필요 없음

## 📖 사용법

### 🌐 Web UI(권장)

#### 문서 업로드

1. 웹 UI의 📄 문서 관리 탭으로 이동
2. PDF 또는 Office 파일 선택
3. 업로드 버튼을 클릭
4. 백그라운드에서 자동으로 처리됩니다.

#### 질문 응답

1. 💬 질문 응답 탭으로 이동
2. 채팅 입력란에 질문을 입력
3. 문서 기반 응답 및 참조 소스가 표시됩니다.

#### 검색 기능

1. 🔍 검색 탭으로 이동
2. 검색어 입력
3. 관련 문서 청크가 유사도와 함께 표시됩니다.

### 🚀 REST API

#### 주요 엔드포인트

- **문서 처리 서비스(포트: 8001)**

```bash
# 문서 업로드
curl -X POST http://localhost:8001/upload \
  -F "file=@document.pdf"

# 문서 목록 획득
curl http://localhost:8001/documents

# 특정 문서 세부 사항
curl http://localhost:8001/documents/{document_id}

# 헬스 체크
curl http://localhost:8001/health
```

- **RAG 서비스(포트: 8000)**

```bash
# 검색 전용 (응답 생성 없음)
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query": "검색 쿼리", "max_chunks": 5}'

# 질문 응답 (검색 + LLM 응답 생성)
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"query": "질문 내용", "max_chunks": 5}'

# 시스템 통계
curl http://localhost:8000/stats

# 헬스 체크
curl http://localhost:8000/health

# API 사양
curl http://localhost:8000/docs
```

## 🔧 관리 및 유지 보수

### 기본 Docker 명령

```bash
# 시스템 상태 확인
docker compose ps

# 로그 확인
docker compose logs -f

# 시스템 정지
docker compose down

# 시스템 재부팅
docker compose restart

# Ollama모델 목록 확인
curl http://localhost:11434/api/tags

# 모든 서비스 재부팅
docker compose restart

# 데이터베이스 재설정 (주의 : 모든 데이터 삭제)
docker compose down -v && docker compose up -d
```

### 🐛 문제 해결

#### 🚨 메모리 부족으로 부팅 실패

이 시스템은 대형 LLM 모델(gpt-oss:20b)을 사용하므로 충분한 메모리가 필요합니다:

```bash
# 현재 메모리 사용량 확인
docker stats

# Docker 메모리 제한 확인
docker info | grep -i memory

# 시스템 메모리 확인(Linux/macOS)
free -h  # Linux
vm_stat | grep free  # macOS
```

**메모리 부족의 경우의 해결 방법:**

1. **다른 애플리케이션 종료**
2. **Docker Desktop 메모리 제한 증가**(설정 > Resources > Memory)
3. **경량 모델 사용**(필요한 경우)

#### 서비스가 시작되지 않는 경우

```bash
# 모든 서비스의 상태 확인
docker compose ps

# 로그에서 오류 확인
docker compose logs
```

#### Ollama 모델 다운로드 오류

```bash
# LLM 모델을 수동으로 다운로드
curl -X POST http://localhost:11434/api/pull -d '{"name":"gpt-oss:20b"}'

# 내장 모델을 수동으로 다운로드
curl -X POST http://localhost:11434/api/pull -d '{"name":"nomic-embed-text:latest"}'

# 모델 목록 확인
curl http://localhost:11434/api/tags
```

#### 📊 메모리 최적화 및 성능 조정

```bash
# 실시간 메모리 사용량 모니터링
docker stats --no-stream

# Ollama 메모리 사용량 조정(compose.yml)
# OLLAMA_MAX_LOADED_MODELS = 1 # 동시로드 모델 수 제한
# OLLAMA_KEEP_ALIVE = 5m # 메모리 유지 시간 단축

# 시스템 전체 메모리 정리
docker system prune -f
docker volume prune -f

# 대형 파일 확인
du -sh ./data/*
```

**🔧 성능 최적화 설정:**

1. **Ollama설정 조정**:
   - `OLLAMA_NUM_PARALLEL=2`: 병렬 처리 수 제한
   - `OLLAMA_KEEP_ALIVE=5m`: 메모리 유지 시간 단축

2. **서비스 리소스 제한**:
   - RAG Service: 1GB제한
   - Document Processor: 2GB제한
   - Ollama: 24GB제한(필요한 경우 조정)

## 📊 최적화 모범 사례

### ⚡ 성능 모니터링 및 메모리 관리

#### 실시간 모니터링

```bash
# 서비스 별 메모리 사용량
docker stats --format "table {{.Container}}\t{{.MemUsage}}\t{{.MemPerc}}"

# Ollama 모델 로드 상태
curl -s http://localhost:11434/api/ps

# 전체 시스템의 상태
curl -s http://localhost:8000/health | jq .
curl -s http://localhost:8001/health | jq .
```

#### 📈 예상 메모리 사용량

| 구성 요소 | 유휴 시간 | 처리 중 | 비고 |
|---|---|---|---|
| **Ollama (LLM)** | 13-15GB | 16-20GB | gpt-oss:20b 로드 시 |
| **Ollama (Embed)** | 270MB | 500MB | nomic-embed-text 사용시 |
| **PostgreSQL** | 200MB | 500MB | 벡터 데이터베이스 |
| **RAG Service** | 100MB | 300MB | 질문 응답 처리 시 |
| **Document Processor** | 150MB | 800MB | 파일 처리 시(LibreOffice 포함) |
| **Web UI** | 50MB | 100MB | Streamlit |
| **시스템 예약** | 2GB | 4GB | Docker 오버헤드 |
| **합계** |**16-18GB**|**22-26GB**|**추천 30GB**|

### 프롬프트 엔지니어링

### 🎯 할루시네이션 방지 프롬프트 전략

```text
■ 기본 프롬프트 구조
“아래 컨텍스트를 기반으로 질문에 답변하세요.

【중요한 제약】
1. 자신감이 80% 이상인 경우에만 답변해 주세요
2. 정답에는 1점, 오답에는 -3점, 무응답에는 0점이 주어집니다
3. 컨텍스트에 명확한 정보가 없으면 "정보가 부족하기 때문에 응답 할 수 없습니다"라고 말하십시오.
4. 추측이나 일반 지식으로의 보완은 피해, 제공된 정보만을 사용해 주세요

【응답 포맷】
- 자신감: [0-100%]
- 답변: [구체적인 답변 내용]
- 근거: [컨텍스트의 해당 부분]"
```

### 🔧 오류 회피 전략

**단기적인 헐시네이션 방지 방법:**

1. **신뢰도 스코어링** 
- 70% 미만은 무응답을 선택 
- 페널티 스코어(정답+1점, 오답-3점, 무응답 0점)에 의한 신중한 판단

2. ** 출처의 명시** 
- 답변 근거의 필수 제시 
- 컨텍스트 외부 정보의 사용 금지

3. **단계적 응답 시스템** 
- 확실한 부분만 답변 
- 불명확한 부분은 명시적으로 분리

4. **프롬프트 엔지니어링** 
- 특정 제약 조건 설정 
- 검증 가능한 답변 형식 강제

## 🔐 보안 및 개인 정보

### Ollama의 장점

- **완전 로컬 처리**: 데이터가 외부로 전송되지 않음
- **기업 기밀 대응**: 사내 네트워크 내에서 완결
- **GDPR 준수**: 개인 데이터 보호 규정 준수
- **사용자 정의 가능**: 특정 분야에 대한 특화 학습이 가능

### 🎯 적용 장면

#### ✅이 시스템이 최적의 장면

- 📊 **기업 기밀 문서 분석**: 개인정보 보호 최우선 순위
- 💰 **대량 문서 처리**: 비용 절감이 중요
- 🌐 **오프라인 환경**: 사내 네트워크 한정
- 🔧 **사용자 정의 요청**: 특정 분야에 대한 전문 학습
- 🔒 **데이터 보호**: GDPR 등의 규제 대응
- 🏠 **개인 이용**: API 요금을 신경쓰지 않고 이용
- 🏢 **사내 시스템** : 완전 사내 관리 필요

### 🔧 기술 사양

#### 시스템 요구 사항

- **OS**: Docker 지원 OS(Linux, macOS, Windows)
- **RAM**: **30GB 이상 권장**(Ollama LLM 모델용) 
- gpt-oss:20b: ~13GB 
- nomic-embed-text: ~270MB 
- PostgreSQL + 서비스: ~2GB 
- 시스템 예약: ~14GB
- **저장소**: **50GB 이상의 여유 공간** 
- Docker 이미지: ~5GB 
- Ollama 모델: ~14GB 
- 데이터베이스: ~1GB 
- 로그 임시 파일: ~5GB 
- 처리 파일용: ~25GB
- **CPU**: **멀티코어 권장**(최소 4코어, 8코어 이상 권장)
- **네트워크**: 최초 설정 시에만 인터넷 연결 필요(모델 다운로드용)

#### 사용 기술 스택

- **컨테이너**: Docker Compose
- **데이터베이스**: PostgreSQL 15 + pg_vector
- **백엔드**: FastAPI(Python 3.13)
- **프런트 엔드**: Streamlit
- **LLM**: Ollama (gpt-oss:20b)
- **포함**: nomic-embed-text:latest (768차원)
- **한국어 처리**: 

## 📄 라이센스

MIT License

## 🙋‍♂️ 지원

기술적인 질문이나 문제가 발생한 경우 :

1. **로그 확인**: `docker compose logs > debug.log`
2. **시스템 확인**: 설치 스크립트 실행
3. **환경설정**: `.env`파일 설정 확인

---

**🚀 완전 로컬, 프라이빗, 무료 일본어 RAG 시스템을 즐기세요! **

### 📊 시스템 구성 세부 사항

```text
┌─────────────────────────────────────────────────────────────┐
│                    RAG System Architecture                  │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐ │
│  │   Web UI    │  │ RAG Service │  │ Document Processor  │ │
│  │ (Streamlit) │◄─┤  (FastAPI)  │◄─┤     (FastAPI)      │ │
│  │ Port: 8501  │  │ Port: 8000  │  │    Port: 8001       │ │
│  └─────────────┘  └─────────────┘  └─────────────────────┘ │
│         │                 │                      │         │
│         │                 │                      │         │
│  ┌─────────────────────────┼──────────────────────┼───────┐ │
│  │                         ▼                      ▼       │ │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────────┐ │ │
│  │  │   Ollama    │  │ PostgreSQL  │  │   File System   │ │ │
│  │  │   (LLM)     │  │ + pg_vector │  │   (Uploads)     │ │ │
│  │  │Port: 11434  │  │ Port: 5432  │  │                 │ │ │
│  │  └─────────────┘  └─────────────┘  └─────────────────┘ │ │
│  │                                                         │ │
│  │              Docker Network (rag-network)               │ │
│  └─────────────────────────────────────────────────────────┘ │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```
