"""
Phase 1 — Setup Memory for LLM (Vector Database)
-------------------------------------------------
Steps:
  1. Load raw PDF(s) from the data/ folder
  2. Split text into chunks
  3. Create vector embeddings (HuggingFace sentence-transformers)
  4. Store embeddings in a FAISS index
"""

import os
from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader, DirectoryLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

load_dotenv()

# ── Paths ────────────────────────────────────────────────────────────────────
DATA_DIR        = os.path.join(os.path.dirname(__file__), "..", "data")
VECTORSTORE_DIR = os.path.join(os.path.dirname(__file__), "..", "vectorstore")
VECTORSTORE_DIR = os.path.abspath(VECTORSTORE_DIR)

# ── Config ───────────────────────────────────────────────────────────────────
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"  # fast & lightweight
CHUNK_SIZE      = 500    # characters per chunk
CHUNK_OVERLAP   = 50     # overlap between consecutive chunks


# ── Step 1: Load PDFs ────────────────────────────────────────────────────────
def load_pdf_documents(data_dir: str):
    """Load all PDFs from the given directory."""
    print(f"\n📂 Loading PDFs from: {data_dir}")
    loader = DirectoryLoader(
        data_dir,
        glob="*.pdf",
        loader_cls=PyPDFLoader,
    )
    documents = loader.load()
    print(f"   ✅ Loaded {len(documents)} page(s) from PDF(s).")
    return documents


# ── Step 2: Chunk the text ───────────────────────────────────────────────────
def create_chunks(documents):
    """Split documents into smaller overlapping chunks."""
    print(f"\n✂️  Splitting into chunks (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})...")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(documents)
    print(f"   ✅ Created {len(chunks)} chunks.")
    return chunks


# ── Step 3: Create embeddings ────────────────────────────────────────────────
def get_embedding_model(model_name: str):
    """Load the HuggingFace embedding model."""
    print(f"\n🧠 Loading embedding model: {model_name}")
    embeddings = HuggingFaceEmbeddings(
        model_name=model_name,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )
    print("   ✅ Embedding model loaded.")
    return embeddings


# ── Step 4: Store in FAISS ───────────────────────────────────────────────────
def build_and_save_vectorstore(chunks, embeddings, save_dir: str):
    """Embed chunks and persist the FAISS index to disk."""
    print(f"\n📦 Building FAISS vectorstore...")
    vectorstore = FAISS.from_documents(chunks, embeddings)

    os.makedirs(save_dir, exist_ok=True)
    vectorstore.save_local(save_dir)
    print(f"   ✅ Vectorstore saved to: {save_dir}")
    return vectorstore


# ── Main ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # 1. Load
    documents = load_pdf_documents(DATA_DIR)
    if not documents:
        raise FileNotFoundError(
            f"No PDF files found in '{DATA_DIR}'. "
            "Please add at least one medical PDF to the data/ folder."
        )

    # 2. Chunk
    chunks = create_chunks(documents)

    # 3. Embed
    embeddings = get_embedding_model(EMBEDDING_MODEL)

    # 4. Store
    build_and_save_vectorstore(chunks, embeddings, VECTORSTORE_DIR)

    print("\n🎉 Phase 1 complete! Vectorstore is ready for Phase 2.\n")