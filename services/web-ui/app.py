#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RAG System - Web UI
Streamlit을 사용한 Web 인터페이스
"""

import json
import os
import time
import uuid
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List

import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

# 설정
RAG_SERVICE_URL = os.getenv("RAG_SERVICE_URL", "http://rag-service:8000")
DOCUMENT_PROCESSOR_URL = os.getenv("DOCUMENT_PROCESSOR_URL", "http://document-processor:8001")

# Streamlit 설정
st.set_page_config(
    page_title="RAG System",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 세션 상태의 초기화
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "conversation_history" not in st.session_state:
    st.session_state.conversation_history = []
if "uploaded_files" not in st.session_state:
    st.session_state.uploaded_files = []

class RAGSystemUI:
    """RAG 시스템의 UI 관리 클래스"""
    
    def __init__(self):
        self.rag_url = RAG_SERVICE_URL
        self.doc_url = DOCUMENT_PROCESSOR_URL
    
    def check_service_health(self, service_url: str, service_name: str) -> Dict[str, Any]:
        """서비스의 상태를 상세확인"""
        try:
            response = requests.get(f"{service_url}/health", timeout=30)
            if response.status_code == 200:
                health_data = response.json()
                return {
                    "healthy": True,
                    "status": health_data.get("status", "unknown"),
                    "all_ready": health_data.get("all_ready", False),
                    "models": health_data.get("models", {}),
                    "embedding_model": health_data.get("embedding_model", {}),
                    "database": health_data.get("database", "unknown"),
                    "details": health_data
                }
            else:
                return {
                    "healthy": False,
                    "status": "unhealthy",
                    "all_ready": False,
                    "error": f"HTTP {response.status_code}"
                }
        except Exception as e:
            return {
                "healthy": False,
                "status": "connection_error",
                "all_ready": False,
                "error": str(e)
            }
    
    def check_all_models_ready(self) -> bool:
        """모든 모델의 준비 상태를 확인"""
        rag_health = self.check_service_health(self.rag_url, "RAG Service")
        doc_health = self.check_service_health(self.doc_url, "Document Processor")
        return rag_health.get("all_ready", False) and doc_health.get("all_ready", False)
    
    def check_embedding_ready(self) -> bool:
        """임베디드 모델의 준비 상태를 확인（문서 업로드 용）"""
        doc_health = self.check_service_health(self.doc_url, "Document Processor")
        if not doc_health.get("healthy", False):
            return False
        
        embedding_model = doc_health.get("embedding_model", {})
        return embedding_model.get("ready", False)
    
    def check_llm_ready(self) -> bool:
        """LLM 모델의 준비 상태를 확인（질문 응답 용）"""
        rag_health = self.check_service_health(self.rag_url, "RAG Service")
        if not rag_health.get("healthy", False):
            return False
        
        models = rag_health.get("models", {})
        llm_model = models.get("llm", {})
        return llm_model.get("ready", False)
    
    def upload_document(self, uploaded_file) -> Dict[str, Any]:
        """문서를 업로드"""
        try:
            files = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
            response = requests.post(f"{self.doc_url}/upload", files=files, timeout=60)
            
            if response.status_code == 200:
                return {"success": True, "data": response.json()}
            else:
                return {"success": False, "error": response.text}
                
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def get_documents(self) -> List[Dict[str, Any]]:
        """문서 목록을 취득"""
        try:
            response = requests.get(f"{self.doc_url}/documents", timeout=30)
            if response.status_code == 200:
                return response.json().get("documents", [])
            return []
        except Exception:
            return []
    
    def delete_document(self, document_id: int) -> bool:
        """문서를 삭제"""
        try:
            response = requests.delete(f"{self.doc_url}/documents/{document_id}", timeout=30)
            return response.status_code == 200
        except Exception:
            return False
    
    def search_documents(self, query: str, max_results: int = 10) -> Dict[str, Any]:
        """문서를 검색"""
        try:
            data = {
                "query": query,
                "max_chunks": max_results,
                "similarity_threshold": 0.5
            }
            response = requests.post(f"{self.rag_url}/search", json=data, timeout=60)
            
            if response.status_code == 200:
                return {"success": True, "data": response.json()}
            else:
                return {"success": False, "error": response.text}
                
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def query_rag(self, question: str, session_id: str) -> Dict[str, Any]:
        """RAG 시스템에 질문"""
        try:
            data = {
                "query": question,
                "max_chunks": 5,
                "similarity_threshold": 0.5
            }
            response = requests.post(f"{self.rag_url}/query", json=data, timeout=120)
            
            if response.status_code == 200:
                return {"success": True, "data": response.json()}
            else:
                return {"success": False, "error": response.text}
                
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def get_conversation_history(self, session_id: str) -> List[Dict[str, Any]]:
        """대화 기록을 취득"""
        try:
            response = requests.get(f"{self.rag_url}/conversations/{session_id}", timeout=30)
            if response.status_code == 200:
                return response.json().get("conversations", [])
            return []
        except Exception:
            return []
    
    def get_system_stats(self) -> Dict[str, Any]:
        """시스템 통계를 취득"""
        try:
            response = requests.get(f"{self.rag_url}/stats", timeout=30)
            if response.status_code == 200:
                return response.json()
            return {}
        except Exception:
            return {}

# UI 인스턴스
ui = RAGSystemUI()

def format_datetime(dt_str: str) -> str:
    """일시 문자열을 포맷팅"""
    try:
        dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d %H:%M')
    except:
        return dt_str

def format_file_size(size_bytes: int) -> str:
    """파일 크기를 MB 형식으로 포맷팅"""
    return f"{size_bytes / 1024 / 1024:.2f}"

def main():
    """메인 함수"""
    st.title("🤖 RAG System - 한국어 문서 질문 응답 시스템")
    
    # 사이드바
    with st.sidebar:
        st.header("📊 시스템 상태")
        
        # 서비스 상태 확인
        rag_health = ui.check_service_health(RAG_SERVICE_URL, "RAG Service")
        doc_health = ui.check_service_health(DOCUMENT_PROCESSOR_URL, "Document Processor")
        
        # RAG Service 상태 표시
        if rag_health["healthy"] and rag_health["all_ready"]:
            st.success("✅ RAG Service: 완전 준비 완료")
        elif rag_health["healthy"]:
            st.warning("⚠️ RAG Service: 연결 OK, 모델 준비 중")
            # 모델 상세 표시
            if "models" in rag_health:
                models = rag_health["models"]
                if "llm" in models:
                    llm_status = "✅" if models["llm"]["ready"] else "⏳"
                    st.text(f"  {llm_status} LLM: {models['llm']['name']}")
                    if not models["llm"]["ready"]:
                        st.text(f"    상태: {models['llm']['message']}")
                if "embedding" in models:
                    emb_status = "✅" if models["embedding"]["ready"] else "⏳"
                    st.text(f"  {emb_status} 임베디드: {models['embedding']['name']}")
                    if not models["embedding"]["ready"]:
                        st.text(f"    상태: {models['embedding']['message']}")
        else:
            st.error("❌ RAG Service: 연결 오류")
            if "error" in rag_health:
                st.text(f"오류: {rag_health['error']}")
            
        # Document Processor 상태 표시
        if doc_health["healthy"] and doc_health["all_ready"]:
            st.success("✅ Document Processor: 완전 준비 완료")
        elif doc_health["healthy"]:
            st.warning("⚠️ Document Processor: 연결 OK, 모델 준비 중")
            # 임베디드 모델 상세 표시
            if "embedding_model" in doc_health:
                emb_model = doc_health["embedding_model"]
                emb_status = "✅" if emb_model.get("ready", False) else "⏳"
                st.text(f"  {emb_status} 임베디드: {emb_model.get('name', 'N/A')}")
                if not emb_model.get("ready", False):
                    st.text(f"    상태: {emb_model.get('message', '다운로드 중')}")
        else:
            st.error("❌ Document Processor: 연결 오류")
            if "error" in doc_health:
                st.text(f"오류: {doc_health['error']}")
        
        # 기능별 사용 가능 상태
        st.divider()
        st.header("🎯 사용 가능 기능")
        
        embedding_ready = ui.check_embedding_ready()
        llm_ready = ui.check_llm_ready()
        
        # 문서 업로드
        if embedding_ready:
            st.success("📤 문서 업로드: 사용 가능")
        else:
            st.error("📤 문서 업로드: 사용 불가")
            st.caption("임베디드 모델의 준비가 필요합니다")
        
        # 검색 기능
        if embedding_ready:
            st.success("🔍 문서 검색: 사용 가능")
        else:
            st.error("🔍 문서 검색: 사용 불가")
            st.caption("임베디드 모델의 준비가 필요합니다")
            
        # 질문 응답 기능
        if llm_ready and embedding_ready:
            st.success("💬 질문 응답: 사용 가능")
        elif embedding_ready:
            st.warning("💬 질문 응답: 부분 사용 가능")
            st.caption("LLM 모델의 준비가 필요합니다")
        else:
            st.error("💬 질문 응답: 사용 불가")
            st.caption("모델의 준비가 필요합니다")
        
        st.divider()
        
        # セッション情報
        st.header("🔗 세션 정보")
        st.info(f"세션ID: {st.session_state.session_id[:8]}...")
        
        if st.button("🔄 새 세션 시작"):
            st.session_state.session_id = str(uuid.uuid4())
            st.session_state.conversation_history = []
            st.rerun()
    
    # 메인 콘텐츠
    tab1, tab2, tab3, tab4 = st.tabs(["💬 질문 응답", "📄 문서 관리", "🔍 검색", "📊 통계"])
    
    # 질문 응답 탭
    with tab1:
        show_chat_interface()
    
    # 문서 관리 탭
    with tab2:
        show_document_management()
    
    # 검색 탭
    with tab3:
        show_search_interface()
    
    # 통계 탭
    with tab4:
        show_statistics()

def show_chat_interface():
    """채팅 인터페이스를 표시"""
    st.header("💬 문서에 질문하기")
    
    # 대화 기록 표시
    conversation_container = st.container()
    
    with conversation_container:
        if st.session_state.conversation_history:
            for i, conv in enumerate(st.session_state.conversation_history):
                # 사용자의 질문
                with st.chat_message("user"):
                    st.write(conv["question"])
                
                # 어시스턴트의 응답
                with st.chat_message("assistant"):
                    st.write(conv["answer"])
                    
                    # 소스 정보
                    if conv.get("sources"):
                        with st.expander("📚 참조 소스"):
                            for j, source in enumerate(conv["sources"]):
                                st.write(f"**{j+1}. {source['filename']}** (유사도: {source['similarity']:.3f})")
                                st.write(f"```\n{source['content_preview']}\n```")
        
        # 새 질문 입력
        question = st.chat_input("문서에 대해 질문해주세요...")
        
        if question:
            # LLM 모델 준비 상태 확인（질문 응답에 필요）
            if not ui.check_llm_ready():
                st.error("⚠️ LLM 모델의 준비가 완료되지 않았습니다")
                st.info("사이드바에서 LLM 모델의 준비 상태를 확인해주세요. 준비가 완료된 후에 질문 응답이 가능합니다.")
                
                # 임베디드 모델이 준비된 경우 검색 기능 안내
                if ui.check_embedding_ready():
                    st.info("💡 문서 검색 기능은 사용 가능합니다. "검색" 탭을 확인해주세요.")
                return
            
            # 사용자의 질문 표시
            with st.chat_message("user"):
                st.write(question)
            
            # 응답 생성
            with st.chat_message("assistant"):
                with st.spinner("응답 생성 중..."):
                    result = ui.query_rag(question, st.session_state.session_id)
                
                if result["success"]:
                    data = result["data"]
                    answer = data["answer"]
                    sources = data["sources"]
                    
                    st.write(answer)
                    
                    # 소스 정보
                    if sources:
                        with st.expander("📚 참조 소스"):
                            for i, source in enumerate(sources):
                                st.write(f"**{i+1}. {source['filename']}** (유사도: {source['similarity']:.3f})")
                                st.write(f"```\n{source['content_preview']}\n```")
                    
                    # 대화 기록에 추가
                    st.session_state.conversation_history.append({
                        "question": question,
                        "answer": answer,
                        "sources": sources,
                        "timestamp": datetime.now().isoformat()
                    })
                    
                else:
                    st.error(f"오류가 발생했습니다: {result['error']}")
            
            st.rerun()

def show_document_management():
    """문서 관리 인터페이스를 표시"""
    st.header("📄 문서 관리")
    
    # 파일 업로드
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.subheader("📤 파일 업로드")
        uploaded_file = st.file_uploader(
            "PDF 또는 Office 파일을 선택해주세요",
            type=["pdf", "docx", "pptx", "xlsx", "txt", "md"],
            help="지원 형식: PDF, Word, PowerPoint, Excel, 텍스트 파일"
        )
        
        if uploaded_file is not None:
            # 임베디드 모델 준비 상태 확인（문서 처리에 필요）
            if not ui.check_embedding_ready():
                st.warning("⚠️ 임베디드 모델의 준비가 완료되지 않았습니다")
                st.info("사이드바에서 임베디드 모델의 준비 상태를 확인해주세요. 준비가 완료된 후에 업로드가 가능합니다.")
                st.button("업로드", disabled=True)
            elif st.button("업로드"):
                with st.spinner("파일을 업로드 중..."):
                    result = ui.upload_document(uploaded_file)
                
                if result["success"]:
                    st.success(f"✅ 파일 '{uploaded_file.name}' 이 업로드되었습니다")
                    st.info("🔄 백그라운드에서 처리 중입니다. 잠시만 기다려주세요.")
                    time.sleep(2)  # 잠시 대기 후 업데이트
                    st.rerun()
                else:
                    st.error(f"❌ 업로드 오류: {result['error']}")
    
    with col2:
        st.subheader("ℹ️ 지원 형식")
        st.markdown("""
        - **PDF**: 텍스트 추출
        - **Word**: .docx형식
        - **PowerPoint**: .pptx형식  
        - **Excel**: .xlsx형식
        - **텍스트**: .txt, .md형식
        
        **한국어 문서 지원**
        """)
    
    st.divider()
    
    # 문서 목록
    st.subheader("📋 문서 목록")
    
    documents = ui.get_documents()
    
    if documents:
        # 상태별 카운트（pandas 사용 안 함）
        status_counts = Counter(doc['status'] for doc in documents)
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("총 문서 수", len(documents))
        with col2:
            st.metric("처리 완료", status_counts.get('processed', 0))
        with col3:
            st.metric("처리 중", status_counts.get('uploaded', 0))
        with col4:
            st.metric("오류", status_counts.get('error', 0))
        
        # 문서 테이블（pandas 사용 안 함）
        table_data = []
        for doc in documents:
            table_data.append({
                'ID': doc.get('id', ''),
                '파일명': doc.get('filename', ''),
                '상태': doc.get('status', ''),
                '크기(MB)': format_file_size(doc.get('file_size', 0)),
                '청크 수': doc.get('total_chunks', 0) or 0,
                '업로드 시간': format_datetime(doc.get('upload_time', ''))
            })
        
        # 행 선택 기능 포함 테이블
        event = st.dataframe(
            table_data,
            use_container_width=True,
            hide_index=True,
            on_select="rerun",
            selection_mode="single-row"
        )
        
        # 선택된 행에 대한 작업
        if event.selection.rows:
            selected_idx = event.selection.rows[0]
            selected_doc = documents[selected_idx]
            
            st.subheader(f"📄 {selected_doc['filename']} 의 상세")
            
            col1, col2 = st.columns([3, 1])
            
            with col1:
                st.write(f"**상태**: {selected_doc['status']}")
                st.write(f"**파일 크기**: {format_file_size(selected_doc['file_size'])} MB")
                st.write(f"**청크 수**: {selected_doc.get('total_chunks', 0)}")
                
                if selected_doc.get('content_preview'):
                    st.write("**내용 프리뷰**:")
                    st.text_area("", selected_doc['content_preview'], height=100, disabled=True)
            
            with col2:
                if st.button("🗑️ 삭제", key=f"delete_{selected_doc['id']}"):
                    if st.session_state.get(f"confirm_delete_{selected_doc['id']}", False):
                        if ui.delete_document(selected_doc['id']):
                            st.success("✅ 문서가 삭제되었습니다")
                            time.sleep(1)
                            st.rerun()
                        else:
                            st.error("❌ 삭제에 실패했습니다")
                    else:
                        st.session_state[f"confirm_delete_{selected_doc['id']}"] = True
                        st.warning("⚠️ 한번 더 클릭하여 삭제를 확인해주세요")
                        st.rerun()
    else:
        st.info("📝 업로드된 문서가 없습니다")

def show_search_interface():
    """검색 인터페이스를 표시"""
    st.header("🔍 문서 검색")
    
    col1, col2 = st.columns([3, 1])
    
    with col1:
        search_query = st.text_input("검색 쿼리를 입력해주세요", placeholder="예: 매출 데이터, 기계 학습 기법, 등")
    
    with col2:
        max_results = st.selectbox("최대 결과 수", [5, 10, 20, 50], index=1)
    
    if search_query:
        if st.button("🔍 검색 실행"):
            with st.spinner("검색 중..."):
                result = ui.search_documents(search_query, max_results)
            
            if result["success"]:
                data = result["data"]
                results = data["results"]
                
                st.success(f"✅ {len(results)} 개의 결과가 있습니다")
                
                if results:
                    for i, item in enumerate(results):
                        with st.expander(f"📄 {item['filename']} (유사도: {item['similarity']:.3f})"):
                            st.write("**내용**:")
                            st.write(item['content'])
                            st.write(f"**문서ID**: {item['document_id']}")
                            st.write(f"**청크ID**: {item['chunk_id']}")
                else:
                    st.warning("🔍 검색 쿼리에 일치하는 결과가 없습니다")
                    
            else:
                st.error(f"❌ 검색 오류: {result['error']}")

def show_statistics():
    """통계 정보를 표시"""
    st.header("📊 시스템 통계")
    
    stats = ui.get_system_stats()
    
    if stats:
        # 문서 통계
        if "documents" in stats and stats["documents"]:
            st.subheader("📄 문서 통계")
            
            doc_stats = stats["documents"]
            
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("총 문서 수", doc_stats.get("total_documents", 0))
            with col2:
                st.metric("처리 완료", doc_stats.get("processed_documents", 0))
            with col3:
                st.metric("오류", doc_stats.get("error_documents", 0))
            with col4:
                st.metric("총 청크 수", doc_stats.get("total_chunks", 0))
            
            # 파일 크기
            total_size_mb = (doc_stats.get("total_file_size", 0) or 0) / 1024 / 1024
            st.metric("총 파일 크기", f"{total_size_mb:.2f} MB")
        
        st.divider()
        
        # 대화 통계
        if "conversations" in stats:
            st.subheader("💬 대화 통계")
            
            conv_stats = stats["conversations"]
            
            # 일별 통계 그래프（pandas 사용 안 함）
            if "daily_stats" in conv_stats and conv_stats["daily_stats"]:
                daily_data = conv_stats["daily_stats"]
                
                # 데이터를 정리（pandas 사용 안 함）
                dates = []
                counts = []
                for item in daily_data:
                    date_str = item.get('conversation_date', '')
                    if date_str:
                        try:
                            date_obj = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                            dates.append(date_obj.strftime('%Y-%m-%d'))
                            counts.append(item.get('daily_count', 0))
                        except:
                            continue
                
                if dates and counts:
                    fig = px.bar(
                        x=dates,
                        y=counts,
                        title="일별 대화 수",
                        labels={'x': '날짜', 'y': '대화 수'}
                    )
                    st.plotly_chart(fig, use_container_width=True)
            
            # 최근 질문
            if "recent_questions" in conv_stats and conv_stats["recent_questions"]:
                st.subheader("🔄 최근 질문")
                recent_questions = conv_stats["recent_questions"]
                
                for i, q in enumerate(recent_questions):
                    with st.expander(f"질문 {i+1}: {q['question'][:50]}..."):
                        st.write(f"**질문**: {q['question']}")
                        st.write(f"**시간**: {q['created_at']}")
    else:
        st.warning("📊 통계 정보를 가져올 수 없습니다")

if __name__ == "__main__":
    main()
