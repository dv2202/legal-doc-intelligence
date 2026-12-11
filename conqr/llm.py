"""Gemini calls. Every paid call is priced from config and logged to cost_log and out/perf/timings.jsonl.

Document text is always passed as data inside <document> tags; callers never give extractors tools.
"""
import json
import random
import threading
import time

from google import genai
from google.genai import errors, types

from .config import cfg, env
from .costlog import check_budget, log_cost
from .perf import log_timing

_client = None
_lock = threading.Lock()


class LLMError(Exception):
    pass


def client() -> genai.Client:
    global _client
    with _lock:
        if _client is None:
            # A hard per-request timeout: without it a stalled request held a worker for up to 17 minutes.
            _client = genai.Client(api_key=env(cfg()["models"]["api_key_env"]),
                                   http_options=types.HttpOptions(timeout=cfg()["models"]["request_timeout_s"] * 1000))
    return _client


def role(name: str) -> dict:
    r = cfg()["models"][name]
    return r if isinstance(r, dict) else {"model": r}


def price(model: str, tin: int, tout: int) -> float:
    p = cfg()["models"]["pricing_usd_per_mtok"].get(model, {"input": 0, "output": 0})
    return (tin * p["input"] + tout * p["output"]) / 1e6


def _retry(fn):
    n = cfg()["models"]["max_retries"]
    for attempt in range(n):
        try:
            return fn()
        except errors.APIError as e:
            code = getattr(e, "code", 0) or 0
            if code in (429, 500, 502, 503, 504) and attempt < n - 1:
                wait = min(60, 2 ** attempt + random.random() * 2)
                log_timing(stage="llm_retry", reason=f"http {code}", attempt=attempt + 1, wait_s=round(wait, 1))
                time.sleep(wait)
                continue
            raise LLMError(f"{code}: {str(e)[:200]}") from e
        except Exception as e:  # noqa: BLE001  network errors and timeouts
            if attempt < n - 1:
                wait = min(60, 2 ** attempt + random.random())
                log_timing(stage="llm_retry", reason=type(e).__name__, attempt=attempt + 1, wait_s=round(wait, 1))
                time.sleep(wait)
                continue
            raise LLMError(f"{type(e).__name__}: {str(e)[:200]}") from e


def _usage(resp) -> tuple[int, int]:
    u = resp.usage_metadata
    tin = (u.prompt_token_count or 0) if u else 0
    tout = ((u.candidates_token_count or 0) + (u.thoughts_token_count or 0)) if u else 0
    return tin, tout


_spent = [0.0]                                    # this process's logged spend, for the per-run hard stop


def _log(stage, doc_id, org_id, model, tin, tout, ms, run_id=None):
    usd = price(model, tin, tout)
    with _lock:
        _spent[0] += usd
        total = _spent[0]
    log_cost(stage, doc_id, org_id, "gemini", model, usd, {"input_tokens": tin, "output_tokens": tout})
    log_timing(run_id=run_id, stage=stage, doc_id=doc_id, org_id=org_id, model=model, input_tokens=tin,
               output_tokens=tout, work_ms=ms, cost_usd=round(usd, 6))
    check_budget(total)                           # every paid call counts, whatever the stage
    return usd


def generate_json(role_name: str, system: str, prompt: str, *, stage: str, doc_id=None, org_id=None,
                  run_id=None, schema: dict | None = None, thinking: str | None = None) -> tuple[dict, float]:
    """One JSON-mode call. Returns (parsed JSON, cost in USD)."""
    r = role(role_name)
    model = r["model"]
    conf = types.GenerateContentConfig(
        system_instruction=system, response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_level=thinking or r.get("thinking", "low")),
        temperature=0)
    if schema:
        conf.response_json_schema = schema
    t0 = time.time()
    resp = _retry(lambda: client().models.generate_content(model=model, contents=prompt, config=conf))
    tin, tout = _usage(resp)
    usd = _log(stage, doc_id, org_id, model, tin, tout, int((time.time() - t0) * 1000), run_id)
    text = resp.text or ""
    try:
        return json.loads(text), usd
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1]), usd
            except json.JSONDecodeError:
                pass
        raise LLMError(f"model did not return JSON: {text[:200]!r}")


_win_lock = threading.Lock()
_win: list[tuple[float, int, int]] = []          # (time, texts, tokens) sent in the last 60 s


def _throttle(n_texts: int, n_tokens: int) -> None:
    """Keep embedding traffic under the per-minute limits in config (each text counts as one request)."""
    lim = cfg()["models"].get("embed_limits_per_min", {})
    rpm, tpm = lim.get("requests", 10**9), lim.get("tokens", 10**12)
    while True:
        with _win_lock:
            now = time.time()
            _win[:] = [w for w in _win if now - w[0] < 60]
            used_r, used_t = sum(w[1] for w in _win), sum(w[2] for w in _win)
            if not _win or (used_r + n_texts <= rpm and used_t + n_tokens <= tpm):
                _win.append((now, n_texts, n_tokens))
                return
            wait = 60 - (now - _win[0][0]) + 0.1
        time.sleep(max(0.2, wait))


def embed(texts: list[str], *, task: str, stage: str, run_id=None, batch: int = 50) -> list[list[float]]:
    """Embeddings for many texts, batched. Token count is estimated as chars / 4 for pricing."""
    model = cfg()["models"]["embedding"]
    dims = cfg()["models"]["embedding_dims"]
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        chunk = [t if t.strip() else "(empty)" for t in texts[i:i + batch]]
        _throttle(len(chunk), sum(len(t) for t in chunk) // 4)
        t0 = time.time()
        resp = _retry(lambda: client().models.embed_content(
            model=model, contents=chunk,
            config=types.EmbedContentConfig(task_type=task, output_dimensionality=dims)))
        out += [e.values for e in resp.embeddings]
        tin = sum(len(t) for t in chunk) // 4
        _log(stage, None, None, model, tin, 0, int((time.time() - t0) * 1000), run_id)
    return out


def agent_turn(role_name: str, system: str, contents: list, tools: list, *, stage: str, run_id=None):
    """One turn of a tool-using loop (no automatic function calling: our code runs every tool)."""
    r = role(role_name)
    model = r["model"]
    conf = types.GenerateContentConfig(
        system_instruction=system, tools=tools, temperature=0.2,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        thinking_config=types.ThinkingConfig(thinking_level=r.get("thinking", "high")))
    t0 = time.time()
    resp = _retry(lambda: client().models.generate_content(model=model, contents=contents, config=conf))
    tin, tout = _usage(resp)
    usd = _log(stage, None, None, model, tin, tout, int((time.time() - t0) * 1000), run_id)
    return resp, usd, tin, tout
