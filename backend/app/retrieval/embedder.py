"""Embedding generation using Ollama's embedding endpoint.

Uses the configured EMBEDDING_MODEL (default: nomic-embed-text).
Stores embeddings as raw numpy float32 bytes in the database.

Note: qwen2.5-coder:7b does NOT support the /api/embeddings endpoint;
we use a separate dedicated embedding model (nomic-embed-text or similar).
"""
from __future__ import annotations

import hashlib
import logging
import struct
from typing import Optional

import httpx
import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)

def _embed_url() -> str:
    return f"{settings.ollama_base_url.rstrip('/')}/api/embeddings"


def is_embedding_model_available(model: Optional[str] = None) -> bool:
    """Check whether the configured embedding model is installed in Ollama."""
    target = model or settings.embedding_model
    tags_url = f"{settings.ollama_base_url.rstrip('/')}/api/tags"
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(tags_url)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            prefix = target.split(":")[0]
            return any(m == target or m.startswith(prefix) for m in models)
    except Exception:
        return False


def encode_embedding(vector: list[float]) -> bytes:
    """Serialize a float list to bytes (little-endian float32)."""
    arr = np.array(vector, dtype=np.float32)
    return arr.tobytes()


def decode_embedding(blob: bytes) -> np.ndarray:
    """Deserialize bytes back to a numpy float32 array."""
    return np.frombuffer(blob, dtype=np.float32)


def embed_text(text: str, model: Optional[str] = None) -> Optional[list[float]]:
    """
    Generate an embedding for text using Ollama's embedding API.

    Returns None if the embedding model is unavailable.
    Does NOT use the generation model for embeddings.
    """
    model = model or settings.embedding_model
    url = _embed_url()
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                url,
                json={"model": model, "prompt": text},
            )
            response.raise_for_status()
            data = response.json()
            embedding = data.get("embedding")
            if embedding is None:
                logger.warning("Ollama embeddings response missing 'embedding' field")
                return None
            return embedding
    except httpx.ConnectError:
        logger.warning("Ollama embedding service unavailable at %s", url)
        return None
    except httpx.HTTPStatusError as exc:
        logger.warning("Ollama embedding HTTP error %d: %s", exc.response.status_code, exc.response.text[:200])
        return None
    except Exception as exc:
        logger.error("Embedding generation failed: %s", exc)
        return None


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two vectors."""
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def batch_embed(texts: list[str], model: Optional[str] = None) -> list[Optional[list[float]]]:
    """Embed a batch of texts, returning None for failed embeddings."""
    return [embed_text(t, model) for t in texts]
