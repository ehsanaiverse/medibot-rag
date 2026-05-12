"""
Phase 3 — Streamlit Chatbot UI
--------------------------------
Features:
  • Persistent conversation history in session state
  • Streaming-style "thinking" spinner while Groq responds
  • Source documents panel (which PDF pages were used)
  • Sidebar with model info, clear-chat button
  • Clean medical-themed dark UI via custom CSS
"""

import os
import streamlit as st
from src.llm_pipeline import get_rag_chain

# ── Page config (must be first Streamlit call) ────────────────────────────────
st.set_page_config(
    page_title="MediBot",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded",
)



# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600&family=DM+Mono:wght@400;500&display=swap');

/* ── Global reset ── */
html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
}

/* ── Background ── */
.stApp {
    background: #0d1117;
    color: #e6edf3;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background: #161b22;
    border-right: 1px solid #21262d;
}
[data-testid="stSidebar"] * {
    color: #e6edf3 !important;
}

/* ── Header ── */
.medibot-header {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 28px 0 18px 0;
    border-bottom: 1px solid #21262d;
    margin-bottom: 24px;
}
.medibot-logo {
    font-size: 2.6rem;
    line-height: 1;
}
.medibot-title {
    font-size: 1.9rem;
    font-weight: 600;
    letter-spacing: -0.5px;
    color: #58a6ff;
    margin: 0;
}
.medibot-subtitle {
    font-size: 0.82rem;
    color: #8b949e;
    margin: 2px 0 0 0;
    font-weight: 300;
}

/* ── Chat bubbles ── */
.chat-row {
    display: flex;
    margin-bottom: 18px;
    align-items: flex-start;
    gap: 12px;
}
.chat-row.user { flex-direction: row-reverse; }

