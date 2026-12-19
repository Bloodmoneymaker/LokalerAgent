"""Schlanker MCP-Client (Streamable HTTP) nur mit `requests` – bindet externe Werkzeuge ein, z. B. das Musik-Studio.

Ablauf: initialize → notifications/initialized → tools/list → tools/call.
Die Werkzeuge erscheinen für das Modell im OpenAI-Format ("type": "function"), mit Präfix, damit es keine
Namenskonflikte mit den eingebauten Werkzeugen gibt (z. B. musik__beat_create).
"""
from __future__ import annotations

import itertools
import json

import requests

PROTOCOL_VERSION = "2025-06-18"
TIMEOUT = 300  # Rendern kann dauern


class McpError(Exception):
    pass


class McpClient:
    def __init__(self, url: str, prefix: str = "musik", only: list[str] | None = None) -> None:
        self.url = url.rstrip("/")
        self.prefix = prefix
        self.only = set(only) if only else None
        self.session_id: str | None = None
        self._ids = itertools.count(1)
        self._tools: list[dict] | None = None
        self.instructions = ""

    # ---------- Transport ----------
    def _post(self, payload: dict, expect_reply: bool = True):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": PROTOCOL_VERSION}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        try:
            r = requests.post(self.url, json=payload, headers=headers, timeout=TIMEOUT, stream=True)
        except requests.RequestException as e:
            raise McpError(f"Server {self.url} nicht erreichbar ({e}). Läuft das Musik-Studio (musikagent studio)?")
        if r.headers.get("Mcp-Session-Id"):
            self.session_id = r.headers["Mcp-Session-Id"]
        if r.status_code == 404 and self.session_id and payload.get("method") != "initialize":
            # Sitzung abgelaufen (z. B. Studio neu gestartet) → neu verbinden und einmal wiederholen
            self.session_id = None
            self._handshake()
            return self._post(payload, expect_reply)
        if r.status_code >= 400:
            raise McpError(f"HTTP {r.status_code}: {r.text[:300]}")
        if not expect_reply:
            return None
        ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            r.encoding = "utf-8"   # ohne Angabe nimmt requests bei text/* Latin-1 an -> kaputte Umlaute
            for line in r.iter_lines(decode_unicode=True):
                if line and line.startswith("data:"):
                    msg = json.loads(line[5:].strip())
                    if msg.get("id") == payload.get("id"):
                        return self._result(msg)
            raise McpError("Keine Antwort vom Server erhalten.")
        return self._result(r.json())

    @staticmethod
    def _result(msg: dict):
        if "error" in msg:
            raise McpError(msg["error"].get("message", str(msg["error"])))
        return msg.get("result", {})

    def _request(self, method: str, params: dict | None = None):
        return self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}})

    def _handshake(self) -> None:
        res = self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                           "clientInfo": {"name": "LokalerAgent", "version": "1.0"}})
        self.instructions = res.get("instructions") or ""
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, expect_reply=False)

    # ---------- API ----------
    def connect(self) -> None:
        if not self.session_id:
            self._handshake()

    def tools(self) -> list[dict]:
        """Werkzeuge im OpenAI-Format (für all_tools im Agenten)."""
        if self._tools is None:
            self.connect()
            out, cursor = [], None
            while True:
                res = self._request("tools/list", {"cursor": cursor} if cursor else {})
                out += res.get("tools", [])
                cursor = res.get("nextCursor")
                if not cursor:
                    break
            self._tools = [
                {"type": "function", "function": {
                    "name": f"{self.prefix}__{t['name']}",
                    "description": (t.get("description") or "")[:900],
                    "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
                }}
                for t in out if self.only is None or t["name"] in self.only
            ]
        return self._tools

    def owns(self, name: str) -> bool:
        return name.startswith(f"{self.prefix}__")

    def call(self, name: str, args: dict) -> str:
        """Führt ein Werkzeug aus und gibt Text zurück; Fehler beginnen mit 'FEHLER:' wie im Agenten üblich."""
        tool = name.removeprefix(f"{self.prefix}__")
        try:
            self.connect()
            res = self._request("tools/call", {"name": tool, "arguments": args or {}})
        except McpError as e:
            return f"FEHLER: {e}"
        text = "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        return f"FEHLER: {text}" if res.get("isError") else (text or "OK")


# Kernauswahl für lokale Modelle mit kleinem Kontext
MUSIK_KERN = [
    "beat_create", "project_summary", "project_set", "track_add", "track_remove", "track_mix", "kit_from_library",
    "library_search", "loop_add", "vocal_add", "drum_pattern_generate", "chords_add", "bass_add", "melody_generate",
    "song_structure", "humanize", "effect_add", "mix_auto", "render", "undo",
]
