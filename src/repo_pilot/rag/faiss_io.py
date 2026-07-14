"""FAISS 读写：规避 Windows 上非 ASCII 路径导致 C API 打不开文件。"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import faiss


def _needs_ascii_bridge(path: Path) -> bool:
    try:
        str(path).encode("ascii")
        return False
    except UnicodeEncodeError:
        return True


def write_index(index: faiss.Index, path: Path | str) -> None:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    target = str(dest.resolve())
    try:
        faiss.write_index(index, target)
        if dest.exists() and dest.stat().st_size > 0:
            return
    except Exception:
        pass

    # 回退：写到纯 ASCII 临时目录再复制（解决中文科目路径）
    with tempfile.TemporaryDirectory(prefix="rp_faiss_") as td:
        tmp = Path(td) / "faiss.index"
        faiss.write_index(index, str(tmp))
        shutil.copy2(tmp, dest)


def read_index(path: Path | str) -> faiss.Index:
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(src)
    target = str(src.resolve())
    try:
        return faiss.read_index(target)
    except Exception:
        if not _needs_ascii_bridge(src):
            raise
        with tempfile.TemporaryDirectory(prefix="rp_faiss_") as td:
            tmp = Path(td) / "faiss.index"
            shutil.copy2(src, tmp)
            return faiss.read_index(str(tmp))
