# MediBot - AI Medical Assistant with RAG

A production-ready medical chatbot powered by Retrieval-Augmented Generation (RAG), Groq LLM, FAISS vectorstore, and Streamlit. Built with a clean, modular architecture.

## Quick Start

### Prerequisites
- Python 3.9+
- Groq API key (get one at https://console.groq.com)
- Medical PDF documents

### Installation

```bash
# Clone repository
git clone <repo-url>
cd medibot

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set up environment
cp .env.example .env
# Edit .env and add your GROQ_API_KEY
```

### Running MediBot

```bash
# Phase 1: Create vectorstore from PDFs in data/ folder
python -m src.create_vectorstore

# Phase 2: Test RAG pipeline (optional)
python -m src.llm_pipeline

# Phase 3: Run Streamlit UI
streamlit run app.py
```

## Architecture Overview

MediBot uses a clean, modular architecture with separation of concerns:

### Core Modules

| Module | Purpose |
|--------|---------|
| `config.py` | Centralized configuration management |
| `documents.py` | PDF loading and document handling |
| `embeddings.py` | Embedding model (HuggingFace) |
| `llm.py` | LLM initialization (Groq) |
| `vectorstore.py` | FAISS vectorstore operations |
| `rag.py` | RAG pipeline and chain building |
| `ui.py` | Streamlit UI components |
| `utils.py` | Helper utilities |

### Key Design Patterns

- **Singleton Pattern** - Efficient resource management for embeddings, LLM, and vectorstore
- **Factory Pattern** - Convenient access to singleton components
- **Builder Pattern** - RAG chain construction
- **Manager Pattern** - Centralized component management

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed documentation.

## Features

✨ **AI-Powered Medical Q&A**
- Answers questions based on uploaded medical documents
- Shows source documents used for each answer
- Maintains conversation history

🔒 **Privacy & Security**
- Runs locally with FAISS vectorstore
- No document data stored externally
- API calls only through Groq

🎨 **Beautiful UI**
- Medical-themed dark mode
- Real-time streaming responses
- Clean, intuitive interface

⚡ **Fast & Efficient**
- Lightweight embedding model (all-MiniLM-L6-v2)
- Fast semantic search with FAISS
- Optimized chunking strategy

## Project Structure

```
medibot/
├── app_new.py                      # Main Streamlit app
├── ARCHITECTURE.md                 # Detailed architecture docs
├── requirements.txt                # Dependencies
├── .env                            # Environment variables
├── data/                           # Input medical PDFs
├── vectorstore/                    # FAISS index (created in Phase 1)
├── src/
│   ├── __init__.py
│   ├── config.py                  # Configuration
│   ├── documents.py               # Document loading
│   ├── embeddings.py              # Embeddings
│   ├── llm.py                     # LLM setup
│   ├── vectorstore.py             # Vectorstore
│   ├── rag.py                     # RAG pipeline
│   ├── ui.py                      # UI components
│   ├── utils.py                   # Utilities
│   └── scripts/
│       ├── create_vectorstore.py  # Phase 1
│       └── test_rag.py            # Phase 2
└── tests/
    └── test_rag.py                # Tests
```

## Usage Examples

### Streamlit UI

```bash
streamlit run app.py
```

1. Click "⚡ Load MediBot" in sidebar
2. Ask your medical question
3. View answer with source documents

### Command Line

```bash
python -m src.scripts.test_rag
```

Interactive CLI for testing RAG pipeline.

### Programmatic

```python
from src.rag import get_rag_pipeline

pipeline = get_rag_pipeline()
pipeline.initialize()
answer, sources = pipeline.query("What is diabetes?")
print(answer)
```

## Configuration

All settings in `src/config.py`:

```python
# Model settings
GROQ_MODEL = "llama-3.1-8b-instant"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# RAG settings
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K_RESULTS = 3

# LLM settings
LLM_TEMPERATURE = 0.2
LLM_MAX_TOKENS = 512
```

Environment variables:
- `GROQ_API_KEY` - Your Groq API key (required)

## Adding Medical Documents

1. Place PDF files in `data/` folder
2. Run Phase 1 to create vectorstore:
   ```bash
   python -m src.create_vectorstore
   ```
3. Run Streamlit app to start querying

## Extending MediBot

The modular architecture makes it easy to extend:

- **Custom embeddings** - Change `EMBEDDING_MODEL` in config
- **Different LLM** - Replace LLMManager implementation
- **Custom UI** - Add components to `ui.py`
- **Additional data sources** - Extend DocumentLoader
- **Custom prompts** - Modify `RAG_PROMPT_TEMPLATE` in config

## Performance

- **Embedding**: ~100ms per query
- **Search**: ~50ms for FAISS retrieval
- **LLM Response**: ~2-5s depending on Groq load
- **Total**: ~3-7s per query

## Disclaimer

⚠️ MediBot provides information from medical documents only. It is NOT a substitute for professional medical advice. Always consult qualified healthcare professionals for medical decisions.

## Technologies

- **LLM**: Groq (llama-3.1-8b-instant)
- **Embeddings**: HuggingFace (all-MiniLM-L6-v2)
- **Vector DB**: FAISS
- **RAG Framework**: LangChain
- **UI**: Streamlit
- **PDF Processing**: PyPDF

## License

[Your License]

## Support

For issues, questions, or contributions, please visit the project repository.
