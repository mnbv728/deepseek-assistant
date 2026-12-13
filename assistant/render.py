"""Converts a conversation into HTML for QTextBrowser (which supports a subset of HTML4/CSS)."""
from __future__ import annotations

import html
from functools import lru_cache
from typing import List, Optional

import markdown as md

STYLE = """
<style>
body { font-size: 14px; color: #e6e6e6; }
p { margin-top: 4px; margin-bottom: 4px; }
pre { background-color: #111214; color: #d7dae0; font-family: Menlo, Consolas, monospace;
      font-size: 13px; padding: 8px; margin-top: 6px; margin-bottom: 6px; }
code { font-family: Menlo, Consolas, monospace; color: #f0b37e; }
a { color: #7c95ff; }
th { background-color: #2a2b30; }
th, td { padding: 4px; }
h1, h2, h3, h4 { color: #ffffff; margin-top: 10px; margin-bottom: 4px; }
blockquote { color: #a0a4ad; margin-left: 12px; }
</style>
"""

WELCOME = """
<div align="center" style="margin-top:80px;">
<p style="font-size:28px; color:#7c95ff;">&#10022;</p>
<p style="font-size:20px; color:#ffffff;"><b>How can I help you today?</b></p>
<p style="color:#8a8f98;">Enter to send &middot; Shift+Enter for a new line &middot; Esc to stop</p>
</div>
"""


@lru_cache(maxsize=1024)
def md_to_html(text: str) -> str:
    return md.markdown(text, extensions=["fenced_code", "tables", "sane_lists"], output_format="html")


def _plain(text: str) -> str:
    return html.escape(text).replace("\n", "<br>")


def _header(name: str, color: str) -> str:
    return f'<p style="color:{color}; font-size:12px; margin-bottom:2px;"><b>{name}</b></p>'


def render_conversation(messages: List[dict], show_reasoning: bool = True,
                        streaming: Optional[dict] = None) -> str:
    if not messages:
        return STYLE + WELCOME

    parts = [STYLE]
    for msg in messages:
        if msg["role"] == "user":
            parts.append(
                '<table width="100%" cellspacing="0" cellpadding="10" style="margin-top:14px;">'
                '<tr><td bgcolor="#262b3d">'
                + _header("You", "#8fa6ff")
                + _plain(msg["content"])
                + "</td></tr></table>"
            )
            continue

        is_live = msg is streaming
        name = "DeepSeek" + (f' <span style="color:#6b707a; font-weight:normal;">&middot; {html.escape(msg["model"])}</span>'
                             if msg.get("model") else "")
        block = ['<div style="margin-top:14px; margin-left:10px; margin-right:10px;">', _header(name, "#5ad1b3")]

        reasoning = msg.get("reasoning") or ""
        if reasoning and show_reasoning:
            block.append(
                '<table width="100%" cellspacing="0" cellpadding="8"><tr><td bgcolor="#1a1b1f">'
                '<p style="color:#8a8f98; font-size:12px;"><b>Thinking</b></p>'
                f'<p style="color:#8a8f98; font-size:13px;"><i>{_plain(reasoning)}</i></p>'
                "</td></tr></table>"
            )
        elif reasoning and is_live and not msg["content"]:
            block.append('<p style="color:#8a8f98;"><i>Thinking&hellip;</i></p>')

        if msg["content"]:
            block.append(md_to_html(msg["content"]))
        if is_live:
            block.append('<p style="color:#7c95ff;">&#9612;</p>' if msg["content"] or not reasoning else "")
        block.append("</div>")
        parts.append("".join(block))
    return "".join(parts)
