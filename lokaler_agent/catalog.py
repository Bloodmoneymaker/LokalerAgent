"""Ausgewählte Modelle für den Katalog.

Größen, Fähigkeiten (tools/thinking/vision) und Kontextlängen geprüft auf ollama.com (Nov. 2026).
speed: 3 = sehr schnell, 2 = mittel, 1 = langsamer (grob, auf einer passenden Grafikkarte)
uses:  Einsatzzwecke, Reihenfolge in USES = Empfehlungs-Rangfolge
"""

# ---------------------------------------------------------------- Einsatzzwecke
USES: dict[str, dict] = {
    "alltag": {
        "label": "💬 Alltag & Fragen",
        "hint": "Fragen stellen, erklären lassen, zusammenfassen – schnelle, gute Allrounder.",
        "rank": ["gemma4:e4b", "qwen3:8b", "qwen3.5:9b", "gemma4:12b", "ministral-3:14b", "qwen3:4b",
                 "gemma4:e2b", "llama3.2:3b", "mistral-small3.2:24b"],
    },
    "agent": {
        "label": "🌐 Recherche & Dateien",
        "hint": "Der Agent soll im Internet suchen und Dateien im Ordner lesen/schreiben. "
                "Dafür braucht das Modell zuverlässige Werkzeug-Nutzung.",
        "rank": ["qwen3:14b", "qwen3:8b", "qwen3.5:9b", "gemma4:12b", "gpt-oss:20b", "qwen3:30b",
                 "ministral-3:14b", "gemma4:e4b", "qwen3:4b"],
    },
    "code": {
        "label": "💻 Programmieren",
        "hint": "Code schreiben, erklären, Fehler finden, Skripte bauen.",
        "rank": ["qwen2.5-coder:14b", "qwen3-coder:30b", "devstral:24b", "qwen3:14b", "gpt-oss:20b",
                 "qwen2.5-coder:7b", "qwen3.5:9b"],
    },
    "gross": {
        "label": "📚 Große Projekte",
        "hint": "Viele Dateien, lange Dokumente, umfangreiche Aufgaben. Wichtig: großer Kontext "
                "(wie viel Text das Modell auf einmal im Blick behält) und gute Werkzeug-Nutzung.",
        "rank": ["qwen3-coder:30b", "qwen3:30b", "gemma4:12b", "qwen3.5:9b", "ministral-3:14b",
                 "gpt-oss:20b", "devstral:24b", "gemma4:26b", "mistral-small3.2:24b"],
    },
    "texte": {
        "label": "✍️ Texte schreiben",
        "hint": "E-Mails, Briefe, Artikel, Geschichten – hier zählt vor allem gutes Deutsch.",
        "rank": ["gemma4:12b", "mistral-small3.2:24b", "ministral-3:14b", "gemma4:e4b", "gemma4:26b",
                 "qwen3.5:9b"],
    },
    "bilder": {
        "label": "🖼 Bilder verstehen",
        "hint": "Fotos, Screenshots oder Diagramme beschreiben und auswerten lassen.",
        "rank": ["gemma4:12b", "gemma4:e4b", "qwen3.5:9b", "ministral-3:14b", "mistral-small3.2:24b",
                 "gemma4:e2b", "gemma4:26b"],
    },
    "logik": {
        "label": "🧮 Logik & Mathe",
        "hint": "Knifflige Aufgaben, Rechnen, Planen – Modelle, die vor der Antwort nachdenken.",
        "rank": ["qwen3:14b", "gpt-oss:20b", "deepseek-r1:8b", "qwen3:8b", "qwen3:30b", "qwen3.5:9b",
                 "phi4:14b"],
    },
}

