#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RAG PGVector System - RAG Service(Ollama 전용・psycopg3 대응)
Ollama 전용, 경량 모드 전환 가능한 일본어 RAG 서비스
"""

import asyncio
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx
import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# 설정
DATABASE_URL = os.getenv("DATABASE_URL")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
USE_OLLAMA = os.getenv("USE_OLLAMA", "true").lower() == "true"
LIGHTWEIGHT_MODE = os.getenv("LIGHTWEIGHT_MODE", "false").lower() == "true"
LLM_MODEL = os.getenv("LLM_MODEL", "japanese-stablelm:3b-instruct")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")

# psycopg3 대응 데이터베이스 연결
if DATABASE_URL:
    # psycopg3를 사용하기 위한 URL 변경
    if "postgresql://" in DATABASE_URL and "+psycopg" not in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://")

# create_engine로 psycopg3를 명시적으로 지정
engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# FastAPI 애플리케이션 초기화
service_type = "ollama"
app = FastAPI(title=f"RAG PGVector Service ({service_type})", version="2.0.0")

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 데이터 모델
class QueryRequest(BaseModel):
    query: str
    max_chunks: Optional[int] = 5
    similarity_threshold: Optional[float] = 0.5

class SearchRequest(BaseModel):
    query: str
    max_chunks: Optional[int] = 5
    similarity_threshold: Optional[float] = 0.5

class QueryResponse(BaseModel):
    answer: str
    sources: List[Dict[str, Any]]
    metadata: Dict[str, Any]

class SearchResponse(BaseModel):
    results: List[Dict[str, Any]]
    total_count: int
    metadata: Dict[str, Any]

@dataclass
class SearchResult:
    chunk_id: int
    document_id: int
    filename: str
    content: str
    similarity: float

@app.get("/health")
async def health_check():
    """헬스 체크 엔드포인트 - 모델 준비 상태도 포함"""
    try:
        # 데이터베이스 연결 테스트
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as e:
        logger.error(f"데이터베이스 연결 오류: {e}")
        db_status = "disconnected"
    
    # Ollama 모델의 준비 상태 확인
    llm_ready = await check_ollama_model_ready(LLM_MODEL)
    embedding_ready = await check_ollama_model_ready(EMBEDDING_MODEL)
    
    # 전체 서비스 상태 판정
    all_models_ready = llm_ready["ready"] and embedding_ready["ready"]
    service_status = "ready" if all_models_ready and db_status == "connected" else "not_ready"
    
    return {
        "status": service_status,
        "service": "rag-service",
        "mode": service_type,
        "models": {
            "llm": {
                "name": LLM_MODEL,
                "ready": llm_ready["ready"],
                "status": llm_ready["status"],
                "message": llm_ready["message"]
            },
            "embedding": {
                "name": EMBEDDING_MODEL,
                "ready": embedding_ready["ready"],
                "status": embedding_ready["status"],
                "message": embedding_ready["message"]
            }
        },
        "database": db_status,
        "all_ready": all_models_ready,
        "psycopg_version": "3.x",
        "timestamp": datetime.now().isoformat()
    }

@app.get("/")
async def root():
    """루트 엔드포인트"""
    return {
        "message": "RAG Service - Ollama専用",
        "mode": service_type,
        "llm_model": LLM_MODEL,
        "embedding_model": EMBEDDING_MODEL,
        "version": "2.0.0",
        "docs": "/docs"
    }

async def get_embeddings_ollama(text: str) -> List[float]:
    """Ollama로 임베디드 벡터를 생성"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/embeddings",
                json={"model": EMBEDDING_MODEL, "prompt": text},
                timeout=30.0
            )
            if response.status_code == 200:
                result = response.json()
                return result.get("embedding", [])
            else:
                logger.error(f"Ollama 임베디드 생성 오류: {response.status_code}")
                # 폴백: 더미 벡터
                return [0.0] * 1024
    except Exception as e:
        logger.error(f"Ollama 연결 오류: {e}")
        # 폴백: 더미 벡터
        return [0.0] * 768

