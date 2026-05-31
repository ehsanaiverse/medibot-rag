"""
Phase 3 — Streamlit Chatbot UI
--------------------------------
Features:
  • Persistent conversation history in session state
  • Streaming-style "thinking" spinner while Groq responds
  • Source documents panel (which PDF pages were used)
  • Sidebar with model info, clear-chat button
  • Clean medical-themed dark UI via custom CSS
  • PDF upload with validation
  • Document manager with delete functionality
  • Automatic reindexing after upload/delete
"""

import os
import streamlit as st
from pathlib import Path
from src.create_vectorstore import (
    get_list_pdfs,
    save_uploaded_file,
    delete_pdf,
    rebuild_vectorstore,
)
from src.llm_pipeline import get_rag_chain, reload_rag_chain

PROJECT_ROOT = Path(__file__).parent.resolve()
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

MAX_FILE_SIZE_MB = 50
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

st.set_page_config(
    page_title="MediBot",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)


st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600&family=DM+Mono:wght@400;500&display=swap');

html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }

.stApp { background: #0d1117; color: #e6edf3; }

[data-testid="stSidebar"] { background: #161b22; border-right: 1px solid #21262d; }
[data-testid="stSidebar"] * { color: #e6edf3 !important; }

.medibot-header {
    display: flex; align-items: center; gap: 14px;
    padding: 28px 0 18px 0; border-bottom: 1px solid #21262d; margin-bottom: 24px;
}
.medibot-logo { font-size: 3.5rem; line-height: 1; }
.medibot-title {
    font-size: 2.5rem; font-weight: 600; letter-spacing: -0.5px;
    color: #58a6ff; margin: 0;
}
.medibot-subtitle { font-size: 1rem; color: #8b949e; margin: 2px 0 0 0; font-weight: 400; }

.chat-row { display: flex; margin-bottom: 18px; align-items: flex-start; gap: 12px; }
.chat-row.user { flex-direction: row-reverse; }

.avatar {
    width: 36px; height: 36px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 1rem; flex-shrink: 0; margin-top: 2px;
}
.avatar.bot  { background: #1f6feb; }
.avatar.user { background: #238636; }

.bubble {
    max-width: 74%; padding: 13px 16px; border-radius: 12px;
    font-size: 0.92rem; line-height: 1.65;
}
.bubble.bot { background: #161b22; border: 1px solid #21262d; border-top-left-radius: 3px; color: #e6edf3; }
.bubble.user { background: #1f4068; border: 1px solid #2d5a9e; border-top-right-radius: 3px; color: #e6edf3; }

.sources-card {
    background: #0d1f0d; border: 1px solid #238636; border-radius: 8px;
    padding: 10px 14px; margin-top: 10px; font-size: 0.8rem;
    color: #3fb950; font-family: 'DM Mono', monospace;
}
.sources-card .src-title {
    font-weight: 500; margin-bottom: 5px; font-size: 0.75rem;
    text-transform: uppercase; letter-spacing: 0.08em; color: #238636;
}
.sources-card .src-item { padding: 2px 0; }

.stTextInput > div > div > input {
    background: #161b22 !important; border: 1px solid #30363d !important;
    border-radius: 8px !important; color: #e6edf3 !important;
    font-family: 'DM Sans', sans-serif !important; font-size: 0.92rem !important;
    padding: 12px 16px !important;
}
.stTextInput > div > div > input:focus {
    border-color: #58a6ff !important; box-shadow: 0 0 0 3px rgba(88,166,255,0.15) !important;
}

.stButton > button {
    background: #21262d !important; color: #e6edf3 !important;
    border: 1px solid #30363d !important; border-radius: 8px !important;
    font-family: 'DM Sans', sans-serif !important; font-size: 0.85rem !important;
    transition: all 0.15s ease !important;
}
.stButton > button:hover { background: #30363d !important; border-color: #58a6ff !important; }

.send-btn > button {
    background: #1f6feb !important; border-color: #1f6feb !important;
    color: white !important; font-weight: 500 !important;
}
.send-btn > button:hover { background: #388bfd !important; border-color: #388bfd !important; }

hr { border-color: #21262d !important; }

.chat-container { max-height: 62vh; overflow-y: auto; padding-right: 6px; scroll-behavior: smooth; }

.stSpinner > div { border-top-color: #58a6ff !important; }

.status-badge {
    display: inline-flex; align-items: center; gap: 6px;
    background: #0d1f0d; border: 1px solid #238636; border-radius: 20px;
    padding: 3px 10px; font-size: 0.75rem; color: #3fb950; margin-bottom: 12px;
}
.status-dot {
    width: 7px; height: 7px; background: #3fb950; border-radius: 50%;
    animation: pulse 2s infinite;
}
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }

.warning-banner {
    background: #3d2e00; border: 1px solid #d29922; border-radius: 8px;
    padding: 12px 16px; margin-bottom: 16px; font-size: 0.9rem; color: #e3b341;
}

.doc-manager { margin-top: 20px; padding: 12px; background: #0d1117; border-radius: 8px; }
.doc-item { display: flex; align-items: center; justify-content: space-between; padding: 8px 4px; border-bottom: 1px solid #21262d; }
.doc-item:last-child { border-bottom: none; }
.doc-name { font-size: 0.85rem; color: #e6edf3; font-family: 'DM Mono', monospace; }
.doc-delete { background: none; border: none; cursor: pointer; font-size: 1rem; padding: 2px 6px; }
.doc-delete:hover { color: #f85149; }

#MainMenu, footer, header { visibility: hidden; }
</style>
""", unsafe_allow_html=True)


if "messages" not in st.session_state:
    st.session_state.messages = []

if "rag_chain" not in st.session_state:
    st.session_state.rag_chain = None

if "chain_loaded" not in st.session_state:
    st.session_state.chain_loaded = False

if "needs_reindex" not in st.session_state:
    st.session_state.needs_reindex = False

if "loaded_docs" not in st.session_state:
    st.session_state.loaded_docs = []

if "last_processed_input" not in st.session_state:
    st.session_state.last_processed_input = ""

if "user_input" not in st.session_state:
    st.session_state.user_input = ""


def initialize_chain():
    """Initialize the RAG chain, handling all error cases."""
    try:
        st.session_state.rag_chain = get_rag_chain()
        st.session_state.chain_loaded = True
        st.session_state.needs_reindex = False
        st.session_state.loaded_docs = get_list_pdfs()
        return True
    except FileNotFoundError as e:
        st.session_state.chain_loaded = False
        st.session_state.rag_chain = None
        return f"Vectorstore not found: {e}"
    except EnvironmentError as e:
        st.session_state.chain_loaded = False
        st.session_state.rag_chain = None
        return f"API Key error: {e}"
    except Exception as e:
        st.session_state.chain_loaded = False
        st.session_state.rag_chain = None
        return f"Error: {e}"


def handle_reindex():
    """Handle the vectorstore rebuild process."""
    try:
        with st.spinner("🔄 Re-indexing all documents..."):
            rebuild_vectorstore()
        st.session_state.rag_chain = reload_rag_chain()
        st.session_state.chain_loaded = True
        st.session_state.needs_reindex = False
        st.session_state.loaded_docs = get_list_pdfs()
        st.toast("✅ Documents indexed successfully!", icon="🎉")
        return True
    except FileNotFoundError as e:
        return str(e)
    except ValueError as e:
        return str(e)
    except RuntimeError as e:
        return str(e)
    except Exception as e:
        return f"Unexpected error during reindex: {e}"


def handle_upload(uploaded_files):
    """Handle uploaded PDF files with validation."""
    if not uploaded_files:
        return None, None

    saved_files = []
    errors = []

    for uploaded_file in uploaded_files:
        if uploaded_file.size > MAX_FILE_SIZE_BYTES:
            errors.append(f"'{uploaded_file.name}' exceeds {MAX_FILE_SIZE_MB}MB limit")
            continue

        if not uploaded_file.name.lower().endswith('.pdf'):
            errors.append(f"'{uploaded_file.name}' is not a PDF file")
            continue

        try:
            saved_name = save_uploaded_file(uploaded_file, DATA_DIR)
            saved_files.append(saved_name)
        except FileExistsError as e:
            errors.append(str(e))
        except ValueError as e:
            errors.append(str(e))
        except IOError as e:
            errors.append(f"Disk error saving '{uploaded_file.name}': {e}")
        except Exception as e:
            errors.append(f"Error processing '{uploaded_file.name}': {e}")

    return saved_files, errors


def handle_delete(filename):
    """Handle PDF deletion and trigger reindex."""
    try:
        delete_pdf(filename)
        st.session_state.needs_reindex = True
        return True
    except Exception as e:
        return str(e)


with st.sidebar:
    st.markdown("# 🩺 MediBot")
    st.markdown("---")

    st.markdown("**Model**")
    st.code("llama-3.1-8b-instant (Groq)", language=None)

    st.markdown("**Embeddings**")
    st.code("all-MiniLM-L6-v2", language=None)

    st.markdown("**Vector DB**")
    st.code("FAISS (local)", language=None)

    st.markdown("---")

    st.markdown("### 📄 Upload Documents")
    uploaded_files = st.file_uploader(
        "Upload PDF files",
        type=["pdf"],
        accept_multiple_files=True,
        label_visibility="collapsed",
        help="Upload one or more PDF files (max 50MB each)",
    )

    if uploaded_files:
        with st.spinner("Processing uploads..."):
            saved, errors = handle_upload(uploaded_files)

        if errors:
            for error in errors:
                st.error(error)

        if saved:
            st.session_state.needs_reindex = True
            st.session_state.loaded_docs = get_list_pdfs()
            st.toast(f"✅ {len(saved)} file(s) uploaded!", icon="📄")

    st.markdown("---")

    st.markdown("### 📚 Document Manager")
    pdf_list = get_list_pdfs()

    if not pdf_list:
        st.markdown(
            "<p style='color:#8b949e;font-size:0.8rem;'>No documents uploaded yet.</p>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown("<div class='doc-manager'>", unsafe_allow_html=True)
        for pdf_name in pdf_list:
            col1, col2 = st.columns([4, 1])
            with col1:
                st.markdown(f"<span class='doc-name'>{pdf_name}</span>", unsafe_allow_html=True)
            with col2:
                if st.button("🗑️", key=f"del_{pdf_name}", help=f"Delete {pdf_name}"):
                    error = handle_delete(pdf_name)
                    if error:
                        st.error(f"Delete failed: {error}")
                    else:
                        st.toast(f"🗑️ {pdf_name} deleted", icon="⚠️")
                    st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("---")

    if st.session_state.needs_reindex:
        st.markdown("""
        <div class="warning-banner">
            ⚠️ Documents changed — reindex required
        </div>
        """, unsafe_allow_html=True)

        if st.button("🔄 Re-index Documents", use_container_width=True):
            error = handle_reindex()
            if error:
                st.error(f"Reindex failed: {error}")
                if "No PDF" in error:
                    st.session_state.needs_reindex = False
            else:
                st.success("Re-index complete!")
            st.rerun()
    else:
        if not st.session_state.chain_loaded:
            if st.button("⚡ Load MediBot", use_container_width=True):
                with st.spinner("Loading vectorstore & LLM..."):
                    result = initialize_chain()
                    if result is not True:
                        st.error(result)
                    else:
                        st.success("MediBot is ready!")
                    st.rerun()
        else:
            st.markdown(
                '<div class="status-badge"><div class="status-dot"></div> MediBot Online</div>',
                unsafe_allow_html=True,
            )

    st.markdown("---")

    if st.button("🗑️ Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    st.markdown("---")
    st.markdown(
        "<p style='font-size:0.75rem; color:#8b949e;'>⚠️ MediBot answers only from the loaded medical documents. It is not a substitute for professional medical advice.</p>",
        unsafe_allow_html=True,
    )
    

st.markdown("""
<div class="medibot-header">
    <div class="medibot-logo">🩺</div>
    <div>
        <p class="medibot-title">MediBot</p>
        <p class="medibot-subtitle">AI Medical Assistant Powered by RAG + Groq</p>
    </div>
</div>
""", unsafe_allow_html=True)


def render_message(msg: dict):
    role = msg["role"]
    content = msg["content"]
    sources = msg.get("sources", [])

    avatar_class = "bot" if role == "assistant" else "user"
    bubble_class = "bot" if role == "assistant" else "user"
    avatar_icon = "🩺" if role == "assistant" else "👤"
    row_class = "" if role == "assistant" else "user"

    sources_html = ""
    if sources:
        items = ""
        seen = set()
        for doc in sources:
            page = doc.metadata.get("page")
            src = doc.metadata.get("source", "unknown")
            key = (src, page)
            if key not in seen:
                seen.add(key)
                page_str = f"page {int(page)+1}" if page is not None else "page unknown"
                items += f'<div class="src-item">📄 {os.path.basename(src)} — {page_str}</div>'
        sources_html = f"""
        <div class="sources-card">
            <div class="src-title">📚 Sources retrieved</div>
            {items}
        </div>"""

    html = f"""
    <div class="chat-row {row_class}">
        <div class="avatar {avatar_class}">{avatar_icon}</div>
        <div>
            <div class="bubble {bubble_class}">{content}</div>
            {sources_html}
        </div>
    </div>
    """
    st.html(html)


if not st.session_state.messages:
    pdf_list = get_list_pdfs()

    if not pdf_list:
        hint_text = "Upload medical PDF documents in the sidebar, then click 'Load MediBot' to get started."
    elif not st.session_state.chain_loaded:
        hint_text = f"{len(pdf_list)} document(s) available. Click 'Load MediBot' in the sidebar to start."
    else:
        hint_text = "Ask MediBot a question about your medical documents."

    st.markdown(f"""
    <div style="text-align:center; padding: 48px 0; color: #8b949e;">
        <div style="font-size:3rem; margin-bottom:12px;">💬</div>
        <div style="font-size:2rem; font-weight:600; color:#58a6ff;">Ask MediBot a question</div>
        <div style="font-size:1rem; margin-top:6px;">{hint_text}</div>
    </div>
    """, unsafe_allow_html=True)
else:
    for msg in st.session_state.messages:
        render_message(msg)

st.markdown("---")


def handle_submit():
    query = st.session_state.user_input.strip()
    if not query:
        return

    if st.session_state.needs_reindex:
        st.session_state.user_input = ""
        st.warning("⚠️ Please re-index your documents first using the button in the sidebar.")
        return

    if not st.session_state.chain_loaded or not st.session_state.rag_chain:
        st.session_state.user_input = ""
        st.warning("⚠️ Please click **⚡ Load MediBot** in the sidebar first.")
        return

    st.session_state.messages.append({"role": "user", "content": query, "sources": []})

    with st.spinner("🔍 Searching documents and generating answer..."):
        try:
            result = st.session_state.rag_chain.invoke({"query": query})
            answer = result["result"]
            sources = result.get("source_documents", [])
        except FileNotFoundError as e:
            answer = f"⚠️ Vectorstore not found. Please upload documents and click 'Load MediBot' in the sidebar.\n\nDetails: {e}"
            sources = []
        except EnvironmentError as e:
            answer = f"⚠️ API Key error. Please check your GROQ_API_KEY in .env file.\n\nDetails: {e}"
            sources = []
        except Exception as e:
            answer = f"⚠️ Error: {e}"
            sources = []

    st.session_state.messages.append({
        "role": "assistant",
        "content": answer,
        "sources": sources,
    })

    st.session_state.user_input = ""


col_input, col_btn = st.columns([5, 1])

with col_input:
    st.text_input(
        label="Ask a question",
        placeholder="Ask a medical question...",
        label_visibility="collapsed",
        key="user_input",
        on_change=handle_submit,
    )

with col_btn:
    st.button("Send ➤", use_container_width=True, on_click=handle_submit)