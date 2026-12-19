"""OpenAI-kompatibler Client – funktioniert mit Ollama, LM Studio, llama.cpp-Server, vLLM usw."""
from __future__ import annotations

import json
import re
import threading
from typing import Iterator

import requests


MAX_RESPONSE_TOKENS = 8192  # höchstens so viele Tokens pro Antwort (Nachdenken + Text)
STALL_TIMEOUT = 300 # Sekunden ohne neue Daten vom Modell -> Abbruch (Kaltstart großer Modelle braucht Zeit)


class LLMError(Exception):
    pass


def _lines(resp, decode: bool):
    """iter_lines mit verständlicher Meldung, wenn das Modell mitten in der Antwort hängen bleibt."""
    try:
        yield from resp.iter_lines(decode_unicode=decode)
    except requests.RequestException as e:
        raise LLMError(f"Das Modell hat {STALL_TIMEOUT} s nichts mehr geliefert – abgebrochen ({type(e).__name__}).") from e


def _url(base_url: str, path: str) -> str:
    """'localhost' durch 127.0.0.1 ersetzen: Windows versucht sonst erst IPv6 (~2 s Verzögerung)."""
    base = re.sub(r"^(https?://)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", base_url.strip(), flags=re.I)
    return base.rstrip("/") + path


def _headers(api_key: str) -> dict:
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    return h


def list_models(base_url: str, api_key: str = "") -> list[str]:
    url = _url(base_url, "/models")
    try:
        r = requests.get(url, headers=_headers(api_key), timeout=5)
        r.raise_for_status()
        data = r.json().get("data", [])
        return sorted(m.get("id", "") for m in data if m.get("id"))
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Modelle konnten nicht geladen werden ({url}): {e}") from e


def stream_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    tools: list[dict] | None,
    temperature: float,
    stop_event: threading.Event,
) -> Iterator[dict]:
    """Liefert die 'delta'-Objekte der gestreamten Antwort."""
    url = _url(base_url, "/chat/completions")
    msgs = []
    for m in messages:
        m = dict(m)
        imgs = m.pop("images_b64", None)
        if imgs:  # OpenAI-Format: Text + Bilder als Inhaltsteile
            m["content"] = [{"type": "text", "text": m.get("content") or ""}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b}"}} for b in imgs]
        msgs.append(m)
    payload: dict = {
        "model": model,
        "messages": msgs,
        "stream": True,
        "temperature": temperature,
        "stream_options": {"include_usage": True},
    }
    if tools:
        payload["tools"] = tools
    try:
        resp = requests.post(url, json=payload, headers=_headers(api_key), stream=True, timeout=(10, STALL_TIMEOUT))
    except requests.exceptions.ReadTimeout as e:
        raise LLMError(f"Das Modell hat {STALL_TIMEOUT} s nicht reagiert – abgebrochen.") from e
    except requests.RequestException as e:
        raise LLMError(f"Keine Verbindung zu {url}: {e}") from e

    with resp:
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:800]}")
        resp.encoding = "utf-8"
        for line in _lines(resp, decode=True):
            if stop_event.is_set():
                return
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if "error" in chunk:
                raise LLMError(str(chunk["error"]))
            if chunk.get("usage"):
                u = chunk["usage"]
                yield {"_usage": {"prompt": int(u.get("prompt_tokens") or 0),
                                  "completion": int(u.get("completion_tokens") or 0)}}
            choices = chunk.get("choices") or []
            if choices:
                yield choices[0].get("delta") or {}


# ---------------------------------------------------------------- Ollama (native API)
def _to_ollama_messages(messages: list[dict]) -> list[dict]:
    """OpenAI-Format -> Ollama-Format (Argumente als Objekt, Werkzeugname bei Tool-Antworten)."""
    out = []
    for m in messages:
        role = m.get("role")
        msg: dict = {"role": role, "content": m.get("content") or ""}
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                fn = c.get("function", {})
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args or "{}")
                    except json.JSONDecodeError:
                        args = {}
                calls.append({"function": {"name": fn.get("name", ""), "arguments": args or {}}})
            msg["tool_calls"] = calls
        if role == "tool" and m.get("name"):
            msg["tool_name"] = m["name"]
        if m.get("images_b64"):
            msg["images"] = m["images_b64"]
        out.append(msg)
    return out


def stream_chat_ollama(
    root: str,
    model: str,
    messages: list[dict],
    tools: list[dict] | None,
    temperature: float,
    num_ctx: int,
    stop_event: threading.Event,
    think: bool | None = None,
) -> Iterator[dict]:
    """Ollama /api/chat – erlaubt die Kontextgröße (num_ctx). Liefert Deltas im OpenAI-Stil
    sowie am Ende {'_usage': {'prompt': n, 'completion': m}}."""
    url = f"{root}/api/chat"
    payload: dict = {
        "model": model,
        "messages": _to_ollama_messages(messages),
        "stream": True,
        # num_predict begrenzt eine Antwort (inkl. Nachdenken) – verhindert minutenlange Denk-Schleifen
        "options": {"temperature": temperature, "num_ctx": num_ctx, "num_predict": MAX_RESPONSE_TOKENS},
    }
    if tools:
        payload["tools"] = tools
    if think is not None:
        payload["think"] = think
    try:
        resp = requests.post(url, json=payload, stream=True, timeout=(10, STALL_TIMEOUT))
        if resp.status_code == 500 and "terminated" in resp.text and not stop_event.wait(5):
            # Modellprozess beim Laden abgestürzt (meist kurz zu wenig Grafikspeicher) -> einmal neu versuchen
            resp = requests.post(url, json=payload, stream=True, timeout=(10, STALL_TIMEOUT))
    except requests.exceptions.ReadTimeout as e:
        raise LLMError(f"Das Modell hat {STALL_TIMEOUT} s nicht reagiert – abgebrochen.") from e
    except requests.RequestException as e:
        raise LLMError(f"Keine Verbindung zu {url}: {e}") from e
    with resp:
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:800]}")
        call_index = 0
        for line in _lines(resp, decode=False):
            if stop_event.is_set():
                return
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "error" in chunk:
                raise LLMError(str(chunk["error"]))
            msg = chunk.get("message") or {}
            delta: dict = {}
            if msg.get("content"):
                delta["content"] = msg["content"]
            if msg.get("thinking"):
                delta["reasoning"] = msg["thinking"]
            if msg.get("tool_calls"):
                delta["tool_calls"] = []
                for c in msg["tool_calls"]:
                    fn = c.get("function", {})
                    delta["tool_calls"].append({
                        "index": call_index, "id": c.get("id", ""),
                        "function": {"name": fn.get("name", ""),
                                     "arguments": json.dumps(fn.get("arguments") or {}, ensure_ascii=False)},
                    })
                    call_index += 1
            if delta:
                yield delta
            if chunk.get("done"):
                yield {"_usage": {"prompt": int(chunk.get("prompt_eval_count") or 0),
                                  "completion": int(chunk.get("eval_count") or 0)}}
                return
