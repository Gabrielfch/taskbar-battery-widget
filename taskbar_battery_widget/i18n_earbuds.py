"""UI strings for the earbuds (Google Fast Pair) left / right / case battery line.

STRINGS is merged into the main tables by i18n._merge_feature_strings.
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
    "de": {"eb_parts": "L {l} · R {r} · Etui {c}"},
    "it": {"eb_parts": "S {l} · D {r} · Custodia {c}"},
    "ko": {"eb_parts": "왼쪽 {l} · 오른쪽 {r} · 케이스 {c}"},
    "pl": {"eb_parts": "L {l} · P {r} · Etui {c}"},
    "tr": {"eb_parts": "Sol {l} · Sağ {r} · Kutu {c}"},
    "uk": {"eb_parts": "Л {l} · П {r} · Кейс {c}"},
    "nl": {"eb_parts": "L {l} · R {r} · Case {c}"},
    "zh-tw": {"eb_parts": "左 {l} · 右 {r} · 充電盒 {c}"},
}



def _fmt(part) -> str:
    pct, charging = part
    if pct is None:
        return "—"
    return f"⚡\u00a0{pct}\u00a0%" if charging else f"{pct}\u00a0%"


def parts_text(parts, lang: str | None = None) -> str:
    """"L 100 % · R 100 % · Case —" in the current (or given) language; "" when there are no parts."""
    if not parts:
        return ""
    try:
        left, right, case = parts
        from . import i18n
        raw = i18n.tr_in(lang or i18n.get_language(), "eb_parts", l="{l}", r="{r}", c="{c}")
        for k in ("l", "r", "c"):       # the side label stays glued to its value when the line wraps
            raw = raw.replace(" {%s}" % k, "\u00a0{%s}" % k)
        return raw.format(l=_fmt(left), r=_fmt(right), c=_fmt(case))
    except Exception:
        return ""
