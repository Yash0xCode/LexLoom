"""
LexLoom — Ollama Local LLM Client
===================================
Real Ollama HTTP client for local open-weight LLM inference.
No paid API required. Connects to locally running Ollama daemon.

Supports:
- Chat completion (streaming + non-streaming)
- Model availability check
- Structured/grounded legal response generation
- Graceful model-unavailable handling
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Generator, List, Optional

from app.core.config import settings

logger = logging.getLogger("lexloom.llm.ollama")


class OllamaClient:
    """
    HTTP client for the Ollama REST API.
    See: https://github.com/ollama/ollama/blob/main/docs/api.md
    """

    def __init__(
        self,
        base_url: str = "",
        primary_model: str = "",
        fallback_model: str = "",
        timeout_seconds: int = 0,
    ) -> None:
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.primary_model = primary_model or settings.OLLAMA_PRIMARY_MODEL
        self.fallback_model = fallback_model or settings.OLLAMA_FALLBACK_MODEL
        self.timeout = timeout_seconds or settings.OLLAMA_TIMEOUT_SECONDS

    # ---- low-level HTTP helpers -------------------------------------------

    def _post(self, endpoint: str, payload: dict, timeout: int = 0) -> dict:
        """POST JSON to an Ollama endpoint and return parsed response."""
        url = f"{self.base_url}{endpoint}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Ollama HTTP {e.code}: {body}") from e
        except urllib.error.URLError as e:
            raise ConnectionError(f"Cannot reach Ollama at {self.base_url}: {e.reason}") from e

    def _post_stream(
        self, endpoint: str, payload: dict
    ) -> Generator[str, None, None]:
        """POST JSON to Ollama and yield streamed token chunks."""
        url = f"{self.base_url}{endpoint}"
        payload = {**payload, "stream": True}
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                        if "message" in chunk:
                            yield chunk["message"].get("content", "")
                        elif "response" in chunk:
                            yield chunk["response"]
                    except json.JSONDecodeError:
                        continue
        except urllib.error.URLError as e:
            raise ConnectionError(f"Ollama stream failed: {e}") from e

    # ---- model management -------------------------------------------------

    def is_available(self) -> bool:
        """Return True if Ollama daemon is reachable and has at least one model ready. Auto-starts daemon if not running."""
        try:
            url = f"{self.base_url}/api/tags"
            with urllib.request.urlopen(url, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name", "") for m in data.get("models", [])]
                return len(models) > 0
        except Exception:
            # Attempt to auto-start local Ollama binary on Windows
            try:
                import shutil
                import subprocess
                candidates = [
                    shutil.which("ollama"),
                    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
                    r"C:\Users\shikh\AppData\Local\Programs\Ollama\ollama.exe",
                ]
                ollama_bin = next((c for c in candidates if c and os.path.exists(c)), None)
                if ollama_bin:
                    logger.info("Auto-starting local Ollama daemon from %s ...", ollama_bin)
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    subprocess.Popen(
                        [ollama_bin, "serve"],
                        creationflags=creationflags,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    time.sleep(2.0)
                    url = f"{self.base_url}/api/tags"
                    with urllib.request.urlopen(url, timeout=3) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        models = [m.get("name", "") for m in data.get("models", [])]
                        return len(models) > 0
            except Exception as start_err:
                logger.debug("Ollama auto-start failed: %s", start_err)
            return False

    def list_models(self) -> List[str]:
        """Return names of models currently available in Ollama."""
        try:
            url = f"{self.base_url}/api/tags"
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return [m.get("name", "") for m in data.get("models", [])]
        except Exception as e:
            logger.debug("list_models failed: %s", e)
            return []

    def is_model_available(self, model: str) -> bool:
        """Return True if the specified model is loaded in Ollama."""
        models = self.list_models()
        # Match both exact name and name without tag (e.g. 'qwen2.5:7b-instruct' ~ 'qwen2.5')
        model_base = model.split(":")[0]
        for m in models:
            if m == model or m.startswith(model_base):
                return True
        return False

    def get_best_available_model(self) -> Optional[str]:
        """Return primary model if available, then fallback, else None."""
        models = self.list_models()
        for candidate in [self.primary_model, self.fallback_model]:
            base = candidate.split(":")[0]
            for m in models:
                if m == candidate or m.startswith(base):
                    return candidate
        return None

    # ---- chat completion --------------------------------------------------

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        model: str = "",
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> Dict[str, Any]:
        """
        Chat completion (non-streaming).

        Returns dict with:
          - content (str): assistant response text
          - model (str): model that generated the response
          - eval_count (int): output tokens used
          - latency_ms (int): wall-clock latency
        """
        model = model or self.get_best_available_model() or self.primary_model
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_thread": int(os.getenv("OLLAMA_NUM_THREADS", "8")),
            },
        }
        start = time.monotonic()
        try:
            resp = self._post("/api/chat", payload)
        except ConnectionError:
            raise
        except RuntimeError as e:
            # Try fallback model
            if model != self.fallback_model and self.fallback_model:
                logger.warning("Primary model %s failed (%s). Trying fallback: %s", model, e, self.fallback_model)
                payload["model"] = self.fallback_model
                resp = self._post("/api/chat", payload)
                model = self.fallback_model
            else:
                raise

        latency_ms = int((time.monotonic() - start) * 1000)
        return {
            "content": resp.get("message", {}).get("content", "").strip(),
            "model": model,
            "eval_count": resp.get("eval_count", 0),
            "prompt_eval_count": resp.get("prompt_eval_count", 0),
            "latency_ms": latency_ms,
        }

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        *,
        model: str = "",
        temperature: float = 0.1,
        max_tokens: int = 500,
    ) -> Generator[str, None, None]:
        """Streaming chat completion. Yields token chunks."""
        model = model or self.get_best_available_model() or self.primary_model
        payload = {
            "model": model,
            "messages": messages,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_thread": int(os.getenv("OLLAMA_NUM_THREADS", "8")),
            },
        }
        yield from self._post_stream("/api/chat", payload)

    def generate(
        self,
        prompt: str,
        *,
        model: str = "",
        temperature: float = 0.1,
        max_tokens: int = 2048,
        system: str = "",
    ) -> Dict[str, Any]:
        """Simple single-turn generate (no history)."""
        model = model or self.get_best_available_model() or self.primary_model
        payload: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if system:
            payload["system"] = system
        start = time.monotonic()
        resp = self._post("/api/generate", payload)
        latency_ms = int((time.monotonic() - start) * 1000)
        return {
            "content": resp.get("response", "").strip(),
            "model": model,
            "eval_count": resp.get("eval_count", 0),
            "latency_ms": latency_ms,
        }

    def embed(self, text: str, model: str = "") -> Optional[List[float]]:
        """Generate embeddings via Ollama /api/embeddings endpoint."""
        model = model or self.primary_model
        try:
            resp = self._post("/api/embeddings", {"model": model, "prompt": text}, timeout=15)
            embedding = resp.get("embedding")
            if embedding:
                return [float(x) for x in embedding]
        except Exception as e:
            logger.debug("Ollama embed failed: %s", e)
        return None


# ---- module-level singleton ------------------------------------------------

_ollama_client: Optional[OllamaClient] = None


def get_ollama_client() -> OllamaClient:
    """Return module-level singleton OllamaClient."""
    global _ollama_client
    if _ollama_client is None:
        _ollama_client = OllamaClient()
    return _ollama_client
