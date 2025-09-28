#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RAG PGVector System - Document Processor Service（Ollama용）
한국어 대응 PDF와 Office 파일 처리 서비스
"""

import asyncio
import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# OCR 라이브러리
import easyocr
# HTTP 클라이언트
import httpx
import openpyxl
# 문서 처리 라이브러리
import PyPDF2
import pytesseract
import uvicorn
from docx import Document
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
# 한국어 텍스트 처리
from konlpy.tag import Okt
from loguru import logger
from pdf2image import convert_from_path
from PIL import Image
from pptx import Presentation
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# 설정
DATABASE_URL = os.getenv("DATABASE_URL")
USE_OLLAMA = os.getenv("USE_OLLAMA", "true").lower() == "true"

# OCR 리더 초기화 (한국어 대응)
ocr_reader = easyocr.Reader(['ko', 'en'], gpu=False)
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text:latest")
UPLOAD_DIR = Path("/app/uploads")
PROCESSED_DIR = Path("/app/processed")

# psycopg3 대응 데이터베이스 연결
if DATABASE_URL:
    if "postgresql://" in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 한국어 토크나이저
okt = Okt()

def preprocess_korean_text(text: str) -> str:
    """한국어 텍스트 전처리"""
    try:
        import re
        
        # 불필요한 공백 및 특수문자 정리
        text = re.sub(r'\s+', ' ', text)  # 연속된 공백을 하나로
        text = re.sub(r'[^\w\s가-힣]', ' ', text)  # 한글, 영문, 숫자만 유지
        text = text.strip()
        
        return text
    except Exception as e:
        logger.warning(f"한국어 텍스트 전처리 오류: {e}")
        return text

def split_korean_text_into_chunks(text: str, chunk_size: int = 600, overlap: int = 100) -> List[str]:
    """한국어 텍스트를 의미 단위로 청크 분할"""
    try:
        # 전처리
        processed_text = preprocess_korean_text(text)
        
        # 문장 단위로 분할 (한국어 특성 고려)
        sentences = re.split(r'[.!?。！？]\s*', processed_text)
        
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # 현재 청크에 문장을 추가했을 때의 길이 확인
            potential_chunk = current_chunk + " " + sentence if current_chunk else sentence
            
            if len(potential_chunk) <= chunk_size:
                current_chunk = potential_chunk
            else:
                # 현재 청크가 비어있지 않으면 저장
                if current_chunk:
                    chunks.append(current_chunk.strip())
                
                # 문장이 청크 크기보다 큰 경우 강제 분할
                if len(sentence) > chunk_size:
                    words = sentence.split()
                    temp_chunk = ""
                    for word in words:
                        if len(temp_chunk + " " + word) <= chunk_size:
                            temp_chunk = temp_chunk + " " + word if temp_chunk else word
                        else:
                            if temp_chunk:
                                chunks.append(temp_chunk.strip())
                            temp_chunk = word
                    current_chunk = temp_chunk
                else:
                    current_chunk = sentence
        
        # 마지막 청크 저장
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        # 빈 청크 제거
        chunks = [chunk for chunk in chunks if chunk.strip()]
        
        logger.info(f"한국어 텍스트를 {len(chunks)}개 청크로 분할")
        return chunks
        
    except Exception as e:
        logger.error(f"한국어 텍스트 청크 분할 오류: {e}")
        # 폴백: 단순 분할
        return [text[i:i+chunk_size] for i in range(0, len(text), chunk_size-overlap)]

def ensure_database_schema():
    """데이터베이스 스키마를 확인・업데이트"""
    try:
        with engine.connect() as conn:
            # filename 컬럼의 길이를 확인・수정
            try:
                conn.execute(text("""
                    ALTER TABLE documents 
                    ALTER COLUMN filename TYPE VARCHAR(255)
                """))
                conn.commit()
                logger.info("데이터베이스 스키마를 업데이트했습니다（filename VARCHAR(255)）")
            except Exception as e:
                if "already exists" in str(e) or "does not exist" in str(e):
                    logger.info("데이터베이스 스키마는 이미 최신입니다")
                else:
                    logger.warning(f"스키마 업데이트 경고: {e}")
            
            # file_type 컬럼의 길이도 확인・수정
            try:
                conn.execute(text("""
                    ALTER TABLE documents 
                    ALTER COLUMN file_type TYPE VARCHAR(100)
                """))
                conn.commit()
                logger.info("데이터베이스 스키마를 업데이트했습니다（file_type VARCHAR(100)）")
            except Exception as e:
                if "already exists" in str(e) or "does not exist" in str(e):
                    logger.info("file_type 컬럼은 이미 적절합니다")
                else:
                    logger.warning(f"file_type 스키마 업데이트 경고: {e}")
                    
    except Exception as e:
        logger.error(f"데이터베이스 스키마 확인 오류: {e}")

# 애플리케이션 시작 시 스키마 확인


@asynccontextmanager
async def lifespan(app: FastAPI):
    """애플리케이션의 라이프사이클 관리"""
    # 시작 시 처리
    logger.info("Document Processor Service 시작 중...")
    ensure_database_schema()
    UPLOAD_DIR.mkdir(exist_ok=True)
    PROCESSED_DIR.mkdir(exist_ok=True)
    logger.info("Document Processor Service 시작 완료")
    yield
    # 종료 시 처리（필요한 경우）
    logger.info("Document Processor Service 종료")

# FastAPI 애플리케이션 초기화（라이프사이클 관리 추가）
app = FastAPI(
    title="RAG Document Processor (Ollama용)", 
    version="2.0.0",
    lifespan=lifespan
)

# 지원하는 파일 타입
SUPPORTED_EXTENSIONS = {
    '.pdf': 'application/pdf',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.txt': 'text/plain'
}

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
    
    # Ollama 임베디드 모델의 준비 상태 확인
    embedding_ready = await check_ollama_model_ready(EMBEDDING_MODEL)
    
    # 전체 서비스 상태 판정
    service_ready = embedding_ready["ready"] and db_status == "connected"
    service_status = "ready" if service_ready else "not_ready"
    
    return {
        "status": service_status,
        "service": "document-processor",
        "mode": "ollama",
        "embedding_model": {
            "name": EMBEDDING_MODEL,
            "ready": embedding_ready["ready"],
            "status": embedding_ready["status"],
            "message": embedding_ready["message"]
        },
        "database": db_status,
        "all_ready": service_ready,
        "ollama_url": OLLAMA_URL,
        "timestamp": datetime.now().isoformat()
    }

@app.get("/")
async def root():
    """루트 엔드포인트"""
    return {
        "message": "RAG Document Processor Service",
        "mode": "Ollama용",
        "version": "2.0.0",
        "docs": "/docs"
    }

@app.get("/test-ollama")
async def test_ollama():
    """Ollama 연결 테스트"""
    try:
        async with httpx.AsyncClient() as client:
            # 모델 목록 가져오기
            response = await client.get(f"{OLLAMA_URL}/api/tags", timeout=10.0)
            if response.status_code == 200:
                models = response.json()
                
                # 임베디드 테스트
                embed_response = await client.post(
                    f"{OLLAMA_URL}/api/embeddings",
                    json={"model": "nomic-embed-text", "prompt": "test"},
                    timeout=30.0
                )
                
                return {
                    "status": "success",
                    "ollama_url": OLLAMA_URL,
                    "models_available": len(models.get("models", [])),
                    "embedding_test_status": embed_response.status_code,
                    "embedding_test_ok": embed_response.status_code == 200,
                    "models": [m["name"] for m in models.get("models", [])]
                }
            else:
                return {
                    "status": "error",
                    "ollama_url": OLLAMA_URL,
                    "error": f"Ollama API 응답 오류: {response.status_code}"
                }
    except Exception as e:
        return {
            "status": "error",
            "ollama_url": OLLAMA_URL,
            "error": str(e)
        }

@app.get("/documents")
async def get_documents():
    """업로드된 문서 목록 가져오기"""
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT id, filename, file_size, file_type, upload_time, 
                       processed_time, status, total_chunks, content_preview
                FROM documents 
                ORDER BY upload_time DESC
            """))
            documents = []
            for row in result:
                documents.append({
                    "id": row[0],
                    "filename": row[1],
                    "file_size": row[2],
                    "file_type": row[3],
                    "upload_time": row[4].isoformat() if row[4] else None,
                    "processed_time": row[5].isoformat() if row[5] else None,
                    "status": row[6],
                    "total_chunks": row[7],
                    "content_preview": row[8][:200] + "..." if row[8] and len(row[8]) > 200 else row[8]
                })
            return {"documents": documents, "count": len(documents)}
    except Exception as e:
        logger.error(f"문서 목록 가져오기 오류: {e}")
        raise HTTPException(status_code=500, detail=f"문서 목록 가져오기 실패: {str(e)}")

