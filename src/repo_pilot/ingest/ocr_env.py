"""探测本机 Tesseract，供 PDF OCR 复检使用。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

_CANDIDATES = [
    Path(r"E:\tools\TesseractOCR\tesseract.exe"),
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
]


def find_tesseract() -> str | None:
    env = os.environ.get("TESSERACT_CMD") or os.environ.get("TESSERACT_PATH")
    if env and Path(env).exists():
        return env
    which = shutil.which("tesseract")
    if which:
        return which
    for p in _CANDIDATES:
        if p and p.exists():
            return str(p)
    return None


def configure_ocr() -> dict:
    """
    尝试配置 pytesseract / 环境。
    返回 {available, cmd, error?}
    """
    cmd = find_tesseract()
    if not cmd:
        return {"available": False, "cmd": None, "error": "未找到 tesseract 可执行文件"}
    os.environ.setdefault("TESSDATA_PREFIX", str(Path(cmd).parent / "tessdata"))
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = cmd
    except ImportError:
        # PyMuPDF get_textpage_ocr 仍可能直接调 tesseract
        pass
    return {"available": True, "cmd": cmd}