# ---------------------------------------------------------------- Eigenschaften (Filter)
FEATURES: dict[str, dict] = {
    "tools": {"label": "🔧 Werkzeuge", "tip": "Kann Werkzeuge benutzen – also Dateien lesen/schreiben und im "
                                             "Internet suchen. Für den Agenten fast immer nötig."},
    "thinking": {"label": "🧠 Nachdenken", "tip": "Denkt vor der Antwort nach (Reasoning). Besser bei kniffligen "
                                                 "Aufgaben, dafür etwas langsamer."},
    "vision": {"label": "👁 Bilder", "tip": "Versteht Bilder (Fotos, Screenshots, Diagramme)."},
    "fast": {"label": "⚡ Schnell", "tip": "Antwortet besonders zügig – gut für den Alltag und schwächere PCs."},
    "longctx": {"label": "📚 Großer Kontext", "tip": "Kann sehr viel Text auf einmal im Blick behalten "
                                                   "(256.000 Tokens ≈ mehrere hundert Seiten). Wichtig für große "
                                                   "Projekte mit vielen Dateien."},
    "german": {"label": "🇩🇪 Gutes Deutsch", "tip": "Schreibt besonders natürliches, fehlerarmes Deutsch."},
    "fits": {"label": "🟢 Passt auf meinen PC", "tip": "Nur Modelle, die komplett in deine Grafikkarte passen "
                                                     "und daher schnell laufen."},
}

CATALOG: list[dict] = [
    # ---- klein & schnell
    {"name": "qwen3:4b", "size": 2.5, "tools": True, "thinking": True, "vision": False, "ctx": 256,
     "speed": 3, "german": False,
     "desc": "Sehr klein, überraschend gut. Ideal für schwache PCs und schnelle Antworten."},
    {"name": "gemma4:e2b", "size": 4.6, "tools": True, "thinking": True, "vision": True, "ctx": 128,
     "speed": 3, "german": True,
     "desc": "Googles Kleinstes. Versteht auch Bilder. Schnell, für einfache Aufgaben."},
    {"name": "llama3.2:3b", "size": 2.0, "tools": True, "thinking": False, "vision": False, "ctx": 128,
     "speed": 3, "german": False,
     "desc": "Metas kleines Modell. Sehr schnell, eher für einfache Fragen."},
    # ---- Allrounder
    {"name": "gemma4:e4b", "size": 6.6, "tools": True, "thinking": True, "vision": True, "ctx": 128,
     "speed": 3, "german": True,
     "desc": "Guter Allrounder, versteht Bilder, gutes Deutsch. Solide Wahl für den Alltag."},
    {"name": "qwen3:8b", "size": 5.2, "tools": True, "thinking": True, "vision": False, "ctx": 40,
     "speed": 3, "german": False,
     "desc": "Sehr zuverlässig mit Werkzeugen (Dateien, Internet). Kann „nachdenken“ vor der Antwort."},
    {"name": "qwen3.5:9b", "size": 6.6, "tools": True, "thinking": True, "vision": True, "ctx": 256,
     "speed": 2, "german": True,
     "desc": "Neuere Qwen-Generation: Werkzeuge, Nachdenken, Bilder und großer Kontext in einem."},
    {"name": "gemma4:12b", "size": 8.0, "tools": True, "thinking": True, "vision": True, "ctx": 256,
     "speed": 2, "german": True,
     "desc": "Deutlich klüger als die kleinen Gemmas, großer Kontext, passt gut auf 12-GB-Grafikkarten."},
    {"name": "qwen3:14b", "size": 9.3, "tools": True, "thinking": True, "vision": False, "ctx": 40,
     "speed": 2, "german": False,
     "desc": "Sehr gutes Verhältnis aus Qualität und Tempo für Agent-Arbeit und Logik."},
    {"name": "ministral-3:14b", "size": 9.1, "tools": True, "thinking": False, "vision": True, "ctx": 256,
     "speed": 2, "german": True,
     "desc": "Mistral (Europa). Gutes Deutsch, versteht Bilder, großer Kontext."},
    # ---- Programmieren
    {"name": "qwen2.5-coder:7b", "size": 4.7, "tools": True, "thinking": False, "vision": False, "ctx": 32,
     "speed": 3, "german": False,
     "desc": "Spezialisiert auf Code. Schnell, gut zum Erklären und Schreiben von Skripten."},
    {"name": "qwen2.5-coder:14b", "size": 9.0, "tools": True, "thinking": False, "vision": False, "ctx": 32,
     "speed": 2, "german": False,
     "desc": "Größerer Code-Spezialist. Merklich besser bei komplexem Code."},
    {"name": "devstral:24b", "size": 14.3, "tools": True, "thinking": False, "vision": False, "ctx": 128,
     "speed": 1, "german": False,
     "desc": "Für Programmier-Agenten gebaut (Dateien lesen, ändern). Braucht viel Speicher."},
    {"name": "qwen3-coder:30b", "size": 18.6, "tools": True, "thinking": False, "vision": False, "ctx": 256,
     "speed": 2, "german": False,
     "desc": "Sehr stark für Code, riesiger Kontext. Dank MoE-Technik trotz Größe recht flott."},
    # ---- groß & stark
    {"name": "gpt-oss:20b", "size": 13.8, "tools": True, "thinking": True, "vision": False, "ctx": 128,
     "speed": 2, "german": True,
     "desc": "Offenes Modell von OpenAI. Stark im Denken und mit Werkzeugen."},
    {"name": "mistral-small3.2:24b", "size": 15.2, "tools": True, "thinking": False, "vision": True, "ctx": 128,
     "speed": 1, "german": True,
     "desc": "Kluger Allrounder mit sehr gutem Deutsch und Bildverständnis."},
    {"name": "gemma4:26b", "size": 18.7, "tools": True, "thinking": True, "vision": True, "ctx": 256,
     "speed": 1, "german": True,
     "desc": "Großes Gemma. Sehr gute Qualität, braucht viel Speicher."},
    {"name": "qwen3:30b", "size": 18.6, "tools": True, "thinking": True, "vision": False, "ctx": 256,
     "speed": 2, "german": False,
     "desc": "Groß, aber dank MoE-Technik relativ schnell. Sehr gut für große Agent-Aufgaben."},
    # ---- Denken
    {"name": "deepseek-r1:8b", "size": 5.2, "tools": True, "thinking": True, "vision": False, "ctx": 128,
     "speed": 2, "german": False,
     "desc": "Denkt ausführlich nach, bevor es antwortet. Gut für Logik und Mathe, dafür langsamer."},
    {"name": "phi4:14b", "size": 9.1, "tools": False, "thinking": False, "vision": False, "ctx": 16,
     "speed": 2, "german": False,
     "desc": "Microsoft. Stark bei Logik und Mathe, aber ohne Werkzeuge (kein Datei-/Internetzugriff)."},
]

