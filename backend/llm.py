import hashlib
import json
import logging
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from db import get_llm_cache, set_llm_cache

logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent / ".env"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _get_models() -> list[str]:
    models_raw = os.getenv("GEMINI_MODELS", "")
    models = [m.strip() for m in models_raw.split(",") if m.strip()]
    if models:
        return models
    single = os.getenv("GEMINI_MODEL", "").strip()
    if single:
        return [single]
    raise RuntimeError("GEMINI_MODELS or GEMINI_MODEL is not set in environment or backend/.env")


def _parse_retry_after(header_val: str | None, default: float = 10.0) -> float:
    if not header_val:
        return default
    try:
        parsed = float(header_val.strip())
        return max(1.0, min(120.0, parsed))
    except ValueError:
        return default


def _compute_cache_key(system: str, user: str) -> str:
    payload = f"{system}\n---\n{user}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _call_single_model(
    client: httpx.Client,
    api_key: str,
    model_name: str,
    system: str,
    user: str,
) -> dict:
    url = f"{GEMINI_API_BASE}/{model_name}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": user}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    response = client.post(
        url,
        headers={"x-goog-api-key": api_key},
        json=payload,
    )
    response.raise_for_status()
    data = response.json()

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Unexpected Gemini response structure: {data}") from exc

    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("LLM response JSON must be an object")
    return parsed


def call_llm_with_meta(system: str, user: str) -> tuple[dict, str, bool]:
    """Call Gemini REST API with cache, 429 Retry-After backoff, and model fallback.

    Returns (parsed_json, model_used, cache_hit).
    """
    load_dotenv(ENV_PATH)

    cache_enabled = os.getenv("LLM_CACHE", "1").strip() != "0"
    cache_key = _compute_cache_key(system, user)
    if cache_enabled:
        cached = get_llm_cache(cache_key)
        if cached is not None:
            parsed, cached_model = cached
            logger.info("LLM cache hit (model=%s)", cached_model)
            return parsed, cached_model, True

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in environment or backend/.env")

    models = _get_models()
    errors: list[str] = []

    with httpx.Client(timeout=60.0) as client:
        for model_name in models:
            for attempt in range(3):
                try:
                    parsed = _call_single_model(client, api_key, model_name, system, user)
                    logger.info("LLM answered using model=%s", model_name)
                    if cache_enabled:
                        set_llm_cache(cache_key, parsed, model_name)
                    return parsed, model_name, False
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    if status == 429:
                        if attempt < 2:
                            wait_s = _parse_retry_after(
                                exc.response.headers.get("Retry-After"),
                                default=10.0,
                            )
                            logger.warning(
                                "HTTP 429 on model=%s (attempt %d/3), sleeping %.1fs",
                                model_name,
                                attempt + 1,
                                wait_s,
                            )
                            time.sleep(wait_s)
                            continue
                        errors.append(f"{model_name}: HTTP 429 rate limited")
                        break
                    errors.append(f"{model_name}: HTTP {status}")
                    break
                except Exception as exc:
                    errors.append(f"{model_name}: {exc}")
                    break

    raise RuntimeError(f"All Gemini models failed: {'; '.join(errors)}")


def call_llm(system: str, user: str) -> dict:
    """Call Gemini REST API and return only the parsed JSON dictionary."""
    parsed, _, _ = call_llm_with_meta(system, user)
    return parsed
