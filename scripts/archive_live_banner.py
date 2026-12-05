#!/usr/bin/env python3
"""
将游戏实机日文卡池 JSON（标准 bannerData 格式，含 info + items + random_key）
归档到 data/banners/{YYYY}/{MM}/{id}.json，并自动增量更新 directory.json 与 item_index.json。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DIR_PATH = DATA_DIR / "directory.json"
INDEX_PATH = DATA_DIR / "item_index.json"
_JST = timezone(timedelta(hours=9))


def archive_banner_dict(banner: dict[str, Any]) -> Path:
    info = banner.get("info") or {}
    items = banner.get("items") or []
    bid = str(info.get("id") or "").strip()
    if not bid:
        raise ValueError("banner.info.id is required")

    now_jst = datetime.now(_JST)
    start_str = str(info.get("start") or "")
    yr, mo = now_jst.strftime("%Y"), now_jst.strftime("%m")
    for fmt in ("%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(start_str[:16], fmt)
            yr, mo = dt.strftime("%Y"), dt.strftime("%m")
            break
        except ValueError:
            continue

    rel_path = f"/banners/{yr}/{mo}/{bid}.json"
    out_file = DATA_DIR / "banners" / yr / mo / f"{bid}.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(banner, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out_file)

    # 1. 更新 directory.json
    existing_dir: list[dict[str, Any]] = []
    if DIR_PATH.is_file():
        try:
            raw = json.loads(DIR_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                existing_dir = [x for x in raw if isinstance(x, dict)]
        except Exception:
            pass
    dr = info.get("drawRates") or {}
    entry = {
        "id": bid,
        "random_key": str(info.get("random_key") or ""),
        "name": str(info.get("name") or ""),
        "start": start_str,
        "end": str(info.get("end") or ""),
        "ssr_rate": str(dr.get("SS Rare") or ""),
        "path": rel_path,
        "source": "live_jp",
    }
    filtered = [e for e in existing_dir if str(e.get("id")) != bid and str(e.get("path")) != rel_path]
    filtered.insert(0, entry)
    tmp_dir = DIR_PATH.with_suffix(".tmp")
    tmp_dir.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_dir, DIR_PATH)

    # 2. 增量补全 item_index.json 中的日文名
    idx_items: dict[str, dict[str, Any]] = {}
    if INDEX_PATH.is_file():
        try:
            raw_idx = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
            if isinstance(raw_idx, dict) and isinstance(raw_idx.get("items"), dict):
                idx_items = raw_idx["items"]
        except Exception:
            pass
    for it in items:
        if not isinstance(it, dict) or it.get("rarity") != "SS Rare":
            continue
        rid = str(it.get("id") or "").strip()
        if not rid or not rid.isdigit():
            continue
        prev = idx_items.get(rid) or {}
        jp_name = str(it.get("jpname") or it.get("name") or prev.get("jpname") or "").strip()
        jp_char = str(it.get("character_jp") or it.get("character") or prev.get("character_jp") or "").strip()
        row = dict(prev)
        row.update({
            "id": rid,
            "type": str(it.get("type") or prev.get("type") or "Weapon").strip(),
            "rarity": "SS Rare",
            "jpname": jp_name,
            "enname": str(prev.get("enname") or ""),
            "character_jp": jp_char,
            "character_en": str(prev.get("character_en") or ""),
        })
        idx_items[rid] = row
    idx_payload = {
        "version": "1.0",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(idx_items),
        "items": dict(sorted(idx_items.items())),
    }
    tmp_idx = INDEX_PATH.with_suffix(".tmp")
    tmp_idx.write_text(json.dumps(idx_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_idx, INDEX_PATH)
    return out_file


def main() -> int:
    ap = argparse.ArgumentParser(description="Archive a live Japanese GBF banner JSON into data/")
    ap.add_argument("banner_json", help="Path to banner JSON file")
    args = ap.parse_args()
    data = json.loads(Path(args.banner_json).read_text(encoding="utf-8"))
    out = archive_banner_dict(data)
    print(f"[done] archived to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
