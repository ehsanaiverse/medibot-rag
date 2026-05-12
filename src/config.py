"""
Centralized configuration management for MediBot
"""

import os
from pathlib import Path

# ── Project Paths ──────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent.parent.resolve()
DATA_DIR = PROJECT_ROOT / "data"
VECTORSTORE_DIR = PROJECT_ROOT / "vectorstore"

# Ensure directories exist
DATA_DIR.mkdir(exist_ok=True)
VECTORSTORE_DIR.mkdir(exist_ok=True)


# ── Model Configuration ────────────────────────────────────────────────────
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
GROQ_MODEL = "llama-3.1-8b-instant"
TOP_K_RESULTS = 3


# ── Validation ─────────────────────────────────────────────────────────────
def validate_config():
    """Validate that all required configuration is present."""
    errors = []

    if not os.getenv("GROQ_API_KEY"):
        errors.append("GROQ_API_KEY is not set in .env file")

    if not DATA_DIR.exists():
        errors.append(f"DATA_DIR does not exist: {DATA_DIR}")

    if not VECTORSTORE_DIR.exists():
        errors.append(f"VECTORSTORE_DIR does not exist: {VECTORSTORE_DIR}")

    if errors:
        raise ValueError("Configuration validation failed:\n" + "\n".join(errors))

    return True
