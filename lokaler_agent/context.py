"""Kontextgröße: Speicherbedarf schätzen, automatisch wählen, Verlauf gezielt kürzen."""
from __future__ import annotations

import json

import requests

STEPS = [4096, 8192, 16384, 24576, 32768, 49152, 65536, 98304, 131072, 196608, 262144]
MIN_AUTO = 8192
VRAM_RESERVE_GB = 1.5      # für Windows/Desktop/andere Programme
COMPUTE_BUFFER_GB = 0.5    # Arbeitsspeicher, den Ollama zusätzlich braucht
CHARS_PER_TOKEN = 3.0      # vorsichtige Schätzung für deutschen Text/Code
IMAGE_TOKENS = 800         # grobe Schätzung pro Screenshot

_cache: dict[str, dict] = {}


def fmt_k(tokens: int) -> str:
    return f"{tokens // 1024}K" if tokens >= 1024 else str(tokens)


# ---------------------------------------------------------------- Modell-Infos
def model_info(root: str, model: str) -> dict:
    """/api/show (zwischengespeichert)."""
    if model not in _cache:
        r = requests.post(f"{root}/api/show", json={"model": model}, timeout=10)
        r.raise_for_status()
        _cache[model] = r.json()
    return _cache[model]


def _get(mi: dict, key: str, default=None):
    arch = mi.get("general.architecture", "")
    return mi.get(f"{arch}.{key}", default)


def max_context(mi: dict) -> int:
    return int(_get(mi, "context_length", 0) or 0)


def kv_bytes_per_token(mi: dict) -> float:
    """Speicher pro Token im KV-Cache (f16). Berücksichtigt Sliding-Window- und geteilte Schichten."""
    layers = int(_get(mi, "block_count", 0) or 0)
    if not layers:
        return 150_000.0  # unbekannt: vorsichtiger Standardwert (~150 KB/Token)
    heads = _get(mi, "attention.head_count", 1) or 1
    kv_heads = _get(mi, "attention.head_count_kv", heads) or heads
    emb = _get(mi, "embedding_length", 4096) or 4096
    head_dim = emb / (heads if isinstance(heads, int) else max(heads))
    k_len = _get(mi, "attention.key_length", head_dim) or head_dim
    v_len = _get(mi, "attention.value_length", head_dim) or head_dim
    shared = int(_get(mi, "attention.shared_kv_layers", 0) or 0)
    own = max(1, layers - shared)
    pattern = _get(mi, "attention.sliding_window_pattern")
    total = 0.0
    for i in range(own):
        sliding = bool(pattern[i]) if isinstance(pattern, list) and i < len(pattern) else False
        if sliding:
            continue  # Sliding-Window-Schichten wachsen nicht mit dem Kontext
        kvh = kv_heads[i] if isinstance(kv_heads, list) else kv_heads
        total += kvh * (k_len + v_len) * 2  # 2 Bytes (f16)
    return total


def estimate_gb(mi: dict, num_ctx: int) -> float:
    return kv_bytes_per_token(mi) * num_ctx / 1e9


def auto_num_ctx(mi: dict, model_size_gb: float, vram_total_gb: float) -> tuple[int, str]:
    """Größter sinnvoller Kontext, der zusammen mit dem Modell in die Grafikkarte passt."""
    limit = max_context(mi) or 32768
    per_tok = kv_bytes_per_token(mi)
    if vram_total_gb < 2:
        return min(MIN_AUTO, limit), "Keine passende Grafikkarte – kleiner Kontext, damit es flott bleibt."
    budget = vram_total_gb - VRAM_RESERVE_GB - COMPUTE_BUFFER_GB - model_size_gb
    if budget <= 0:
        return min(MIN_AUTO, limit), "Das Modell passt nicht ganz in die Grafikkarte – kleiner Kontext."
    fit = int(budget * 1e9 / per_tok)
    chosen = MIN_AUTO
    for s in STEPS:
        if s <= fit and s <= limit:
            chosen = s
    chosen = min(chosen, limit)
    why = (f"Passt mit dem Modell in die Grafikkarte (Kontext braucht ca. "
           f"{per_tok * chosen / 1e9:.1f} GB, Maximum des Modells: {fmt_k(limit)}).")
    return chosen, why


