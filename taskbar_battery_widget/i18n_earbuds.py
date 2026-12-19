"""UI strings for the earbuds (Google Fast Pair) left / right / case battery line.

Kept apart from i18n.py: importing this module merges the strings into the i18n tables (idempotent).
Placeholders: {l}, {r}, {c} = already formatted values ("100 %", "⚡ 80 %" or "—").
"""
from __future__ import annotations

STRINGS = {
    "en": {"eb_parts": "L {l} · R {r} · Case {c}"},
    "es": {"eb_parts": "I {l} · D {r} · Estuche {c}"},
    "pt": {"eb_parts": "E {l} · D {r} · Estojo {c}"},
    "fr": {"eb_parts": "G {l} · D {r} · Boîtier {c}"},
    "ru": {"eb_parts": "Л {l} · П {r} · Кейс {c}"},
    "zh": {"eb_parts": "左 {l} · 右 {r} · 充电盒 {c}"},
    "ja": {"eb_parts": "左 {l} · 右 {r} · ケース {c}"},
}


def register() -> None:
    from . import i18n
    for lang, table in STRINGS.items():
        target = i18n._TABLES.get(lang)
        if target is not None:
            for k, v in table.items():
                target.setdefault(k, v)


def _fmt(part) -> str:
    pct, charging = part
    if pct is None:
        return "—"
    return f"⚡ {pct} %" if charging else f"{pct} %"


def parts_text(parts, lang: str | None = None) -> str:
    """"L 100 % · R 100 % · Case —" in the current (or given) language; "" when there are no parts."""
    if not parts:
        return ""
    try:
        left, right, case = parts
        from . import i18n
        register()
        return i18n.tr_in(lang or i18n.get_language(), "eb_parts",
                          l=_fmt(left), r=_fmt(right), c=_fmt(case))
    except Exception:
        return ""


register()
