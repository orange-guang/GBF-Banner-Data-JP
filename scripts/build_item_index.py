#!/usr/bin/env python3
"""
从 gbf.wiki Cargo 拉取全量 SSR 武器、召唤石、角色日英对照表，写入 data/item_index.json。
仅使用 Python 标准库（urllib），支持 --proxy 与增量合并。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
INDEX_PATH = DATA_DIR / "item_index.json"
CARGO_ENDPOINT = "https://gbf.wiki/index.php?title=Special:CargoExport"


def _fetch_json(url: str, proxy: str = "", timeout: float = 25.0) -> Any:
    handlers = []
    if proxy:
        handlers.append(ProxyHandler({"http": proxy, "https": proxy}))
    opener = build_opener(*handlers)
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GBF-Banner-Data-JP/1.0",
            "Accept": "application/json",
        },
    )
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def fetch_cargo_all(
    table: str,
    fields: str,
    where: str,
    *,
    proxy: str = "",
    page_size: int = 500,
    max_pages: int = 20,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(max_pages):
        params = {
            "tables": table,
            "fields": fields,
            "where": where,
            "limit": str(page_size),
            "offset": str(page * page_size),
            "format": "json",
        }
        url = f"{CARGO_ENDPOINT}&{urlencode(params)}"
        chunk = _fetch_json(url, proxy=proxy)
        if not isinstance(chunk, list) or not chunk:
            break
        rows.extend(r for r in chunk if isinstance(r, dict))
        if len(chunk) < page_size:
            break
        time.sleep(0.35)
    return rows


def load_existing() -> dict[str, dict[str, Any]]:
    if not INDEX_PATH.is_file():
        return {}
    try:
        raw = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("items"), dict):
            return dict(raw["items"])
    except Exception:
        pass
    return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/update data/item_index.json from gbf.wiki Cargo")
    ap.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or "")
    args = ap.parse_args()

    items = load_existing()
    before_count = len(items)

    # 1. Characters (for weapon -> character jpname mapping via recruit_weapon or name)
    char_by_en: dict[str, str] = {}
    char_by_id: dict[str, tuple[str, str]] = {}
    try:
        chars = fetch_cargo_all(
            "characters",
            "id,name,jpname",
            "rarity='SSR'",
            proxy=args.proxy,
        )
        print(f"[cargo] characters SSR fetched: {len(chars)}")
        for c in chars:
            cid = str(c.get("id") or "").strip()
            en = str(c.get("name") or "").strip()
            jp = str(c.get("jpname") or "").strip()
            if en and jp:
                char_by_en[en.lower()] = jp
            if cid:
                char_by_id[cid] = (en, jp)
    except (HTTPError, URLError, OSError, ValueError) as e:
        print(f"[warn] characters fetch failed: {e}", file=sys.stderr)

    # 2. Weapons (SSR)
    try:
        weapons = fetch_cargo_all(
            "weapons",
            "id,name,jpname,type",
            "rarity='SSR'",
            proxy=args.proxy,
        )
        print(f"[cargo] weapons SSR fetched: {len(weapons)}")
        for w in weapons:
            wid = str(w.get("id") or "").strip()
            if not wid or not wid.isdigit():
                continue
            en = str(w.get("name") or "").strip()
            jp = str(w.get("jpname") or "").strip()
            prev = items.get(wid) or {}
            row = dict(prev)
            row.update({
                "id": wid,
                "type": str(w.get("type") or prev.get("type") or "Weapon").strip(),
                "rarity": "SS Rare",
                "jpname": jp or str(prev.get("jpname") or ""),
                "enname": en or str(prev.get("enname") or ""),
                "character_jp": str(prev.get("character_jp") or ""),
                "character_en": str(prev.get("character_en") or ""),
            })
            items[wid] = row
    except (HTTPError, URLError, OSError, ValueError) as e:
        print(f"[warn] weapons fetch failed: {e}", file=sys.stderr)

    # 3. Summons (SSR)
    try:
        summons = fetch_cargo_all(
            "summons",
            "id,name,jpname",
            "rarity='SSR'",
            proxy=args.proxy,
        )
        print(f"[cargo] summons SSR fetched: {len(summons)}")
        for s in summons:
            sid = str(s.get("id") or "").strip()
            if not sid or not sid.isdigit():
                continue
            en = str(s.get("name") or "").strip()
            jp = str(s.get("jpname") or "").strip()
            prev = items.get(sid) or {}
            row = dict(prev)
            row.update({
                "id": sid,
                "type": "Summon",
                "rarity": "SS Rare",
                "jpname": jp or str(prev.get("jpname") or ""),
                "enname": en or str(prev.get("enname") or ""),
                "character_jp": "",
                "character_en": "",
            })
            items[sid] = row
    except (HTTPError, URLError, OSError, ValueError) as e:
        print(f"[warn] summons fetch failed: {e}", file=sys.stderr)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": "1.0",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(items),
        "characters": dict(sorted(char_by_en.items())),
        "items": dict(sorted(items.items())),
    }
    tmp = INDEX_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, INDEX_PATH)
    print(f"[done] item_index.json saved: {before_count} -> {len(items)} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
