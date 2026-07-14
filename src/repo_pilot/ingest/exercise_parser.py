"""习题结构化抽取（md/txt/docx/pdf 规则 + 启发式）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# 题号：1. / 1、 / （1） / 【1】 / 一、
Q_START_RE = re.compile(
    r"(?m)^(?:【?\s*(\d{1,3})\s*】?|（\s*(\d{1,3})\s*）|\(\s*(\d{1,3})\s*\)|"
    r"([一二三四五六七八九十]+))\s*[\.、\.\)］\]]\s*(.+)$"
)
CHOICE_RE = re.compile(
    r"(?m)^(?:【?\s*(\d{1,3})\s*】?|（\s*(\d{1,3})\s*）|\(\s*(\d{1,3})\s*\))\s*[\.、\.\)］\]]\s*(.+)"
)
OPTION_RE = re.compile(r"(?m)^([A-Da-d])[\.、\.\)］\]]\s*(.+)$")
ANSWER_RE = re.compile(
    r"(?im)^(?:答案|参考答案|正确答案|标准答案|Answer)\s*[:：]\s*(.+)$"
)
# PDF/OCR 偶发「答案」与正文同行
ANSWER_INLINE_RE = re.compile(
    r"(?:答案|参考答案|正确答案|Answer)\s*[:：]\s*([^\n]{1,80})"
)
EXPLAIN_RE = re.compile(r"(?im)^(?:解析|分析|Explanation)\s*[:：]\s*(.+)$")
CHAPTER_RE = re.compile(r"(?m)^(?:第?[一二三四五六七八九十\d]+[章节]|Chapter\s*\d+)[^\n]{0,40}")


def _read_text_file(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        try:
            from docx import Document

            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception:
            return ""
    if suf == ".pdf":
        from repo_pilot.ingest.pdf_parser import pdf_to_text

        return pdf_to_text(path, ocr_enabled=False)
    return path.read_text(encoding="utf-8", errors="ignore")


def _guess_type(stem: str, options: list[str]) -> str:
    if options:
        return "choice"
    if "____" in stem or "（  ）" in stem or "(  )" in stem or "填空" in stem:
        return "blank"
    if len(stem) > 120 or any(k in stem for k in ("论述", "简答", "分析题", "大题", "证明")):
        return "essay"
    return "short"


def _guess_origin(path: Path) -> str:
    p = str(path).lower()
    if any(k in p for k in ("真题", "往年", "试卷", "exam", "midterm", "final")):
        return "past_exam"
    if any(k in p for k in ("习题", "作业", "课后", "homework", "练习", "exercise")):
        return "homework"
    return "homework"


def _split_blocks(raw: str) -> list[str]:
    """按题号切块；兼容 PDF 行粘连后的题号。"""
    # 统一换行
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    # 在「行中题号」前插入换行：如 ...。2. 题目
    text = re.sub(r"([。；！？\n])\s*((?:【?\d{1,3}】?|[（(]\d{1,3}[）)]))\s*[\.、]", r"\1\n\2.", text)
    parts = re.split(
        r"\n(?=(?:【?\d{1,3}】?|[（(]\d{1,3}[）)]|[一二三四五六七八九十]+)\s*[\.、\.\)］\]])",
        text,
    )
    return [p.strip() for p in parts if p.strip()]


def _parse_stem_line(block: str) -> str | None:
    first = block.split("\n", 1)[0].strip()
    m = CHOICE_RE.match(first) or Q_START_RE.match(first)
    if m:
        return (m.group(m.lastindex) or "").strip()  # type: ignore[arg-type]
    # 宽松：整段以数字题号开头
    m2 = re.match(r"^\s*(?:【?\d{1,3}】?|[（(]\d{1,3}[）)])\s*[\.、\.\)］\]]\s*(.+)", block, re.S)
    if m2:
        stem = m2.group(1).strip()
        # 截到第一个选项前
        stem = re.split(r"\n[A-Da-d][\.、]", stem, maxsplit=1)[0].strip()
        return stem
    return None


def _detect_chapter(raw: str, path: Path) -> str:
    m = CHAPTER_RE.search(raw[:800])
    if m:
        return m.group(0).strip()[:40]
    name = path.stem
    m2 = re.search(r"(第?[一二三四五六七八九十\d]+[章节])", name)
    return m2.group(1) if m2 else ""


def parse_exercises(path: Path) -> list[dict[str, Any]]:
    """从单个文件抽取题目列表。"""
    raw = _read_text_file(path)
    if not raw.strip():
        return []

    origin = _guess_origin(path)
    rel = path.name
    chapter = _detect_chapter(raw, path)
    blocks = _split_blocks(raw)
    questions: list[dict[str, Any]] = []
    qidx = 0
    seen_stems: set[str] = set()

    for block in blocks:
        if len(block) < 8:
            continue
        stem = _parse_stem_line(block)
        if not stem or len(stem) < 4:
            continue
        # 去重（PDF 页眉重复）
        key = re.sub(r"\s+", "", stem)[:80]
        if key in seen_stems:
            continue
        seen_stems.add(key)

        options = []
        for om in OPTION_RE.finditer(block):
            options.append(f"{om.group(1).upper()}. {om.group(2).strip()}")
        answer = ""
        am = ANSWER_RE.search(block) or ANSWER_INLINE_RE.search(block)
        if am:
            answer = am.group(1).strip()
            # 去掉尾部解析残留
            answer = re.split(r"(?:解析|分析)\s*[:：]", answer, maxsplit=1)[0].strip()
        explanation = ""
        em = EXPLAIN_RE.search(block)
        if em:
            explanation = em.group(1).strip()

        qtype = _guess_type(stem, options)
        qidx += 1
        questions.append(
            {
                "id": f"{rel}#q{qidx}",
                "source_path": rel,
                "chapter": chapter,
                "type": qtype,
                "stem": stem[:2000],
                "options": options,
                "answer": answer,
                "explanation": explanation,
                "priority": 100 if origin == "past_exam" else 80,
                "origin": origin,
                "raw_block": block[:2000],
            }
        )
    return questions