.avatar {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1rem;
    flex-shrink: 0;
    margin-top: 2px;
}
.avatar.bot  { background: #1f6feb; }
.avatar.user { background: #238636; }

.bubble {
    max-width: 74%;
    padding: 13px 16px;
    border-radius: 12px;
    font-size: 0.92rem;
    line-height: 1.65;
}
.bubble.bot {
    background: #161b22;
    border: 1px solid #21262d;
    border-top-left-radius: 3px;
    color: #e6edf3;
}
.bubble.user {
    background: #1f4068;
    border: 1px solid #2d5a9e;
    border-top-right-radius: 3px;
    color: #e6edf3;
}

/* ── Sources card ── */
.sources-card {
    background: #0d1f0d;
    border: 1px solid #238636;
    border-radius: 8px;
    padding: 10px 14px;
    margin-top: 10px;
    font-size: 0.8rem;
    color: #3fb950;
    font-family: 'DM Mono', monospace;
}
.sources-card .src-title {
    font-weight: 500;
    margin-bottom: 5px;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #238636;
}
.sources-card .src-item {
    padding: 2px 0;
}

/* ── Input area ── */
.stTextInput > div > div > input {
    background: #161b22 !important;
    border: 1px solid #30363d !important;
    border-radius: 8px !important;
    color: #e6edf3 !important;
    font-family: 'DM Sans', sans-serif !important;
    font-size: 0.92rem !important;
    padding: 12px 16px !important;
}
.stTextInput > div > div > input:focus {
    border-color: #58a6ff !important;
    box-shadow: 0 0 0 3px rgba(88,166,255,0.15) !important;
}

/* ── Buttons ── */
.stButton > button {
    background: #21262d !important;
    color: #e6edf3 !important;
    border: 1px solid #30363d !important;
    border-radius: 8px !important;
    font-family: 'DM Sans', sans-serif !important;
    font-size: 0.85rem !important;
    transition: all 0.15s ease !important;
}
.stButton > button:hover {
    background: #30363d !important;
    border-color: #58a6ff !important;
}

/* ── Send button ── */
.send-btn > button {
    background: #1f6feb !important;
    border-color: #1f6feb !important;
    color: white !important;
    font-weight: 500 !important;
}
.send-btn > button:hover {
    background: #388bfd !important;
    border-color: #388bfd !important;
}

/* ── Divider ── */
hr { border-color: #21262d !important; }

/* ── Scrollable chat container ── */
.chat-container {
    max-height: 62vh;
    overflow-y: auto;
    padding-right: 6px;
    scroll-behavior: smooth;
}

/* ── Spinner override ── */
.stSpinner > div { border-top-color: #58a6ff !important; }

/* ── Status badge ── */
.status-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: #0d1f0d;
    border: 1px solid #238636;
    border-radius: 20px;
    padding: 3px 10px;
    font-size: 0.75rem;
    color: #3fb950;
    margin-bottom: 12px;
}
.status-dot {
    width: 7px; height: 7px;
    background: #3fb950;
    border-radius: 50%;
    animation: pulse 2s infinite;
}
@keyframes pulse {
    0%, 100% { opacity: 1; }
    50%       { opacity: 0.4; }
}

/* Hide streamlit branding */
#MainMenu, footer, header { visibility: hidden; }
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────────────────
if "messages" not in st.session_state:
    st.session_state.messages = []          # list of {role, content, sources}

if "rag_chain" not in st.session_state:
    st.session_state.rag_chain = None

if "chain_loaded" not in st.session_state:
    st.session_state.chain_loaded = False

if "last_processed_input" not in st.session_state:
    st.session_state.last_processed_input = ""

if "user_input" not in st.session_state:
    st.session_state.user_input = ""


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🩺 MediBot")
    st.markdown("---")

    st.markdown("**Model**")
    st.code("llama3-8b-8192 (Groq)", language=None)

    st.markdown("**Embeddings**")
    st.code("all-MiniLM-L6-v2", language=None)

    st.markdown("**Vector DB**")
    st.code("FAISS (local)", language=None)

    st.markdown("---")

    # Load chain button
    if not st.session_state.chain_loaded:
        if st.button("⚡ Load MediBot", use_container_width=True):
            with st.spinner("Loading vectorstore & LLM..."):
                try:
                    st.session_state.rag_chain    = get_rag_chain()
                    st.session_state.chain_loaded = True
                    st.success("MediBot is ready!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")
    else:
        st.markdown('<div class="status-badge"><div class="status-dot"></div> MediBot Online</div>', unsafe_allow_html=True)

    st.markdown("---")

    if st.button("🗑️ Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    st.markdown("---")
    st.markdown(
        "<p style='font-size:0.75rem; color:#8b949e;'>⚠️ MediBot answers only from the loaded medical documents. It is not a substitute for professional medical advice.</p>",
        unsafe_allow_html=True,
    )


# ── Main layout ───────────────────────────────────────────────────────────────
st.markdown("""
<div class="medibot-header">
    <div class="medibot-logo">🩺</div>
    <div>
        <p class="medibot-title">MediBot</p>
        <p class="medibot-subtitle">AI Medical Assistant — powered by RAG + Groq</p>
    </div>
</div>
""", unsafe_allow_html=True)

# ── Helper: render a single message ──────────────────────────────────────────
def render_message(msg: dict):
    role    = msg["role"]
    content = msg["content"]
    sources = msg.get("sources", [])

    avatar_class  = "bot"  if role == "assistant" else "user"
    bubble_class  = "bot"  if role == "assistant" else "user"
    avatar_icon   = "🩺"   if role == "assistant" else "👤"
    row_class     = ""     if role == "assistant" else "user"

    # Build source HTML
    sources_html = ""
    if sources:
        items = ""
        seen  = set()
        for doc in sources:
            page = doc.metadata.get("page")
            src  = doc.metadata.get("source", "unknown")
            key  = (src, page)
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


# ── Chat history ──────────────────────────────────────────────────────────────
if not st.session_state.messages:
    st.markdown("""
    <div style="text-align:center; padding: 48px 0; color: #8b949e;">
        <div style="font-size:2.8rem; margin-bottom:12px;">💬</div>
        <div style="font-size:1rem; font-weight:500; color:#58a6ff;">Ask MediBot a question</div>
        <div style="font-size:0.82rem; margin-top:6px;">Load MediBot from the sidebar, then start asking questions about your medical documents.</div>
    </div>
    """, unsafe_allow_html=True)
else:
    for msg in st.session_state.messages:
        render_message(msg)

st.markdown("---")


# ── Callback function to handle submission ────────────────────────────────────
def handle_submit():
    query = st.session_state.user_input.strip()
    if not query:
        return

    if not st.session_state.chain_loaded:
        st.session_state.user_input = ""
        st.warning("⚠️ Please click **⚡ Load MediBot** in the sidebar first.")
        return

    st.session_state.messages.append({"role": "user", "content": query, "sources": []})

    with st.spinner("🔍 Searching documents and generating answer..."):
        try:
            result  = st.session_state.rag_chain.invoke({"query": query})
            answer  = result["result"]
            sources = result.get("source_documents", [])
        except FileNotFoundError as e:
            answer  = f"⚠️ Vectorstore not found. Please run Phase 1 first: python -m src.create_vectorstore\n\nDetails: {e}"
            sources = []
        except EnvironmentError as e:
            answer  = f"⚠️ API Key error. Please check your GROQ_API_KEY in .env file.\n\nDetails: {e}"
            sources = []
        except Exception as e:
            answer  = f"⚠️ Error: {e}"
            sources = []

    st.session_state.messages.append({
        "role":    "assistant",
        "content": answer,
        "sources": sources,
    })

    st.session_state.user_input = ""


# ── Input row ─────────────────────────────────────────────────────────────────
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