for _m in CATALOG:
    _m["uses"] = [k for k, u in USES.items() if _m["name"] in u["rank"]]


def has_feature(m: dict, feature: str) -> bool:
    if feature in ("tools", "thinking", "vision", "german"):
        return bool(m.get(feature))
    if feature == "fast":
        return m["speed"] >= 3
    if feature == "longctx":
        return m["ctx"] >= 256
    return True  # "fits" wird mit der Hardware geprüft


def tags_for(m: dict) -> list[tuple[str, str]]:
    """Anzeige-Abzeichen (Text, Tooltip) für eine Katalog-Zeile."""
    tags = []
    for f in ("tools", "thinking", "vision"):
        if m.get(f):
            tags.append((FEATURES[f]["label"], FEATURES[f]["tip"]))
    speed = {3: "⚡ Tempo: hoch", 2: "⚡ Tempo: mittel", 1: "🐢 Tempo: gering"}[m["speed"]]
    tags.append((speed, "Wie schnell das Modell grundsätzlich ist (auf einer Grafikkarte, in die es passt). "
                        "Passt es nicht ganz hinein (Ampel 🟡), wird es zusätzlich langsamer."))
    ctx_tip = (f"Kontext: {m['ctx']}K Tokens – so viel Text behält das Modell auf einmal im Blick "
               "(1K ≈ eine halbe bis eine Seite). Wichtig für große Projekte.")
    tags.append((f"📚 {m['ctx']}K", ctx_tip))
    if m.get("german"):
        tags.append((FEATURES["german"]["label"], FEATURES["german"]["tip"]))
    return tags