async def check_ollama_model_exists(model_name: str) -> bool:
    """Ollama 모델의 존재 확인"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{OLLAMA_URL}/api/tags", timeout=10.0)
            if response.status_code == 200:
                models = response.json()
                available_models = [m["name"] for m in models.get("models", [])]
                return model_name in available_models
            return False
    except Exception as e:
        logger.error(f"모델 존재 확인 오류: {e}")
        return False

async def check_ollama_model_ready(model_name: str) -> Dict[str, Any]:
    """Ollama 모델의 준비 상태를 자세히 확인"""
    try:
        async with httpx.AsyncClient() as client:
            # 모델 목록 가져오기
            response = await client.get(f"{OLLAMA_URL}/api/tags", timeout=30.0)
            if response.status_code != 200:
                return {"ready": False, "status": "ollama_unavailable", "message": "Ollama接続不可"}
            
            models = response.json()
            available_models = [m["name"] for m in models.get("models", [])]
            
            # 모델 이름 매칭（:latest 태그도 고려）
            model_found = False
            matched_model = model_name
            
            for available_model in available_models:
                # 완전 일치
                if model_name == available_model:
                    model_found = True
                    matched_model = available_model
                    break
                # :latest 태그 있는 매칭
                elif f"{model_name}:latest" == available_model:
                    model_found = True
                    matched_model = available_model
                    break
                # 기본 이름으로 매칭（역 패턴）
                elif available_model.replace(":latest", "") == model_name:
                    model_found = True
                    matched_model = available_model
                    break
            
            if not model_found:
                return {"ready": False, "status": "model_not_found", "message": f"모델 '{model_name}' 을 찾을 수 없습니다"}
            
            # 임베디드 모델의 경우 임베디드 API로 테스트
            if "embed" in model_name.lower():
                test_response = await client.post(
                    f"{OLLAMA_URL}/api/embeddings",
                    json={"model": matched_model, "prompt": "test"},
                    timeout=30.0
                )
            else:
                # 모델의 실제 테스트 실행（경량 테스트）
                test_response = await client.post(
                    f"{OLLAMA_URL}/api/generate",
                    json={
                        "model": matched_model,
                        "prompt": "hi",
                        "stream": False,
                        "options": {
                            "num_predict": 1  # 1 토큰의 생성만 테스트
                        }
                    },
                    timeout=60.0
                )
            
            if test_response.status_code == 200:
                result = test_response.json()
                # 임베디드 모델의 경우 embedding 필드를 확인
                if "embed" in model_name.lower():
                    if result.get("embedding") is not None and "error" not in result:
                        return {"ready": True, "status": "ready", "message": f"모델 '{matched_model}' 준비 완료"}
                    else:
                        error_msg = result.get("error", "不明なエラー")
                        return {"ready": False, "status": "model_error", "message": f"모델 '{matched_model}' 오류: {error_msg}"}
                else:
                    # LLM 모델의 경우 response 필드를 확인
                    if result.get("response") is not None and "error" not in result:
                        return {"ready": True, "status": "ready", "message": f"모델 '{matched_model}' 준비 완료"}
                    else:
                        error_msg = result.get("error", "알 수 없는 오류")
                        return {"ready": False, "status": "model_error", "message": f"모델 '{matched_model}' 오류: {error_msg}"}
            else:
                return {"ready": False, "status": "model_loading", "message": f"모델 '{matched_model}' 읽기 중"}
                
    except Exception as e:
        logger.error(f"모델 준비 상태 확인 오류: {e}")
        return {"ready": False, "status": "error", "message": f"오류: {str(e)}"}

def parse_llm_response_with_confidence(response: str) -> Optional[Dict[str, Any]]:
    """LLM 응답에서 신뢰도를 추출하고 임계값 확인"""
    try:

        # 신뢰도의 추출
        confidence_match = re.search(r'자신감[：:]\s*(\d+)%?', response)
        if not confidence_match:
            # 신뢰도가 명시되지 않은 경우 기본값
            confidence = 50
        else:
            confidence = int(confidence_match.group(1))
        
        # 신뢰도가 임계값 이하인 경우 무응답
        if confidence < 80:
            return None
        
        # 응답 부분의 추출
        answer_match = re.search(r'답변[：:]\s*(.*?)(?=근거[：:]|$)', response, re.DOTALL)
        if answer_match:
            answer = answer_match.group(1).strip()
        else:
            answer = response
        
        # 근거 부분의 추출
        evidence_match = re.search(r'근거[：:]\s*(.*?)$', response, re.DOTALL)
        evidence = evidence_match.group(1).strip() if evidence_match else ""
        
        # 포맷팅된 응답을 생성
        formatted_response = f"""**답변**
{answer}

**자신감**: {confidence}%

**근거**: {evidence if evidence else '제공된 컨텍스트에 기반합니다'}"""
        
        return {
            "confidence": confidence,
            "answer": answer,
            "evidence": evidence,
            "formatted_response": formatted_response
        }
        
    except Exception as e:
        logger.error(f"응답 파싱 오류: {e}")
        return None

async def generate_llm_response_ollama(query: str, context: str) -> str:
    """Ollama로 응답을 생성"""
    try:
        prompt = f"""아래의 컨텍스트에 기반하여 질문에 답변해주세요.

