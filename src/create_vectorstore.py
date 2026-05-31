"""
Phase 1 — Setup Memory for LLM (Vector Database)
-------------------------------------------------
Steps:
  1. Load raw PDF(s) from the data/ folder
  2. Split text into chunks
  3. Create vector embeddings (HuggingFace sentence-transformers)
  4. Store embeddings in a FAISS index
  5. Public rebuild_vectorstore() function for re-indexing
"""

import os
import re
import shutil
import tempfile
from pathlib import Path
from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader, DirectoryLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

load_dotenv()

PROJECT_ROOT = Path(__file__).parent.parent.resolve()
DATA_DIR = PROJECT_ROOT / "data"
VECTORSTORE_DIR = PROJECT_ROOT / "vectorstore"

DATA_DIR.mkdir(exist_ok=True)
VECTORSTORE_DIR.mkdir(exist_ok=True)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50


def sanitize_filename(filename: str) -> str:
    """Sanitize filename to prevent path traversal and invalid characters."""
    name, ext = os.path.splitext(filename)
    name = re.sub(r'[^\w\-]', '', name)
    name = name.replace(' ', '_')
    name = name[:200]
    if not name:
        name = "unnamed"
    return name + ext.lower()


def is_valid_pdf(file_path: str) -> bool:
    """Validate that a file is a readable PDF."""
    try:
        loader = PyPDFLoader(file_path)
        pages = loader.load()
        return len(pages) > 0
    except Exception:
        return False


def load_pdf_documents(data_dir: str):
    """Load all PDFs from the given directory, skipping corrupt files."""
    print(f"\n📂 Loading PDFs from: {data_dir}")
    loader = DirectoryLoader(
        data_dir,
        glob="*.pdf",
        loader_cls=PyPDFLoader,
    )
    documents = loader.load()
    print(f"   ✅ Loaded {len(documents)} page(s) from PDF(s).")
    return documents


def load_pdf_documents_safe(data_dir: str):
    """Load PDFs one by one, skipping corrupt files and logging warnings."""
    pdf_files = list(Path(data_dir).glob("*.pdf"))
    documents = []
    skipped = []

    for pdf_file in pdf_files:
        try:
            loader = PyPDFLoader(str(pdf_file))
            pages = loader.load()
            if pages:
                documents.extend(pages)
                print(f"   ✓ Loaded: {pdf_file.name} ({len(pages)} pages)")
            else:
                skipped.append(pdf_file.name)
                print(f"   ⚠ Skipped (empty): {pdf_file.name}")
        except Exception as e:
            skipped.append(pdf_file.name)
            print(f"   ⚠ Skipped (corrupt): {pdf_file.name} — {e}")

    if skipped:
        print(f"   ⚠️ Warning: {len(skipped)} PDF(s) could not be loaded: {', '.join(skipped)}")

    print(f"   ✅ Successfully loaded {len(documents)} pages from {len(pdf_files) - len(skipped)} PDF(s)")
    return documents


def create_chunks(documents):
    """Split documents into smaller overlapping chunks."""
    if not documents:
        return []
    print(f"\n✂️  Splitting into chunks (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})...")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(documents)
    print(f"   ✅ Created {len(chunks)} chunks.")
    return chunks


def get_embedding_model(model_name: str = EMBEDDING_MODEL):
    """Load the HuggingFace embedding model."""
    print(f"\n🧠 Loading embedding model: {model_name}")
    embeddings = HuggingFaceEmbeddings(
        model_name=model_name,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )
    print("   ✅ Embedding model loaded.")
    return embeddings


def build_and_save_vectorstore(chunks, embeddings, save_dir: str):
    """Embed chunks and persist the FAISS index to disk."""
    if not chunks:
        raise ValueError("No document chunks to index. Cannot build vectorstore.")

    print(f"\n📦 Building FAISS vectorstore...")
    vectorstore = FAISS.from_documents(chunks, embeddings)

    os.makedirs(save_dir, exist_ok=True)
    vectorstore.save_local(save_dir)
    print(f"   ✅ Vectorstore saved to: {save_dir}")
    return vectorstore


def get_list_pdfs() -> list:
    """Return list of PDF filenames currently in data/ directory."""
    if not DATA_DIR.exists():
        return []
    return [f.name for f in DATA_DIR.glob("*.pdf")]


def save_uploaded_file(uploaded_file, data_dir: Path) -> str:
    """Save an uploaded file to data directory with sanitized name. Returns saved filename."""
    original_name = uploaded_file.name
    sanitized_name = sanitize_filename(original_name)

    existing_files = get_list_pdfs()
    if sanitized_name in existing_files:
        raise FileExistsError(f"File '{sanitized_name}' already exists in data/")

    target_path = data_dir / sanitized_name

    try:
        with open(target_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
    except Exception as e:
        raise IOError(f"Failed to save file to disk: {e}")

    if not is_valid_pdf(str(target_path)):
        target_path.unlink(missing_ok=True)
        raise ValueError(f"Uploaded file '{original_name}' is not a valid readable PDF")

    return sanitized_name


def delete_pdf(filename: str) -> bool:
    """Delete a PDF from the data directory. Returns True if successful."""
    file_path = DATA_DIR / filename
    if file_path.exists():
        try:
            file_path.unlink()
            return True
        except Exception as e:
            raise IOError(f"Failed to delete file: {e}")
    return False


def rebuild_vectorstore() -> FAISS:
    """
    Public function to rebuild the vectorstore from all PDFs in data/.
    Builds to a temp directory first, then swaps to prevent corruption.
    Returns the new FAISS vectorstore instance.

    Raises:
        FileNotFoundError: If no PDFs exist in data/
        ValueError: If no valid chunks can be created
        RuntimeError: If embedding fails
    """
    pdf_files = get_list_pdfs()
    if not pdf_files:
        raise FileNotFoundError(
            f"No PDF files found in '{DATA_DIR}'. "
            "Please upload at least one medical PDF to the data/ folder."
        )

    documents = load_pdf_documents_safe(str(DATA_DIR))
    if not documents:
        raise ValueError(
            "No readable PDF documents found. All PDFs in data/ are corrupt or empty."
        )

    chunks = create_chunks(documents)
    if not chunks:
        raise ValueError("Failed to create text chunks from documents.")

    try:
        embeddings = get_embedding_model(EMBEDDING_MODEL)
    except Exception as e:
        raise RuntimeError(f"Failed to load embedding model: {e}")

    temp_dir = tempfile.mkdtemp(prefix="medibot_vectorstore_")
    try:
        vectorstore = build_and_save_vectorstore(chunks, embeddings, temp_dir)
    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise RuntimeError(f"Failed to build vectorstore: {e}")

    if VECTORSTORE_DIR.exists():
        shutil.rmtree(VECTORSTORE_DIR, ignore_errors=True)
    shutil.move(temp_dir, VECTORSTORE_DIR)

    print(f"\n🎉 Vectorstore rebuilt successfully with {len(documents)} documents!")
    return FAISS.load_local(
        str(VECTORSTORE_DIR),
        embeddings,
        allow_dangerous_deserialization=True,
    )


if __name__ == "__main__":
    try:
        vectorstore = rebuild_vectorstore()
        print("\n✅ Phase 1 complete! Vectorstore is ready for Phase 2.\n")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        raise