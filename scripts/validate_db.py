#!/usr/bin/env python3
"""校验 GBF-Banner-Data-JP 数据完整性与日文名覆盖率。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DIR_PATH = DATA_DIR / "directory.json"
INDEX_PATH = DATA_DIR / "item_index.json"


def main() -> int:
    errors: list[str] = []

    if not INDEX_PATH.is_file():
        errors.append("missing data/item_index.json")
        idx_count = 0
        idx_jp = 0
    else:
        idx = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        items = idx.get("items") or {}
        idx_count = len(items)
        idx_jp = sum(1 for v in items.values() if isinstance(v, dict) and v.get("jpname"))

    if not DIR_PATH.is_file():
        errors.append("missing data/directory.json")
        dir_list = []
    else:
        dir_list = json.loads(DIR_PATH.read_text(encoding="utf-8"))
        if not isinstance(dir_list, list):
            errors.append("directory.json is not a list")
            dir_list = []

    total_ssr = 0
    total_ssr_jp = 0
    for e in dir_list:
        rel = str(e.get("path") or "").lstrip("/")
        fp = DATA_DIR / Path(rel)
        if not fp.is_file():
            errors.append(f"missing banner file: {rel}")
            continue
        body = json.loads(fp.read_text(encoding="utf-8"))
        if "info" not in body or "items" not in body:
            errors.append(f"invalid banner schema: {rel}")
            continue
        for it in body["items"]:
            if isinstance(it, dict) and it.get("rarity") == "SS Rare":
                total_ssr += 1
                if it.get("jpname"):
                    total_ssr_jp += 1

    print(f"item_index: {idx_count} items ({idx_jp} with jpname)")
    print(f"directory:  {len(dir_list)} banners")
    if total_ssr > 0:
        print(f"banner SSR jpname coverage: {total_ssr_jp}/{total_ssr} ({total_ssr_jp / total_ssr * 100:.1f}%)")
    if errors:
        for err in errors[:20]:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1
    print("VALIDATION_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
