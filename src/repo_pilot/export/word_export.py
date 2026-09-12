"""导出详细 / 精简两份 Word 复习总结。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Pt, RGBColor

from repo_pilot.export.outline import build_outline
from repo_pilot.subject_paths import sanitize_subject, subject_outputs


def _set_run_font(run, size_pt: float = 11, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.font.name = "微软雅黑"
    if color is not None:
        run.font.color.rgb = color
    # 东亚字体
    r = run._element
    rPr = r.get_or_add_rPr()
    from docx.oxml.ns import qn

    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:eastAsia"), "微软雅黑")


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        _set_run_font(run, size_pt=16 if level == 1 else 13, bold=True)


def _add_para(doc: Document, text: str, *, bold: bool = False, size: float = 11) -> None:
    p = doc.add_paragraph()
    run = p.add_run(text)
    _set_run_font(run, size_pt=size, bold=bold)


def _add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        run = p.add_run(item)
        _set_run_font(run, size_pt=11)


def _meta_lines(state_meta: dict[str, Any]) -> list[str]:
    lines = [
        f"科目：{state_meta.get('subject', '')}",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ]
    if state_meta.get("review_start") and state_meta.get("exam_date"):
        lines.append(f"复习周期：{state_meta['review_start']} → {state_meta['exam_date']}")
    if state_meta.get("corpus_path"):
        lines.append(f"资料：{state_meta['corpus_path']}")
    return lines


def _add_learning_snapshot(doc: Document, state_meta: dict[str, Any]) -> None:
    knowledge = state_meta.get("knowledge_state") or {}
    wrongs = [w for w in (state_meta.get("wrong_book") or []) if not w.get("resolved")]
    if not knowledge and not wrongs:
        return
    _add_heading(doc, "个性化学习状态", level=1)
    weak = sorted(knowledge.items(), key=lambda pair: float(pair[1].get("mastery", 1.0)))[:5]
    if weak:
        _add_heading(doc, "薄弱知识点", level=2)
        _add_bullets(
            doc,
            [
                f"{name}：掌握度 {float(item.get('mastery', 0)):.0%}，下次复习 {item.get('next_review_due', '未安排')}"
                for name, item in weak
            ],
        )
    if wrongs:
        _add_heading(doc, "待复习错题", level=2)
        _add_bullets(
            doc,
            [f"{w.get('stem', '')[:80]}（{w.get('error_reason_label', '未归因')}）" for w in wrongs[:10]],
        )


def _write_detailed(path: Path, outline: dict[str, Any], state_meta: dict[str, Any]) -> None:
    doc = Document()
    title = doc.add_paragraph()
    title.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    run = title.add_run(f"{outline['subject']} · 详细复习总结")
    _set_run_font(run, size_pt=20, bold=True, color=RGBColor(0x1A, 0x3A, 0x5C))

    for line in _meta_lines(state_meta):
        _add_para(doc, line, size=10)

    _add_para(doc, "说明：按本地资料分节整理，含要点与原文摘录，适合系统复习。", size=10)
    _add_learning_snapshot(doc, state_meta)

    if not outline.get("sections"):
        _add_para(doc, "暂无索引内容。请先 /setup 或 /reindex。")
    else:
        for i, sec in enumerate(outline["sections"], 1):
            _add_heading(doc, f"{i}. {sec['title']}", level=1)
            if sec.get("source"):
                _add_para(doc, f"来源：{sec['source']}", size=9)
            _add_heading(doc, "要点", level=2)
            _add_bullets(doc, sec.get("bullets_detailed") or [])
            body = sec.get("body") or []
            if body:
                _add_heading(doc, "摘录", level=2)
                for para in body:
                    _add_para(doc, para)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


def _write_concise(path: Path, outline: dict[str, Any], state_meta: dict[str, Any]) -> None:
    doc = Document()
    title = doc.add_paragraph()
    title.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    run = title.add_run(f"{outline['subject']} · 精简复习总结")
    _set_run_font(run, size_pt=18, bold=True, color=RGBColor(0x1A, 0x3A, 0x5C))

    for line in _meta_lines(state_meta):
        _add_para(doc, line, size=10)

    _add_para(doc, "说明：每节仅保留少量关键句，适合考前突击。", size=10)
    _add_learning_snapshot(doc, state_meta)

    if not outline.get("sections"):
        _add_para(doc, "暂无索引内容。请先 /setup 或 /reindex。")
    else:
        for i, sec in enumerate(outline["sections"], 1):
            _add_heading(doc, f"{i}. {sec['title']}", level=1)
            _add_bullets(doc, sec.get("bullets_concise") or [])

        # 考前自检清单
        _add_heading(doc, "考前自检", level=1)
        checklist = []
        for sec in outline["sections"]:
            for b in (sec.get("bullets_mindmap") or [])[:1]:
                checklist.append(f"能否口述：{sec['title']} — {b}")
        if not checklist:
            checklist = ["对照各节标题，口头复述核心概念"]
        _add_bullets(doc, checklist)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


def export_word(
    subject: str,
    *,
    state_meta: dict[str, Any] | None = None,
    use_llm: bool = True,
) -> dict[str, Path]:
    """
    生成两份 Word，写入 outputs/{科目}/。
    返回 {"detailed": Path, "concise": Path, "outline_source": ...}
    """
    outline = build_outline(subject, use_llm=use_llm)
    meta = {"subject": subject, **(state_meta or {})}
    out_dir = subject_outputs(subject)
    safe = sanitize_subject(subject)
    detailed = out_dir / f"{safe}_详细总结.docx"
    concise = out_dir / f"{safe}_精简总结.docx"
    _write_detailed(detailed, outline, meta)
    _write_concise(concise, outline, meta)
    return {
        "detailed": detailed,
        "concise": concise,
        "outline_source": outline.get("source", "heuristic"),
        "section_count": len(outline.get("sections", [])),
    }