@app.get("/documents/{document_id}")
async def get_document(document_id: int):
    """특정 문서 상세 정보 가져오기"""
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT id, filename, file_path, file_size, file_type, upload_time, 
                       processed_time, status, metadata, content_preview, total_chunks
                FROM documents 
                WHERE id = :doc_id
            """), {"doc_id": document_id})
            row = result.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다")
            
            return {
                "id": row[0],
                "filename": row[1],
                "file_path": row[2],
                "file_size": row[3],
                "file_type": row[4],
                "upload_time": row[5].isoformat() if row[5] else None,
                "processed_time": row[6].isoformat() if row[6] else None,
                "status": row[7],
                "metadata": row[8],
                "content_preview": row[9],
                "total_chunks": row[10]
            }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"문서 가져오기 오류: {e}")
        raise HTTPException(status_code=500, detail=f"문서 가져오기 실패: {str(e)}")

@app.delete("/documents/{document_id}")
async def delete_document(document_id: int):
    """문서와 관련 데이터 삭제"""
    session = SessionLocal()
    try:
        # 문서 정보 가져오기
        result = session.execute(text("SELECT filename, file_path FROM documents WHERE id = :document_id"), {"document_id": document_id})
        document = result.fetchone()
        
        if not document:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다")
        
        filename, file_path = document
        
        # 관련 청크 삭제
        delete_chunks_result = session.execute(text("DELETE FROM document_chunks WHERE document_id = :document_id"), {"document_id": document_id})
        chunks_deleted = delete_chunks_result.rowcount
        
        # 문서 삭제
        delete_doc_result = session.execute(text("DELETE FROM documents WHERE id = :document_id"), {"document_id": document_id})
        
        if delete_doc_result.rowcount == 0:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다")
        
        session.commit()
        
        # 파일 시스템에서 파일 삭제（선택사항）
        try:
            if file_path and os.path.exists(file_path):
                os.unlink(file_path)
                logger.info(f"파일 시스템에서 파일 삭제: {file_path}")
        except Exception as file_error:
            logger.warning(f"파일 삭제 오류: {file_error}")
            # 파일 삭제에 실패해도 DB에서 삭제는 성공으로 처리
        
        logger.info(f"문서 삭제 완료: {filename} (청크 수: {chunks_deleted})")
        
        return {
            "status": "success",
            "message": f"문서 '{filename}' 을 삭제했습니다",
            "document_id": document_id,
            "chunks_deleted": chunks_deleted
        }
        
    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error(f"문서 삭제 오류: {e}")
        raise HTTPException(status_code=500, detail=f"문서 삭제 실패: {str(e)}")
    finally:
        session.close()

def preprocess_image_for_ocr(image_path: str) -> str:
    """OCR 용 이미지 전처리 - 품질 향상과 노이즈 제거"""
    try:
        import cv2
        import numpy as np
        from PIL import ImageEnhance, ImageFilter

        # PIL로 이미지 열기
        img = Image.open(image_path)
        
        # 그레이스케일 변환
        if img.mode != 'L':
            img = img.convert('L')
        
        # 해상도 향상（2배 리사이즈）
        width, height = img.size
        img = img.resize((width * 2, height * 2), Image.LANCZOS)
        
        # 컨트라스트 강화
        enhancer = ImageEnhance.Contrast(img)
        img = enhancer.enhance(2.0)
        
        # 샤ープ너스 강화
        enhancer = ImageEnhance.Sharpness(img)
        img = enhancer.enhance(2.0)
        
        # 노이즈 제거 필터
        img = img.filter(ImageFilter.MedianFilter(size=3))
        
        # OpenCV로 더 나은 전처리
        img_array = np.array(img)
        
        # 가우시안 블러로 노이즈 제거
        img_array = cv2.GaussianBlur(img_array, (1, 1), 0)
        
        # 이진화（OTSU 방법）
        _, img_array = cv2.threshold(img_array, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # 모폴로지 처리로 노이즈 제거
        kernel = np.ones((2, 2), np.uint8)
        img_array = cv2.morphologyEx(img_array, cv2.MORPH_CLOSE, kernel)
        
        # 전처리된 이미지를 임시로 저장
        processed_img = Image.fromarray(img_array)
        processed_path = image_path.replace('.png', '_processed.png').replace('.jpg', '_processed.jpg')
        processed_img.save(processed_path)
        
        return processed_path
        
    except Exception as e:
        logger.warning(f"이미지 전처리 오류: {e}")
        return image_path  # 전처리 실패 시 원본 이미지 반환

def extract_text_with_ocr(image_path: str) -> str:
    """OCR로 이미지에서 텍스트를 추출（일본어 대응・강화 버전）"""
    try:
        # 이미지 전처리를 실행
        processed_path = preprocess_image_for_ocr(image_path)
        
        # EasyOCR를 사용（전처리된 이미지로）
        results = ocr_reader.readtext(processed_path)
        text = ""
        for (bbox, text_content, confidence) in results:
            if confidence > 0.3:  # 신뢰도 임계값을 낮춰서 더 많은 텍스트를 가져옵니다
                text += text_content + " "
        
        # EasyOCR로 부족한 경우 Tesseract로 상세 처리
        if len(text.strip()) < 15:
            logger.info("EasyOCR의 결과가 부족하므로 강화 버전 Tesseract로 처리")
            img = Image.open(processed_path)
            
            # Tesseract의 상세 설정（일본어 최적화）
            custom_config = r'--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzあいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽァィゥェォャュョッアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポ一二三四五六七八九十百千万億兆　、。（）「」【】～・'
            
            # 여러 PSM 모드 시도
            for psm in [6, 7, 8, 13]:
                try:
                    config = f'--oem 3 --psm {psm}'
                    text_tesseract = pytesseract.image_to_string(img, lang='jpn+eng', config=config)
                    if len(text_tesseract.strip()) > len(text.strip()):
                        text = text_tesseract
                        logger.info(f"Tesseract PSM {psm}에서 최적 결과: {len(text)} 문자")
                        break
                except Exception as psm_error:
                    logger.warning(f"Tesseract PSM {psm} 오류: {psm_error}")
                    continue
        
        # 임시 파일 정리
        if processed_path != image_path and os.path.exists(processed_path):
            try:
                os.unlink(processed_path)
            except:
                pass
        
        result_text = text.strip()
        logger.info(f"OCR 결과: {len(result_text)} 문자 추출")
        return result_text
        
    except Exception as e:
        logger.error(f"OCR 오류: {e}")
        return ""

def extract_text_from_pdf(file_path: Path) -> str:
    """PDF에서 텍스트를 추출（OCR 폴백 포함）"""
    try:
        # 먼저 일반 텍스트 추출을 시도
        with open(file_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            text = ""
            for page in reader.pages:
                page_text = page.extract_text()
                text += page_text + "\n"
        
        # 텍스트가 충분히 추출된 경우 그대로 반환
        if len(text.strip()) > 100:
            return text.strip()
        
        # 텍스트가 적은 경우 OCR 사용
        logger.info("PDF 내의 텍스트가 적으므로 고품질 OCR 사용")
        try:
            # PDF를 고해상도 이미지로 변환하고 OCR 처리
            images = convert_from_path(file_path, dpi=300, fmt='png')  # 고해상도로 PNG 변환
            ocr_text = ""
            
            logger.info(f"PDF {len(images)} 페이지를 고품질 OCR로 처리 중...")
            
            for i, image in enumerate(images):
                # 임시로 이미지를 저장（고품질 PNG）
                temp_image_path = f"/tmp/pdf_page_{i+1}.png"
                image.save(temp_image_path, 'PNG', optimize=False, quality=100)
                
                # 강화된 OCR로 텍스트 추출
                page_ocr_text = extract_text_with_ocr(temp_image_path)
                
                if page_ocr_text.strip():
                    ocr_text += f"페이지 {i+1}:\n{page_ocr_text}\n\n"
                    logger.info(f"페이지 {i+1}: {len(page_ocr_text)} 문자 추출 성공")
                else:
                    logger.warning(f"페이지 {i+1}: 텍스트 추출 실패")
                
                # 임시 파일 삭제
                try:
                    os.unlink(temp_image_path)
                except:
                    pass
            
            if len(ocr_text.strip()) > len(text.strip()):
                logger.info(f"OCR 성공: {len(ocr_text)} 문자 추출 (원본: {len(text)} 문자)")
                return ocr_text.strip()
            else:
                logger.warning("OCR로도 개선이 없으므로 원본 텍스트 반환")
                return text.strip()
        
        except Exception as ocr_error:
            logger.error(f"PDF OCR 오류: {ocr_error}")
            return text.strip()
            
    except Exception as e:
        logger.error(f"PDF 읽기 오류: {e}")
        return ""

def extract_text_from_docx(file_path: Path) -> str:
    """DOCX에서 텍스트를 추출（LibreOffice 폴백）"""
    try:
        # 먼저 python-docx로 직접 텍스트 추출을 시도
        doc = Document(file_path)
        direct_text = ""
        for paragraph in doc.paragraphs:
            direct_text += paragraph.text + "\n"
        
        # 테이블의 텍스트도 추출
        for table in doc.tables:
            for row in table.rows:
                row_text = []
                for cell in row.cells:
                    if cell.text.strip():
                        row_text.append(cell.text.strip())
                if row_text:
                    direct_text += " | ".join(row_text) + "\n"
        
        # 직접 추출로 충분한 텍스트를 가져왔다면
        if len(direct_text.strip()) > 50:
            logger.info(f"DOCX 직접 추출 성공: {len(direct_text)} 문자")
            return direct_text.strip()
        
        # LibreOffice로 변환을 시도
        logger.info("DOCX 내의 텍스트가 적으므로 LibreOffice로 변환을 시도")
        return extract_text_with_libreoffice(file_path, direct_text)
        
    except Exception as e:
        logger.error(f"DOCX 읽기 오류: {e}")
        # 오류의 경우 LibreOffice로 폴백
        return extract_text_with_libreoffice(file_path, "")

def extract_text_from_pptx(file_path: Path) -> str:
    """PPTX에서 텍스트를 추출（LibreOffice 우선, OCR 폴백）"""
    try:
        # 먼저 python-pptx로 직접 텍스트 추출을 시도
        prs = Presentation(file_path)
        direct_text = ""
        
        for slide_num, slide in enumerate(prs.slides, 1):
            slide_text = f"슬라이드 {slide_num}:\n"
            slide_content = ""
            
            for shape in slide.shapes:
                if hasattr(shape, 'text') and shape.text.strip():
                    slide_content += shape.text.strip() + "\n"
                # 테이블의 처리
                elif shape.has_table:
                    table = shape.table
                    for row in table.rows:
                        row_text = []
                        for cell in row.cells:
                            if cell.text.strip():
                                row_text.append(cell.text.strip())
                        if row_text:
                            slide_content += " | ".join(row_text) + "\n"
            
            direct_text += slide_text + slide_content + "\n"
        
        # 직접 추출로 충분한 텍스트를 가져왔다면
        if len(direct_text.strip()) > 100:
            logger.info(f"PPTX 직접 추출 성공: {len(direct_text)} 문자")
            return direct_text.strip()
        
        # LibreOffice로 PDF로 변환하고 텍스트 추출
        logger.info("PPTX 내의 텍스트가 적으므로 LibreOffice로 PDF 변환을 시도")
        return extract_text_with_libreoffice(file_path, direct_text)
        
    except Exception as e:
        logger.error(f"PPTX 읽기 오류: {e}")
        return ""

def extract_text_with_libreoffice(file_path: Path, fallback_text: str = "") -> str:
    """LibreOffice를 사용하여 파일을 PDF로 변환하고 텍스트를 추출"""
    try:
        import subprocess
        import tempfile

        # 지원되는 파일 형식 확인
        supported_extensions = {'.pptx', '.ppt', '.docx', '.doc', '.xlsx', '.xls', '.odp', '.ods', '.odt'}
        if file_path.suffix.lower() not in supported_extensions:
            logger.warning(f"LibreOffice에서 지원되지 않는 형식: {file_path.suffix}")
            return fallback_text
        
        # 임시 디렉토리 생성
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            
            # LibreOffice로 PDF로 변환
            logger.info(f"LibreOffice로 변환 중: {file_path.name} ({file_path.suffix})")
            result = subprocess.run([
                'libreoffice', '--headless', '--convert-to', 'pdf',
                '--outdir', str(output_dir), str(file_path)
            ], capture_output=True, text=True, timeout=120)
            
            if result.returncode != 0:
                logger.warning(f"LibreOffice 변환 실패 (종료 코드: {result.returncode})")
                if result.stderr:
                    logger.warning(f"오류 상세: {result.stderr}")
                return fallback_text
            
            # 변환된 PDF 파일 찾기
            pdf_files = list(output_dir.glob("*.pdf"))
            if not pdf_files:
                logger.warning("변환된 PDF 파일을 찾을 수 없습니다")
                return fallback_text
            
            pdf_path = pdf_files[0]
            logger.info(f"PDF 변환 성공: {pdf_path.name} (크기: {pdf_path.stat().st_size} bytes)")
            
            # PDF에서 텍스트 추출
            pdf_text = extract_text_from_pdf(pdf_path)
            
            # LibreOffice 추출 결과 확인
            if len(pdf_text.strip()) > max(len(fallback_text.strip()), 50):
                logger.info(f"LibreOffice 추출 성공: {len(pdf_text)} 문자 (원본: {len(fallback_text)} 문자)")
                return pdf_text
            else:
                # LibreOffice로도 개선이 없는 경우 OCR 시도
                logger.info("LibreOffice로도 텍스트가 적으므로 OCR 시도")
                return extract_text_with_ocr_from_pdf(pdf_path, fallback_text)
    
    except subprocess.TimeoutExpired:
        logger.error("LibreOffice 변환이 타임아웃되었습니다（120초）")
        return fallback_text
    except Exception as e:
        logger.error(f"LibreOffice 처리 오류: {e}")
        return fallback_text

def extract_text_with_ocr_from_pdf(pdf_path: Path, fallback_text: str = "") -> str:
    """PDF에서 이미지를 추출하고 OCR 처리를 실행"""
    try:
        # PDF를 이미지로 변환하고 OCR 처리
        images = convert_from_path(pdf_path)
        ocr_text = ""
        
        for i, image in enumerate(images):
            # 임시로 이미지를 저장
            temp_image_path = f"/tmp/ocr_page_{i+1}.png"
            image.save(temp_image_path, 'PNG')
            
            # OCR로 텍스트 추출
            page_ocr_text = extract_text_with_ocr(temp_image_path)
            if page_ocr_text.strip():
                ocr_text += f"페이지 {i+1} (OCR):\n{page_ocr_text}\n\n"
            
            # 임시 파일 삭제
            os.unlink(temp_image_path)
        
        # OCR 결과 확인
        if len(ocr_text.strip()) > len(fallback_text.strip()):
            logger.info(f"OCR 추출 성공: {len(ocr_text)} 문자 (원본: {len(fallback_text)} 문자)")
            return ocr_text.strip()
        else:
            logger.info("OCR로도 개선이 없으므로 원본 텍스트 반환")
            return fallback_text
    
    except Exception as e:
        logger.error(f"OCR 처리 오류: {e}")
        return fallback_text

def extract_text_from_xlsx(file_path: Path) -> str:
    """XLSX에서 텍스트를 추출（LibreOffice 폴백）"""
    try:
        # 먼저 openpyxl로 직접 텍스트 추출을 시도
        workbook = openpyxl.load_workbook(file_path, data_only=True)
        direct_text = ""
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            direct_text += f"시트: {sheet_name}\n"
            for row in sheet.iter_rows(values_only=True):
                row_text = " ".join([str(cell) for cell in row if cell is not None])
                if row_text.strip():
                    direct_text += row_text + "\n"
        
        # 직접 추출로 충분한 텍스트를 가져왔다면
        if len(direct_text.strip()) > 50:
            logger.info(f"XLSX 직접 추출 성공: {len(direct_text)} 문자")
            return direct_text.strip()
        
        # LibreOffice로 변환을 시도
        logger.info("XLSX 내의 텍스트가 적으므로 LibreOffice로 변환을 시도")
        return extract_text_with_libreoffice(file_path, direct_text)
        
    except Exception as e:
        logger.error(f"XLSX 읽기 오류: {e}")
        # 오류의 경우 LibreOffice로 폴백
        return extract_text_with_libreoffice(file_path, "")

def extract_text_from_file(file_path: Path) -> str:
    """파일 형식에 따라 텍스트를 추출"""
    extension = file_path.suffix.lower()
    
    if extension == '.pdf':
        return extract_text_from_pdf(file_path)
    elif extension == '.docx':
        return extract_text_from_docx(file_path)
    elif extension == '.pptx':
        return extract_text_from_pptx(file_path)
    elif extension == '.xlsx':
        return extract_text_from_xlsx(file_path)
    elif extension == '.txt':
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        except UnicodeDecodeError:
            with open(file_path, 'r', encoding='euk-kr') as f:
                return f.read()
    else:
        raise ValueError(f"지원되지 않는 파일 형식: {extension}")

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
            
            # 임베디드 모델의 경우 embeddings 엔드포인트로 테스트
            if "embed" in model_name.lower():
                test_response = await client.post(
                    f"{OLLAMA_URL}/api/embeddings",
                    json={"model": matched_model, "prompt": "test"},
                    timeout=60.0
                )
            else:
                # LLM 모델의 경우 generate 엔드포인트로 테스트
                test_response = await client.post(
                    f"{OLLAMA_URL}/api/generate",
                    json={"model": matched_model, "prompt": "test", "stream": False},
                    timeout=60.0
                )
            
            if test_response.status_code == 200:
                return {"ready": True, "status": "ready", "message": f"모델 '{matched_model}' 준비 완료"}
            else:
                return {"ready": False, "status": "model_loading", "message": f"모델 '{matched_model}' 읽기 중"}
                
    except Exception as e:
        logger.error(f"모델 준비 상태 확인 오류: {e}")
        return {"ready": False, "status": "error", "message": f"오류: {str(e)}"}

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
                # 폴백: 더미 벡터（768차원）
                return [0.0] * 768
    except Exception as e:
        logger.error(f"Ollama 연결 오류: {e}")
        # 폴백: 더미 벡터（768차원）
        return [0.0] * 768

@app.post("/upload")
async def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    """문서 업로드"""
    try:
        # 파일 검증
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일 이름이 필요합니다")
        
        file_extension = Path(file.filename).suffix.lower()
        if file_extension not in SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=400, 
                detail=f"지원되지 않는 파일 형식: {file_extension}"
            )
        
        # 파일 저장
        UPLOAD_DIR.mkdir(exist_ok=True)
        file_path = UPLOAD_DIR / file.filename
        
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        # 백그라운드에서 문서 처리
        background_tasks.add_task(process_document, file_path, file.filename)
        
        return {
            "status": "success",
            "message": "파일 업로드 완료。백그라운드에서 처리 중...",
            "filename": file.filename,
            "file_size": len(content),
            "mode": "Ollama"
        }
        
    except Exception as e:
        logger.error(f"업로드 오류: {e}")
        raise HTTPException(status_code=500, detail=str(e))

async def process_document(file_path: Path, filename: str):
    """문서 처리（비동기）"""
    try:
        logger.info(f"문서 처리 시작: {filename}")
        
        # 텍스트 추출
        content = extract_text_from_file(file_path)
        if not content.strip():
            logger.warning(f"텍스트를 추출할 수 없습니다: {filename}")
            return
        
        # 한국어 특성을 고려한 청크 분할
        chunks = split_korean_text_into_chunks(content, chunk_size=600, overlap=100)
        
        # 데이터베이스 저장 준비
        session = SessionLocal()
        try:
            # 문서 정보 저장
            doc_id = await save_document_info(session, filename, file_path, content)
            
            # 청크 처리
            for i, chunk in enumerate(chunks):
                embedding = await get_embeddings_ollama(chunk)
                await save_document_chunk(session, doc_id, i, chunk, embedding)
            
            # 문서 상태를 완료로 업데이트
            session.execute(text("""
                UPDATE documents 
                SET status = 'processed', processed_time = CURRENT_TIMESTAMP, total_chunks = :total_chunks
                WHERE id = :doc_id
            """), {"doc_id": doc_id, "total_chunks": len(chunks)})
            
            session.commit()
            logger.info(f"문서 처리 완료: {filename} ({len(chunks)}청크)")
            
        except Exception as e:
            session.rollback()
            logger.error(f"데이터베이스 저장 오류: {e}")
            # 오류 시 상태 업데이트
            try:
                if 'doc_id' in locals():
                    session.execute(text("""
                        UPDATE documents 
                        SET status = 'error', processed_time = CURRENT_TIMESTAMP
                        WHERE id = :doc_id
                    """), {"doc_id": doc_id})
                    session.commit()
            except Exception as update_error:
                logger.error(f"오류 상태 업데이트 실패: {update_error}")
        finally:
            session.close()
            
    except Exception as e:
        logger.error(f"문서 처리 오류: {e}")

async def save_document_info(session, filename: str, file_path: Path, content: str) -> int:
    """문서 정보를 데이터베이스에 저장"""
    file_size = file_path.stat().st_size
    file_type = SUPPORTED_EXTENSIONS.get(file_path.suffix.lower(), "unknown")
    
    # 파일 이름의 길이 제한（255자）
    safe_filename = filename[:255] if len(filename) > 255 else filename
    
    # 파일 형식의 길이 제한（100자）
    safe_file_type = file_type[:100] if len(file_type) > 100 else file_type
    
    # 콘텐츠 프리뷰의 길이 제한（500자）
    safe_content_preview = content[:500] if len(content) > 500 else content
    
    try:
        result = session.execute(text("""
            INSERT INTO documents (filename, file_path, file_size, file_type, content_preview, status)
            VALUES (:filename, :file_path, :file_size, :file_type, :content_preview, 'processing')
            RETURNING id
        """), {
            "filename": safe_filename,
            "file_path": str(file_path),
            "file_size": file_size,
            "file_type": safe_file_type,
            "content_preview": safe_content_preview
        })
        
        doc_id = result.scalar()
        logger.info(f"문서 정보 저장 완료: {safe_filename} (ID: {doc_id})")
        return doc_id
        
    except Exception as e:
        logger.error(f"문서 정보 저장 오류: {e}")
        logger.error(f"파라미터: filename={safe_filename}, file_type={safe_file_type}")
        raise

async def save_document_chunk(session, doc_id: int, chunk_index: int, content: str, embedding: List[float]):
    """문서 청크를 데이터베이스에 저장"""
    session.execute(text("""
        INSERT INTO document_chunks (document_id, chunk_index, content, embedding)
        VALUES (:document_id, :chunk_index, :content, :embedding)
        ON CONFLICT (document_id, chunk_index) 
        DO UPDATE SET content = EXCLUDED.content, embedding = EXCLUDED.embedding
    """), {
        "document_id": doc_id,
        "chunk_index": chunk_index,
        "content": content,
        "embedding": embedding
    })

if __name__ == "__main__":
    uvicorn.run(
        "app:app", 
        host="0.0.0.0", 
        port=8001,
        reload=False,
        log_level="info"
    )