# ---------------------------------------------------------------- Verlauf kürzen
def estimate_tokens(messages: list[dict], tools: list[dict] | None = None) -> int:
    chars = sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls") or "")) + 8
                + IMAGE_TOKENS * CHARS_PER_TOKEN * len(m.get("images_b64") or [])
                for m in messages)
    if tools:
        chars += len(json.dumps(tools))
    return int(chars / CHARS_PER_TOKEN)


def fit_messages(messages: list[dict], tools: list[dict] | None, num_ctx: int,
                 reserve_ratio: float = 0.25) -> tuple[list[dict], list[str]]:
    """Kürzt eine KOPIE des Verlaufs gezielt, bis er in den Kontext passt.

    1. Alte Werkzeug-Ergebnisse (Datei-Inhalte, Webseiten) ausblenden – die letzten 2 bleiben.
    2. Falls nötig: älteste Gesprächsrunden entfernen.
    System-Prompt und die aktuelle Nutzer-Nachricht bleiben immer erhalten.
    """
    budget = int(num_ctx * (1 - reserve_ratio))  # Rest bleibt für die Antwort frei
    msgs = [dict(m) for m in messages]
    notes: list[str] = []
    if estimate_tokens(msgs, tools) <= budget:
        return msgs, notes

    tool_idx = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
    hidden = 0
    for i in tool_idx[:-2]:
        if estimate_tokens(msgs, tools) <= budget:
            break
        content = msgs[i].get("content") or ""
        if len(content) > 300:
            msgs[i]["content"] = (f"[Inhalt ausgeblendet, um Platz im Kontext zu sparen ({len(content)} Zeichen). "
                                  "Falls wieder benötigt: Werkzeug erneut aufrufen.]")
            hidden += 1
    if hidden:
        notes.append(f"{hidden} ältere Datei-/Web-Inhalte ausgeblendet")

    last_user = max((i for i, m in enumerate(msgs) if m.get("role") == "user"), default=len(msgs) - 1)
    dropped = 0
    while estimate_tokens(msgs, tools) > budget:
        # ältestes Element nach dem System-Prompt (Index 0) entfernen, aber nie die aktuelle Anfrage
        start = 1 if msgs and msgs[0].get("role") == "system" else 0
        if start >= last_user:
            break
        msgs.pop(start)
        last_user -= 1
        dropped += 1
        # keine verwaisten Werkzeug-Antworten am Anfang stehen lassen
        while start < last_user and msgs[start].get("role") == "tool":
            msgs.pop(start)
            last_user -= 1
            dropped += 1
    if dropped:
        notes.append(f"{dropped} älteste Nachrichten aus dem Gedächtnis entfernt")
    return msgs, notes


# ---------------------------------------------------------------- Kontextgröße bestimmen
def resolve_num_ctx(settings, root: str) -> tuple[int, str]:
    """Kontextgröße für das aktuelle Modell (fest eingestellt oder automatisch)."""
    from . import ollama, sysinfo
    if settings.num_ctx:
        return settings.num_ctx, "Fest eingestellt in den Einstellungen."
    try:
        mi = model_info(root, settings.model).get("model_info", {})
        size_gb = next((m.get("size", 0) / 1e9 for m in ollama.installed_light(root)
                        if m.get("name") == settings.model), 0.0)
        gpu = sysinfo.main_gpu(sysinfo.snapshot())
        n, why = auto_num_ctx(mi, size_gb, gpu.vram_total if gpu else 0.0)
        return n, "Automatisch: " + why
    except Exception as e:  # noqa: BLE001
        return 8192, f"Automatik nicht möglich ({e}) – nutze 8K."


