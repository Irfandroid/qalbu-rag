"""Harness RAG personal memakai OpenCode (OpenAI-compatible) dan memori profil Irfan."""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOCAL_ENV = BASE_DIR / ".env"
ROOT_ENV = BASE_DIR.parent / ".env"

DEFAULT_BASE_URL = "https://opencode.ai/inference"
DEFAULT_MODEL = "deepseek-v4.1-flash"
DEFAULT_EMBEDDING_MODEL = "qwen3-embedding-8b"
DEFAULT_DIMENSIONS = 768
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
TOP_K = 3

SYSTEM_PROMPT = """Kamu adalah asisten pribadi Irfan. Gunakan konteks memori berikut.
JANGAN berikan saran generik/klise. Jika konteks kurang, minta klarifikasi.
Gaya: santai, profesional, langsung ke inti, actionable."""


def _load_env() -> None:
    # Pakai .env lokal kalau ada; kalau tidak, pinjam .env root project Qalbu.
    env_path = LOCAL_ENV if LOCAL_ENV.exists() else ROOT_ENV
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)


def _split_text(text: str) -> list[str]:
    """Pecah teks per 500 karakter dengan overlap 50, mengikuti batas kata bila bisa."""
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + CHUNK_SIZE)
        if end < len(text):
            space = text.rfind(" ", start, end)
            if space > start:
                end = space
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return [chunk for chunk in chunks if chunk]


class QalbuRAG:
    """Retriever cosine sederhana + chat OpenCode; semua panggilan lewat HTTP."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        _load_env()
        api_key = os.getenv("OPENCODE_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENCODE_API_KEY belum diset. Isi di personal_harness/.env "
                "atau .env root Qalbu."
            )
        self._api_key = api_key
        self._base_url = os.getenv("OPENCODE_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        self._model = os.getenv("OPENCODE_MODEL", DEFAULT_MODEL)
        self._embedding_model = os.getenv(
            "OPENCODE_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
        )
        self._dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", DEFAULT_DIMENSIONS))
        self._reasoning_effort = os.getenv("OPENCODE_REASONING_EFFORT") or None

        chunks = self._load_chunks(data_dir)
        if not chunks:
            raise RuntimeError(f"Tidak ada file .txt berisi teks di {data_dir}")
        self._chunks = chunks
        self._vectors = np.asarray(self._embed(chunks), dtype=np.float32)

    @staticmethod
    def _load_chunks(data_dir: Path) -> list[str]:
        if not data_dir.exists():
            raise RuntimeError(f"Folder data tidak ditemukan: {data_dir}")
        chunks: list[str] = []
        for path in sorted(data_dir.glob("**/*.txt")):
            chunks.extend(_split_text(path.read_text(encoding="utf-8")))
        return chunks

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": "qalbu/0.1",
            "x-opencode-session": "ses_qalbu",
        }

    def _post(self, path: str, payload: dict) -> dict:
        last_error: Exception | None = None
        with httpx.Client(timeout=120) as client:
            for attempt in range(3):
                try:
                    response = client.post(
                        f"{self._base_url}{path}",
                        headers=self._headers(),
                        json=payload,
                    )
                    response.raise_for_status()
                    return response.json()
                except httpx.HTTPError as exc:
                    last_error = exc
                    if attempt < 2:
                        time.sleep(2**attempt)
        raise RuntimeError(f"OpenCode request gagal: {last_error}") from last_error

    def _embed(self, texts: list[str]) -> list[list[float]]:
        body = self._post(
            "/openai/v1/embeddings",
            {
                "model": self._embedding_model,
                "input": texts,
                "dimensions": self._dimensions,
            },
        )
        rows = sorted(body["data"], key=lambda row: row["index"])
        return [row["embedding"] for row in rows]

    def _retrieve(self, question: str) -> str:
        query_vector = np.asarray(self._embed([question])[0], dtype=np.float32)
        norms = np.linalg.norm(self._vectors, axis=1) * np.linalg.norm(query_vector)
        scores = np.divide(
            self._vectors @ query_vector,
            norms,
            out=np.zeros(len(self._chunks), dtype=np.float32),
            where=norms > 0,
        )
        top_indices = np.argsort(scores)[::-1][:TOP_K]
        return "\n\n".join(self._chunks[index] for index in top_indices)

    def ask(self, question: str) -> str:
        """Jawab satu pertanyaan dengan konteks memori hasil retrieval."""
        question = question.strip()
        if not question:
            raise ValueError("Pertanyaan tidak boleh kosong.")
        try:
            context = self._retrieve(question)
            payload: dict = {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": f"Konteks:\n{context}\n\nPertanyaan:\n{question}",
                    },
                ],
                "temperature": 0.3,
                "max_tokens": 800,
            }
            if self._reasoning_effort:
                payload["reasoning_effort"] = self._reasoning_effort
            body = self._post("/openai/v1/chat/completions", payload)
            content = body["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("OpenCode mengembalikan jawaban kosong.")
            return content.strip()
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Gagal membuat jawaban personal: {exc}") from exc
