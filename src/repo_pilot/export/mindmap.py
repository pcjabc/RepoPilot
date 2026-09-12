"""导出超简思维导图（Markmap Markdown + 可离线打开的 HTML）。"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from repo_pilot.export.outline import build_outline
from repo_pilot.subject_paths import sanitize_subject, subject_outputs

# 导图刻意「超简」：节数与叶节点严格封顶
MINDMAP_MAX_SECTIONS = 8


def outline_to_markmap_md(outline: dict[str, Any], state_meta: dict[str, Any] | None = None) -> str:
    subject = outline.get("subject") or "复习"
    lines = [f"# {subject}", ""]
    for sec in (outline.get("sections") or [])[:MINDMAP_MAX_SECTIONS]:
        lines.append(f"## {sec['title']}")
        for bullet in sec.get("bullets_mindmap") or []:
            # 再压短，保持导图可读
            node = bullet.strip()
            if len(node) > 36:
                node = node[:35] + "…"
            lines.append(f"- {node}")
        lines.append("")
    state_meta = state_meta or {}
    knowledge = state_meta.get("knowledge_state") or {}
    weak = sorted(knowledge.items(), key=lambda pair: float(pair[1].get("mastery", 1.0)))[:5]
    if weak:
        lines.append("## 个性化薄弱点")
        for name, item in weak:
            lines.append(f"- {name}（{float(item.get('mastery', 0)):.0%}）")
        lines.append("")
    if len(lines) <= 2:
        lines.extend(["## 暂无内容", "- 请先 /setup 或 /reindex", ""])
    return "\n".join(lines).rstrip() + "\n"


def _markmap_html(markdown: str, title: str) -> str:
    """Markmap autoloader：联网后浏览器打开即可查看。"""
    # 勿 html.escape：autoloader 需要原始 markdown；仅避开 </pre>
    safe_md = markdown.replace("</pre>", "</ pre>")
    safe_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title} · 思维导图</title>
  <style>
    html, body {{ margin: 0; height: 100%; background: #f7f4ef; }}
    #banner {{
      font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
      padding: 10px 16px;
      background: #1a3a5c;
      color: #f7f4ef;
      font-size: 14px;
    }}
    .markmap {{ width: 100%; height: calc(100vh - 42px); }}
    .markmap > svg {{ width: 100%; height: 100%; }}
  </style>
  <script>
    window.markmap = {{
      autoLoader: {{ toolbar: true }}
    }};
  </script>
  <script src="https://cdn.jsdelivr.net/npm/markmap-autoloader@0.17.0"></script>
</head>
<body>
  <div id="banner">ExamPilot 超简思维导图 — {safe_title}（滚轮缩放 · 拖拽平移）</div>
  <pre class="markmap">
{safe_md}</pre>
</body>
</html>
"""


def export_mindmap(
    subject: str,
    *,
    use_llm: bool = True,
    state_meta: dict[str, Any] | None = None,
) -> dict[str, Path | str | int]:
    """
    生成 markmap.md + mindmap.html。
    结构刻意浅：科目 → 章节 → ≤3 关键词。
    """
    outline = build_outline(subject, use_llm=use_llm)
    # 导图再截断节数
    outline = {
        **outline,
        "sections": (outline.get("sections") or [])[:MINDMAP_MAX_SECTIONS],
    }
    md = outline_to_markmap_md(outline, state_meta=state_meta)
    out_dir = subject_outputs(subject)
    safe = sanitize_subject(subject)
    md_path = out_dir / f"{safe}_思维导图.md"
    html_path = out_dir / f"{safe}_思维导图.html"
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(_markmap_html(md, subject), encoding="utf-8")
    return {
        "markdown": md_path,
        "html": html_path,
        "outline_source": outline.get("source", "heuristic"),
        "section_count": len(outline.get("sections", [])),
        "max_sections": MINDMAP_MAX_SECTIONS,
    }