# ---------------------------------------------------------------- Aufschlüsselung
SEGMENTS = {
    "base": ("Grundanweisung & Regeln", "#8fb3de",
             "Der System-Prompt aus den Einstellungen plus die festen Grundregeln (nicht raten, nachfragen) "
             "und Infos zu Ordner und Rechten. Wird bei <b>jeder</b> Nachricht mitgeschickt."),
    "category": ("Projekt & anweisung.md", "#b59ad8",
                 "Die Anweisungen dieses Projekts und die Datei anweisung.md aus dem Ordner. "
                 "Lange Anweisungen kosten bei jeder Nachricht Platz – kurz halten lohnt sich."),
    "uebersicht": ("Ordner-Überblick", "#9fb86a",
                   "Eine automatisch erstellte Landkarte deines Projektordners (Unterordner, Dateitypen, große "
                   "Dateien). Damit findet sich der Agent auch in neuen Projekten zurecht, ohne erst mühsam "
                   "Ordner aufzulisten. Kostet nur wenige hundert Tokens."),
    "wissen": ("Wissens-Wegweiser", "#c97fb0",
               "Die beiden Wegweiser (Hauptverzeichnis + Wegweiser dieses Projekts). Nur sie werden immer "
               "mitgeschickt – die eigentlichen Wissens-Dateien liest der Agent gezielt, wenn er sie braucht. "
               "So bleibt der Kontext klein, egal wie viel Wissen abgelegt ist."),
    "wissen_treffer": ("Wissen zur Aufgabe", "#b07fc9",
                       "Die App sucht vor jeder Aufgabe selbst im Wissen nach passenden Einträgen und gibt die "
                       "Treffer (kurze Dateien vollständig) direkt mit – damit der Agent Bekanntes nicht neu "
                       "suchen oder erraten muss."),
    "skills": ("Skill-Liste", "#e3a6c4",
               "Die Liste der aktiven Skills (nur Name + „wann benutzen“). Die eigentliche Anleitung lädt der "
               "Agent erst, wenn eine Aufgabe passt – oder sofort, wenn du /skillname schreibst."),
    "tools": ("Werkzeug-Beschreibungen", "#7fb069",
              "Die „Bedienungsanleitung“ für die Werkzeuge (Dateien lesen, Internet, Rückfragen …). "
              "Je mehr Rechte das Projekt hat, desto größer."),
    "user": ("Deine Nachrichten", "#e0b04a",
             "Alles, was du in diesem Chat geschrieben hast – inklusive deiner Antworten auf Rückfragen."),
    "assistant": ("Antworten des Agenten", "#d97757",
                  "Die bisherigen Antworten und Werkzeug-Aufrufe des Agenten. Sein „Nachdenken“ wird "
                  "nicht mitgeschickt und kostet daher keinen Platz."),
    "results": ("Gelesene Dateien & Webseiten", "#5fb3b3",
                "Ergebnisse der Werkzeuge: Datei-Inhalte, Webseiten, Ordnerlisten, Suchtreffer. "
                "Meist der größte Brocken. Wird es eng, blendet die App ältere davon gezielt aus."),
    "free": ("Frei", "#3a3936",
             "Noch verfügbarer Platz. Ein Teil davon (ca. ein Viertel) bleibt immer für die nächste "
             "Antwort des Agenten reserviert."),
}


def _tok(text: str) -> float:
    return len(text or "") / CHARS_PER_TOKEN


