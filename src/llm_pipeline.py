"""
Phase 2 — Connect Memory with LLM
-----------------------------------
Steps:
  1. Load the FAISS vectorstore from disk
  2. Setup the Groq LLM (via LangChain)
  3. Build a Retrieval-Augmented Generation (RAG) chain
     - Semantic search on FAISS to find relevant chunks
     - Pass chunks + question to Groq LLM
     - Return grounded answer with sources
"""

import os
from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_groq import ChatGroq
from langchain.chains.retrieval_qa.base import RetrievalQA
from langchain.prompts import PromptTemplate

load_dotenv()

# ── Paths ─────────────────────────────────────────────────────────────────────
VECTORSTORE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "vectorstore")
)

# ── Config ────────────────────────────────────────────────────────────────────
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
GROQ_MODEL      = "llama-3.1-8b-instant"   # fast & free on Groq
TOP_K_RESULTS   = 3                  # how many chunks to retrieve per query


# ── Custom RAG Prompt ─────────────────────────────────────────────────────────
PROMPT_TEMPLATE = """
You are MediBot, a helpful and accurate medical assistant.
Use ONLY the context provided below to answer the question.
If the answer is not in the context, say "I don't have enough information to answer that."
Do NOT make up information.

Context:
{context}

Question:
{question}

Answer:
""".strip()


# ── Step 1: Load FAISS vectorstore ────────────────────────────────────────────
def load_vectorstore(vectorstore_dir: str, embedding_model: str):
    """Load the persisted FAISS index from disk."""
    print(f"\n📂 Loading vectorstore from: {vectorstore_dir}")

    if not os.path.exists(vectorstore_dir):
        raise FileNotFoundError(
            f"Vectorstore not found at '{vectorstore_dir}'.\n"
            "Run Phase 1 first:  python -m src.create_vectorstore"
        )

    try:
        embeddings = HuggingFaceEmbeddings(
            model_name=embedding_model,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        vectorstore = FAISS.load_local(
            vectorstore_dir,
            embeddings,
            allow_dangerous_deserialization=True,
        )
        print("   ✅ Vectorstore loaded.")
        return vectorstore
    except Exception as e:
        raise RuntimeError(f"Failed to load vectorstore: {e}")


# ── Step 2: Setup Groq LLM ────────────────────────────────────────────────────
def load_llm():
    """Initialise the Groq-hosted LLM via LangChain."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "GROQ_API_KEY not found. Add it to your .env file."
        )

    print(f"\n🤖 Loading Groq LLM: {GROQ_MODEL}")
    llm = ChatGroq(
        model=GROQ_MODEL,
        temperature=0.2,          # low temp = factual, consistent answers
        max_tokens=512,
        groq_api_key=api_key,
    )
    print("   ✅ Groq LLM ready.")
    return llm


# ── Step 3: Build the RAG chain ───────────────────────────────────────────────
def build_rag_chain(vectorstore, llm):
    """
    Wire together:
      FAISS retriever  →  custom prompt  →  Groq LLM
    Returns a RetrievalQA chain.
    """
    print("\n🔗 Building RAG chain...")

    retriever = vectorstore.as_retriever(
        search_type="similarity",
        search_kwargs={"k": TOP_K_RESULTS},
    )

    prompt = PromptTemplate(
        template=PROMPT_TEMPLATE,
        input_variables=["context", "question"],
    )

    rag_chain = RetrievalQA.from_chain_type(
        llm=llm,
        chain_type="stuff",               # stuff = concat all chunks into one prompt
        retriever=retriever,
        return_source_documents=True,     # lets us show the user which pages were used
        chain_type_kwargs={"prompt": prompt},
    )

    print("   ✅ RAG chain ready.")
    return rag_chain


# ── Public helper — called by app.py ─────────────────────────────────────────
def get_rag_chain():
    """Single entry point used by the Streamlit app."""
    try:
        vectorstore = load_vectorstore(VECTORSTORE_DIR, EMBEDDING_MODEL)
    except FileNotFoundError as e:
        raise FileNotFoundError(
            f"Vectorstore not found. Please run Phase 1 first:\n"
            f"  python -m src.create_vectorstore\n\nDetails: {e}"
        )

    try:
        llm = load_llm()
    except EnvironmentError as e:
        raise EnvironmentError(
            f"Failed to initialize LLM. Check your GROQ_API_KEY in .env file.\n\nDetails: {e}"
        )

    try:
        chain = build_rag_chain(vectorstore, llm)
    except Exception as e:
        raise RuntimeError(f"Failed to build RAG chain: {e}")

    return chain


# ── Quick CLI test ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    chain = get_rag_chain()

    print("\n" + "═" * 55)
    print("  MediBot — Phase 2 test (type 'exit' to quit)")
    print("═" * 55)

    while True:
        query = input("\nYour question: ").strip()
        if query.lower() in ("exit", "quit", "q"):
            print("Goodbye!")
            break
        if not query:
            continue

        result   = chain.invoke({"query": query})
        answer   = result["result"]
        sources  = result["source_documents"]

        print(f"\n💬 MediBot: {answer}")

        if sources:
            print("\n📄 Sources used:")
            seen = set()
            for doc in sources:
                page = doc.metadata.get("page")
                src  = doc.metadata.get("source", "unknown")
                key  = (src, page)
                if key not in seen:
                    seen.add(key)
                    page_display = f"page {page + 1}" if page is not None else "page unknown"
                    print(f"   • {os.path.basename(src)}  —  {page_display}")