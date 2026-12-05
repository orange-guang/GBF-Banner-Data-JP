#!/usr/bin/env python3
"""
从 hyw-ell/GBF-Banner-Data 同步卡池，并利用 data/item_index.json 为每个物品补全
jpname 与 character_jp，输出兼容结构的日英双语卡池数据库到 data/banners/ 与 data/directory.json。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
BANNERS_DIR = DATA_DIR / "banners"
DIR_PATH = DATA_DIR / "directory.json"
INDEX_PATH = DATA_DIR / "item_index.json"

HYWELL_BASES = (
    "https://raw.githubusercontent.com/hyw-ell/GBF-Banner-Data/main",
    "https://hyw-ell.github.io/GBF-Banner-Data",
)
_JST = timezone(timedelta(hours=9))


def _fetch_json(url: str, proxy: str = "", timeout: float = 25.0) -> Any:
    handlers = []
    if proxy:
        handlers.append(ProxyHandler({"http": proxy, "https": proxy}))
    opener = build_opener(*handlers)
    req = Request(
        url,
        headers={
            "User-Agent": "GBF-Banner-Data-JP/1.0",
            "Accept": "application/json",
        },
    )
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _parse_ts(raw: Any) -> Optional[datetime]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        v = float(raw) / (1000.0 if float(raw) > 1e11 else 1.0)
        return datetime.fromtimestamp(v, tz=_JST)
    s = str(raw).strip()
    if s.isdigit():
        v = float(s) / (1000.0 if float(s) > 1e11 else 1.0)
        return datetime.fromtimestamp(v, tz=_JST)
    for fmt in ("%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=_JST)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(_JST) if dt.tzinfo else dt.replace(tzinfo=_JST)
    except Exception:
        pass
    s_clean = re.sub(r"\s*\([^)]*\)", "", s).strip()
    m = re.match(
        r"^(?:12\s+noon|(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?))?\s*,?\s*([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$",
        s_clean,
        flags=re.I,
    )
    if m:
        mon_map = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }
        mon = mon_map.get(m.group(4)[:3].lower())
        if mon:
            hh = 12 if "noon" in s_clean.lower() else int(m.group(1) or 12)
            mm = int(m.group(2) or 0)
            ap = (m.group(3) or "").lower().replace(".", "")
            if ap == "pm" and hh < 12:
                hh += 12
            elif ap == "am" and hh == 12:
                hh = 0
            try:
                return datetime(int(m.group(6)), mon, int(m.group(5)), hh, mm, tzinfo=_JST)
            except ValueError:
                return None
    return None


def _load_item_index() -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    if not INDEX_PATH.is_file():
        return {}, {}
    try:
        raw = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            items = raw.get("items") if isinstance(raw.get("items"), dict) else {}
            chars = raw.get("characters") if isinstance(raw.get("characters"), dict) else {}
            return items, chars
    except Exception:
        pass
    return {}, {}


def _load_local_directory() -> list[dict[str, Any]]:
    if not DIR_PATH.is_file():
        return []
    try:
        raw = json.loads(DIR_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [x for x in raw if isinstance(x, dict)]
    except Exception:
        pass
    return []


def _enrich_banner(
    body: dict[str, Any],
    item_index: dict[str, dict[str, Any]],
    char_map: dict[str, str],
) -> dict[str, Any]:
    out = dict(body)
    enriched_items = []
    for it in (body.get("items") or []):
        if not isinstance(it, dict):
            continue
        item = dict(it)
        rid = str(item.get("id") or "").strip()
        meta = item_index.get(rid)
        if meta:
            if meta.get("jpname") and not item.get("jpname"):
                item["jpname"] = meta["jpname"]
            if meta.get("character_jp") and not item.get("character_jp"):
                item["character_jp"] = meta["character_jp"]
            if meta.get("enname") and not item.get("name"):
                item["name"] = meta["enname"]
        ch_en = str(item.get("character") or "").strip().lower()
        if ch_en and not item.get("character_jp") and ch_en in char_map:
            item["character_jp"] = char_map[ch_en]
        enriched_items.append(item)
    out["items"] = enriched_items
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync banners from hyw-ell/GBF-Banner-Data and enrich with jpname")
    ap.add_argument("--days", type=int, default=45, help="Only sync banners within recent N days (default: 45)")
    ap.add_argument("--all", action="store_true", help="Sync all banners in directory.json")
    ap.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or "")
    args = ap.parse_args()

    item_index, char_map = _load_item_index()
    print(f"[index] loaded {len(item_index)} items, {len(char_map)} characters from item_index.json")

    remote_dir = None
    active_base = HYWELL_BASES[0]
    for base in HYWELL_BASES:
        try:
            remote_dir = _fetch_json(f"{base}/directory.json", proxy=args.proxy)
            if isinstance(remote_dir, list) and remote_dir:
                active_base = base
                break
        except (HTTPError, URLError, OSError, ValueError) as e:
            print(f"[warn] fetch directory from {base} failed: {e}", file=sys.stderr)
    if not isinstance(remote_dir, list) or not remote_dir:
        print("[error] failed to fetch remote directory.json", file=sys.stderr)
        return 1

    cutoff = datetime.now(_JST) - timedelta(days=max(1, args.days))
    existing_dir = _load_local_directory()
    dir_by_path: dict[str, dict[str, Any]] = {
        str(e.get("path")): e for e in existing_dir if e.get("path")
    }

    synced = 0
    for entry in remote_dir:
        if not isinstance(entry, dict) or not entry.get("path"):
            continue
        es = _parse_ts(entry.get("start") or entry.get("startTime") or entry.get("date"))
        ee = _parse_ts(entry.get("end") or entry.get("endTime"))
        if not args.all and es is not None and (ee or es) < cutoff:
            continue

        rel_path = str(entry["path"]).lstrip("/")
        local_rel = f"/banners/{rel_path}"
        target_file = DATA_DIR / "banners" / Path(rel_path)

        try:
            body = _fetch_json(f"{active_base}/{rel_path}", proxy=args.proxy)
        except (HTTPError, URLError, OSError, ValueError) as e:
            print(f"[warn] fetch {rel_path} failed: {e}", file=sys.stderr)
            continue
        if not isinstance(body, dict) or "info" not in body or "items" not in body:
            continue

        enriched = _enrich_banner(body, item_index, char_map)
        # 兼容 hyw-ell 的 info["key"] 与实机接口的 info["random_key"]，保证官方卡池横幅图可直出
        prev_entry = dir_by_path.get(local_rel) or {}
        resolved_rkey = str(
            enriched["info"].get("random_key")
            or enriched["info"].get("key")
            or prev_entry.get("random_key")
            or ""
        ).strip()
        if resolved_rkey:
            enriched["info"]["random_key"] = resolved_rkey

        target_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = target_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target_file)

        info = enriched.get("info") or {}
        dr = info.get("drawRates") or {}
        dir_by_path[local_rel] = {
            "id": str(info.get("id") or entry.get("id") or target_file.stem),
            "random_key": resolved_rkey,
            "name": str(info.get("name") or entry.get("name") or ""),
            "start": str(info.get("start") or entry.get("start") or ""),
            "end": str(info.get("end") or entry.get("end") or ""),
            "ssr_rate": str(dr.get("SS Rare") or ""),
            "path": local_rel,
            "source": prev_entry.get("source") or "hyw-ell+jp",
        }
        synced += 1

    # 按 start 时间降序排列写入 data/directory.json
    merged_dir = list(dir_by_path.values())
    merged_dir.sort(
        key=lambda e: (_parse_ts(e.get("start")) or datetime(1970, 1, 1, tzinfo=_JST)).timestamp(),
        reverse=True,
    )
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = DIR_PATH.with_suffix(".tmp")
    tmp_dir.write_text(json.dumps(merged_dir, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_dir, DIR_PATH)
    print(f"[done] synced {synced} banners, directory total = {len(merged_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