【중요한 제약】
1. 자신감이 80% 이상인 경우에만 응답해주세요
2. 정답에는 1점, 오답에는 -3점, 무응답에는 0점이 부여됩니다
3. 컨텍스트에 명확한 정보가 없으면 '제공된 정보로는 응답할 수 없습니다'라고 말하십시오
4. 추측이나 일반 지식으로의 보완은 피해, 제공된 정보만을 사용해 주세요

【응답 포맷】
자신감: [0-100%]
답변: [구체적인 응답 내용]
근거: [컨텍스트의 해당 부분]

컨텍스트:
{context}

질문: {query}

답변:"""

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": LLM_MODEL,
                    "prompt": prompt,
                    "stream": False
                },
                timeout=60.0
            )
            
            if response.status_code == 200:
                result = response.json()
                raw_response = result.get("response", "")
                
                # 자신감 확인과 응답 포맷 확인
                parsed_response = parse_llm_response_with_confidence(raw_response)
                
                if parsed_response:
                    logger.info(f"LLM 응답 생성 성공 (자신감: {parsed_response.get('confidence', 'N/A')}%)")
                    return parsed_response.get("formatted_response", raw_response)
                else:
                    logger.warning("자신감이 낮아 무응답을 선택")
                    return "제공된 정보로는 확실한 답변을 할 수 없으므로, 답변을 차단합니다."
            else:
                logger.error(f"Ollama 응답 생성 오류: {response.status_code}")
                return "죄송합니다만, 응답을 생성할 수 없습니다."
                
    except Exception as e:
        logger.error(f"Ollama 연결 오류: {e}")
        return "죄송합니다만, 응답을 생성할 수 없습니다."

async def search_similar_chunks(query_embedding: List[float], max_chunks: int = 5, similarity_threshold: float = 0.7) -> List[SearchResult]:
    """유사한 청크를 검색"""
    session = SessionLocal()
    try:
        # 벡터를 문자열 형식으로 변환하여 PostgreSQL에서 적절하게 처리
        embedding_str = '[' + ','.join(map(str, query_embedding)) + ']'
        
        # SQLAlchemy의 파라미터 바인딩이 아닌, 직접 문자열 보간을 사용
        sql_query = f"""
            SELECT 
                dc.id as chunk_id,
                dc.document_id,
                d.filename,
                dc.content,
                1 - (dc.embedding <=> '{embedding_str}'::vector) as similarity
            FROM document_chunks dc
            JOIN documents d ON dc.document_id = d.id
            WHERE 1 - (dc.embedding <=> '{embedding_str}'::vector) > :similarity_threshold
            ORDER BY dc.embedding <=> '{embedding_str}'::vector
            LIMIT :max_chunks
        """
        
        result = session.execute(text(sql_query), {
            "similarity_threshold": similarity_threshold,
            "max_chunks": max_chunks
        })
        
        results = []
        for row in result:
            results.append(SearchResult(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                filename=row.filename,
                content=row.content,
                similarity=row.similarity
            ))
        
        return results
        
    except Exception as e:
        logger.error(f"유사 검색 오류: {e}")
        return []
    finally:
        session.close()

@app.post("/search", response_model=SearchResponse)
async def search_documents(request: SearchRequest):
    """문서 검색 엔드포인트（응답 생성 없음）"""
    try:
        logger.info(f"검색 쿼리 수신: {request.query}")
        
        # 입력 검증
        if not request.query or not request.query.strip():
            raise HTTPException(status_code=422, detail="쿼리가 비어 있습니다")
        
        if len(request.query.strip()) < 2:
            raise HTTPException(status_code=422, detail="쿼리는 2자 이상으로 입력해주세요")
        
        # 쿼리의 임베디드 벡터를 생성（Ollama의 경우）
        query_embedding = await get_embeddings_ollama(request.query.strip())
        
        if not query_embedding or all(x == 0.0 for x in query_embedding):
            raise HTTPException(status_code=500, detail="임베디드 벡터의 생성에 실패했습니다")
        
        # 유사한 청크를 검색
        similar_chunks = await search_similar_chunks(
            query_embedding, 
            request.max_chunks, 
            request.similarity_threshold
        )
        
        # 결과를 포맷팅
        results = []
        for chunk in similar_chunks:
            results.append({
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "filename": chunk.filename,
                "content": chunk.content[:500] + "..." if len(chunk.content) > 500 else chunk.content,
                "similarity": round(chunk.similarity, 4)
            })
        
        return SearchResponse(
            results=results,
            total_count=len(results),
            metadata={
                "query": request.query.strip(),
                "max_chunks": request.max_chunks,
                "similarity_threshold": request.similarity_threshold,
                "timestamp": datetime.now().isoformat()
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"검색 오류: {e}")
        raise HTTPException(status_code=500, detail=f"검색 처리 중 오류가 발생했습니다: {str(e)}")

@app.post("/query", response_model=QueryResponse)
async def query_documents(request: QueryRequest):
    """문서에 대해 쿼리를 실행"""
    try:
        logger.info(f"쿼리 수신: {request.query}")
        
        # 입력 검증
        if not request.query or not request.query.strip():
            raise HTTPException(status_code=422, detail="쿼리가 비어 있습니다")
        
        if len(request.query.strip()) < 2:
            raise HTTPException(status_code=422, detail="쿼리는 2자 이상으로 입력해주세요")
        
        # 쿼리의 임베디드 벡터를 생성（Ollama의 경우）
        query_embedding = await get_embeddings_ollama(request.query.strip())
        
        if not query_embedding or all(x == 0.0 for x in query_embedding):
            raise HTTPException(status_code=500, detail="임베디드 벡터의 생성에 실패했습니다")
        
        # 유사한 청크를 검색
        similar_chunks = await search_similar_chunks(
            query_embedding, 
            request.max_chunks, 
            request.similarity_threshold
        )
        
        if not similar_chunks:
            return QueryResponse(
                answer="관련 문서를 찾을 수 없습니다.",
                sources=[],
                metadata={
                    "mode": service_type,
                    "model": LLM_MODEL,
                    "chunks_found": 0
                }
            )
        
        # 컨텍스트를 구성
        context = "\n\n".join([f"[{chunk.filename}]: {chunk.content}" for chunk in similar_chunks])
        
        # 응답을 생성（Ollama의 경우）
        answer = await generate_llm_response_ollama(request.query, context)
        
        # 소스 정보를 구성
        sources = [
            {
                "filename": chunk.filename,
                "content": chunk.content[:200] + "..." if len(chunk.content) > 200 else chunk.content,
                "similarity": round(chunk.similarity, 3)
            }
            for chunk in similar_chunks
        ]
        
        # 대화 기록을 저장
        await save_conversation(request.query, answer, sources)
        
        return QueryResponse(
            answer=answer,
            sources=sources,
            metadata={
                "mode": service_type,
                "model": LLM_MODEL,
                "chunks_found": len(similar_chunks),
                "timestamp": datetime.now().isoformat()
            }
        )
        
    except Exception as e:
        logger.error(f"쿼리 처리 오류: {e}")
        raise HTTPException(status_code=500, detail=str(e))

async def save_conversation(question: str, answer: str, sources: List[Dict]):
    """대화 기록을 저장"""
    session = SessionLocal()
    try:
        session.execute(text("""
            INSERT INTO conversations (session_id, question, answer, source_chunks, metadata)
            VALUES (:session_id, :question, :answer, :source_chunks, :metadata)
        """), {
            "session_id": str(uuid.uuid4()),
            "question": question,
            "answer": answer,
            "source_chunks": json.dumps(sources, ensure_ascii=False),
            "metadata": json.dumps({
                "mode": service_type,
                "model": LLM_MODEL,
                "timestamp": datetime.now().isoformat()
            }, ensure_ascii=False)
        })
        session.commit()
    except Exception as e:
        logger.error(f"대화 기록 저장 오류: {e}")
        session.rollback()
    finally:
        session.close()

@app.get("/stats")
async def get_stats():
    """시스템 통계 정보"""
    session = SessionLocal()
    try:
        result = session.execute(text("SELECT * FROM document_stats"))
        row = result.fetchone()
        if row:
            stats = dict(row._mapping)
        else:
            stats = {}
        
        conversation_count = session.execute(text("SELECT COUNT(*) FROM conversations")).scalar()
        stats["total_conversations"] = conversation_count
        
        return {
            "stats": stats,
            "mode": service_type,
            "models": {
                "llm": LLM_MODEL,
                "embedding": EMBEDDING_MODEL
            }
        }
    except Exception as e:
        logger.error(f"통계 취득 오류: {e}")
        return {"error": str(e)}
    finally:
        session.close()

if __name__ == "__main__":
    uvicorn.run(
        "app:app", 
        host="0.0.0.0", 
        port=8000,
        reload=False,
        log_level="info"
    )
