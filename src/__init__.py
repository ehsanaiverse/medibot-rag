"""
MediBot Package
A modular AI medical assistant using RAG + Groq

Modules:
  • config: Centralized configuration management
  • documents: Document loading and handling
  • embeddings: Embedding model management
  • llm: LLM initialization and management
  • vectorstore: FAISS vectorstore operations
  • rag: RAG pipeline and chain building
  • ui: Streamlit UI components
  • utils: Utility functions and helpers
"""

__version__ = "1.0.0"
__author__ = "MediBot Team"

from src.config import (
    PROJECT_ROOT,
    DATA_DIR,
    VECTORSTORE_DIR,
    validate_config,
)

__all__ = [
    "PROJECT_ROOT",
    "DATA_DIR",
    "VECTORSTORE_DIR",
    "validate_config",
]