def _describe_result(name: str, args: dict, content: str) -> str:
    if name == "read_file":
        rng = ""
        head = content.split("]", 1)[0] if content.startswith("[") else ""
        if "Zeilen" in head:
            rng = " · " + head[head.find("Zeilen"):]   # z.B. " · Zeilen 1–833 von 901"
        return f"📄 {args.get('path', '?')}{rng}"
    if name == "fetch_url":
        return f"🌐 {args.get('url', '?')}"
    if name == "web_search":
        return f"🔎 Suche: {args.get('query', '?')}"
    if name == "list_dir":
        return f"📁 Ordnerliste: {args.get('path', '.')}"
    if name == "search_files":
        return f"🔎 Dateisuche: {args.get('pattern', '*')} {args.get('text', '')}".strip()
    if name == "ask_user":
        return "❓ Deine Antwort auf eine Rückfrage"
    if name == "skill_laden":
        return f"✨ Skill: {args.get('name', '?')}"
    if name == "wissen_lesen":
        return f"📚 {args.get('adresse', '?')}"
    if name == "wissen_suchen":
        return f"📚 Wissenssuche: {args.get('begriffe', '')}"
    if name in ("wissen_speichern", "wissen_loeschen"):
        return f"📚 {name.split('_')[1]}: {args.get('titel') or args.get('adresse', '')}"
    if name == "run_command":
        return f"⌨ Befehl: {args.get('command', '')[:40]}"
    if name in ("write_file", "make_dir"):
        return f"✏ {name}: {args.get('path', '?')}"
    if name.startswith("musik__"):
        return f"🎵 {name.removeprefix('musik__')}"
    if name.startswith("blender__"):
        return f"🧊 {name.removeprefix('blender__')} {args.get('name', '')}".rstrip()
    return f"🔧 {name}"


def breakdown(system_parts: list[tuple[str, str]], tools: list[dict] | None, sent: list[dict],
              full_len: int, num_ctx: int, why: str, real_prompt: int | None = None) -> dict:
    """Woraus besteht der Kontext? (Schätzung, mit echter Token-Zahl kalibriert, falls vorhanden)"""
    from .tools import parse_args
    seg = {k: 0.0 for k in SEGMENTS if k != "free"}
    for key, text in system_parts:
        seg[key] += _tok(text)
    seg["tools"] += _tok(json.dumps(tools or [], ensure_ascii=False))
    calls: dict[str, tuple[str, dict]] = {}
    items = []
    for m in sent:
        role = m.get("role")
        if role == "system":
            continue
        if role == "user" and m.get("images_b64"):
            t = IMAGE_TOKENS * len(m["images_b64"])
            eigenes = "vom Nutzer angehängt" in (m.get("content") or "")
            seg["user" if eigenes else "results"] += t + (_tok(m.get("content", "")) if eigenes else 0)
            items.append({"label": "🖼 Dein Bild" if eigenes else "🖥 Bild (aktuell)", "tokens": t, "hidden": False})
        elif role == "user":
            seg["user"] += _tok(m.get("content", "")) + 4
        elif role == "assistant":
            seg["assistant"] += _tok(m.get("content", "")) + 4
            for c in m.get("tool_calls") or []:
                fn = c.get("function", {})
                seg["assistant"] += _tok(json.dumps(fn, ensure_ascii=False))
                calls[c.get("id", "")] = (fn.get("name", ""), parse_args(fn.get("arguments")))
        elif role == "tool":
            t = _tok(m.get("content", "")) + 4
            name, args = calls.get(m.get("tool_call_id", ""), (m.get("name", ""), {}))
            if name == "ask_user":
                seg["user"] += t
            else:
                seg["results"] += t
            items.append({"label": _describe_result(name, args, m.get("content", "")), "tokens": t,
                          "hidden": (m.get("content") or "").startswith("[Inhalt ausgeblendet")})
    est = sum(seg.values())
    factor = 1.0
    if real_prompt and est > 0:
        factor = max(0.3, min(3.0, real_prompt / est))
    seg = {k: int(v * factor) for k, v in seg.items()}
    for it in items:
        it["tokens"] = int(it["tokens"] * factor)
    used = sum(seg.values())
    segments = []
    for k, (label, color, tip) in SEGMENTS.items():
        tokens = max(0, num_ctx - used) if k == "free" else seg[k]
        if k == "free" and not num_ctx:
            continue
        segments.append({"key": k, "label": label, "color": color, "tip": tip, "tokens": tokens})
    return {"num_ctx": num_ctx, "why": why, "used": used, "real": bool(real_prompt),
            "segments": segments, "items": items, "dropped": max(0, full_len - len(sent))}
