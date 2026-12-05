#!/usr/bin/env python3
"""
从 gbf.huijiwiki.com 拉取 3 张官方结构化 .tabx 总表：
  - Data:武器列表.tabx
  - Data:召唤石列表.tabx
  - Data:角色列表.tabx
按 id 精确融合进 data/item_index.json，补全每个 SSR 武器/召唤的：
  zhname, character_zh, element(火/水/土/风/光/暗), variant(普池/LM/泳装/浴衣/万圣/圣诞/情人节/十二神将), aliases[]。
"""
from __future__ import annotations

import argparse
import json
import os
import re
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
HUIJI_API = "https://gbf.huijiwiki.com/api.php"

_ELEM_MAP = {1: "火", 2: "水", 3: "土", 4: "风", 5: "光", 6: "暗"}
_EMOJI_STRIP_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u200D\uFE0F]+"
)


def _fetch_tabx_batch(titles: list[str], proxy: str = "", timeout: float = 35.0) -> dict[str, tuple[list[str], list[list[Any]]]]:
    handlers = [ProxyHandler({"http": proxy, "https": proxy} if proxy else {})]
    opener = build_opener(*handlers)
    url = HUIJI_API + "?" + urlencode({
        "action": "query",
        "titles": "|".join(titles),
        "prop": "revisions",
        "rvprop": "content",
        "rvslots": "main",
        "format": "json",
    })
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Referer": "https://gbf.huijiwiki.com/",
            "Accept": "application/json",
        },
    )
    with opener.open(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="replace"))
    out: dict[str, tuple[list[str], list[list[Any]]]] = {}
    for page in ((raw.get("query") or {}).get("pages") or {}).values():
        title = str(page.get("title") or "")
        revs = page.get("revisions") or []
        if not title or not revs:
            continue
        content = json.loads(revs[0]["slots"]["main"]["*"])
        fields = [str(f["name"]) for f in content["schema"]["fields"]]
        rows = content.get("data") or []
        out[title] = (fields, rows)
    return out


def _row_dict(fields: list[str], row: list[Any]) -> dict[str, Any]:
    return {fields[i]: row[i] for i in range(min(len(fields), len(row)))}


def _split_aliases(*raw_vals: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for rv in raw_vals:
        if rv is None:
            continue
        s = str(rv).strip()
        if not s:
            continue
        for part in re.split(r"[;；,，、/|]+", s):
            cleaned = _EMOJI_STRIP_RE.sub("", part).strip()
            # 过滤单字高频干扰词与过长描述
            if len(cleaned) < 2 or len(cleaned) > 32:
                continue
            low = cleaned.lower()
            if low not in seen:
                seen.add(low)
                out.append(cleaned)
    return out


def _infer_variant(tag_title: str, category: str, series_name: str) -> str:
    hay = f"{tag_title} {category} {series_name}"
    if any(k in hay for k in ("圣诞", "圣夜", "Holiday", "クリスマス")):
        return "圣诞"
    if any(k in hay for k in ("泳装", "水着", "Summer")):
        return "泳装"
    if any(k in hay for k in ("浴衣", "Yukata")):
        return "浴衣"
    if any(k in hay for k in ("万圣", "Halloween", "ハロウィン")):
        return "万圣"
    if any(k in hay for k in ("情人节", "情", "Valentine", "バレンタイン")):
        return "情人节"
    if any(k in hay for k in ("十二神将", "神将", "12 Generals")):
        return "十二神将"
    if any(k in hay for k in ("リミテッド", "Grand", "LM", "限定", "百六", "Fes")):
        return "LM"
    return "普池"


def main() -> int:
    ap = argparse.ArgumentParser(description="Merge HuijiWiki Chinese names & nicknames into data/item_index.json")
    ap.add_argument("--proxy", default="", help="Optional HTTP proxy (leave empty for direct CN access)")
    args = ap.parse_args()

    # 加载已有 item_index.json
    if INDEX_PATH.is_file():
        doc = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    else:
        doc = {"version": "1.0", "items": {}, "characters": {}}
    items: dict[str, dict[str, Any]] = dict(doc.get("items") or {})
    characters_map: dict[str, str] = dict(doc.get("characters") or {})

    # 一次性批量拉取 3 张 .tabx 表（单次 HTTP 请求，避免频控）
    try:
        tables = _fetch_tabx_batch(
            ["Data:角色列表.tabx", "Data:武器列表.tabx", "Data:召唤石列表.tabx"],
            proxy=args.proxy,
        )
    except (HTTPError, URLError, OSError, ValueError) as e:
        print(f"[error] fetch HuijiWiki tabx batch failed: {e}", file=sys.stderr)
        return 1

    c_fields, c_rows = tables.get("Data:角色列表.tabx", ([], []))
    w_fields, w_rows = tables.get("Data:武器列表.tabx", ([], []))
    s_fields, s_rows = tables.get("Data:召唤石列表.tabx", ([], []))
    if not c_rows or not w_rows or not s_rows:
        print(f"[error] incomplete tabx batch: chars={len(c_rows)} weapons={len(w_rows)} summons={len(s_rows)}", file=sys.stderr)
        return 1

    char_by_id: dict[str, dict[str, Any]] = {}
    for row in c_rows:
        r = _row_dict(c_fields, row)
        cid = str(r.get("id") or "").strip()
        if not cid:
            continue
        name_chs = str(r.get("name_chs") or "").strip()
        tag_title = str(r.get("tag_title") or "").strip()
        name_jp = str(r.get("name_jp") or "").strip()
        name_en = str(r.get("name_en") or "").strip()
        elem_code = r.get("element")
        elem_zh = _ELEM_MAP.get(int(elem_code), "") if str(elem_code or "").isdigit() else ""
        variant = _infer_variant(tag_title, str(r.get("category") or ""), str(r.get("series_name") or ""))
        aliases = _split_aliases(name_chs, tag_title, r.get("nickname"), r.get("search_nickname"))
        char_by_id[cid] = {
            "name_chs": name_chs,
            "tag_title": tag_title,
            "name_jp": name_jp,
            "name_en": name_en,
            "element": elem_zh,
            "variant": variant,
            "aliases": aliases,
        }
        if name_en and name_jp:
            characters_map.setdefault(name_en.lower(), name_jp)
    print(f"[huiji] characters loaded: {len(char_by_id)}")

    # 2. 融合 SSR 武器

    w_merged = 0
    for row in w_rows:
        r = _row_dict(w_fields, row)
        if str(r.get("rarity") or "") != "4":
            continue
        wid = str(r.get("id") or "").strip()
        if not wid or not wid.isdigit():
            continue
        prev = dict(items.get(wid) or {})
        zh = str(r.get("name_chs") or "").strip()
        jp = str(r.get("name_jp") or prev.get("jpname") or "").strip()
        en = str(r.get("name_en") or prev.get("enname") or "").strip()
        elem_code = r.get("element")
        elem_zh = _ELEM_MAP.get(int(elem_code), "") if str(elem_code or "").isdigit() else ""

        unlock_raw = str(r.get("unlock_char") or "").strip()
        c_info = char_by_id.get(unlock_raw)
        ch_zh = ""
        ch_jp = str(prev.get("character_jp") or "")
        ch_en = str(prev.get("character_en") or "")
        variant = _infer_variant(str(r.get("tag_title") or ""), str(r.get("category") or ""), str(r.get("series_name") or ""))
        extra_aliases = _split_aliases(zh, r.get("tag_title"), r.get("nickname"), r.get("search_nickname"))
        if c_info:
            ch_zh = c_info["tag_title"] or c_info["name_chs"]
            if not ch_jp:
                ch_jp = c_info["name_jp"]
            if not ch_en:
                ch_en = c_info["name_en"]
            if not elem_zh:
                elem_zh = c_info["element"]
            if c_info["variant"] != "普池":
                variant = c_info["variant"]
            extra_aliases = _split_aliases(";".join(extra_aliases), ";".join(c_info["aliases"]))

        items[wid] = {
            "id": wid,
            "type": str(prev.get("type") or "Weapon").strip(),
            "rarity": "SS Rare",
            "jpname": jp,
            "enname": en,
            "zhname": zh or str(prev.get("zhname") or ""),
            "character_jp": ch_jp,
            "character_en": ch_en,
            "character_zh": ch_zh or str(prev.get("character_zh") or ""),
            "element": elem_zh or str(prev.get("element") or ""),
            "variant": variant,
            "aliases": extra_aliases,
        }
        w_merged += 1
    print(f"[huiji] SSR weapons merged: {w_merged}")

    # 3. 融合 SSR 召唤石

    s_merged = 0
    for row in s_rows:
        r = _row_dict(s_fields, row)
        if str(r.get("rarity") or "") != "4":
            continue
        sid = str(r.get("id") or "").strip()
        if not sid or not sid.isdigit():
            continue
        prev = dict(items.get(sid) or {})
        zh = str(r.get("name_chs") or "").strip()
        jp = str(r.get("name_jp") or prev.get("jpname") or "").strip()
        en = str(r.get("name_en") or prev.get("enname") or "").strip()
        elem_code = r.get("element")
        elem_zh = _ELEM_MAP.get(int(elem_code), "") if str(elem_code or "").isdigit() else ""
        variant = _infer_variant(str(r.get("tag_title") or ""), str(r.get("category") or ""), str(r.get("series_name") or ""))
        aliases = _split_aliases(zh, r.get("tag_title"), r.get("nickname"), r.get("search_nickname"))

        items[sid] = {
            "id": sid,
            "type": "Summon",
            "rarity": "SS Rare",
            "jpname": jp,
            "enname": en,
            "zhname": zh or str(prev.get("zhname") or ""),
            "character_jp": "",
            "character_en": "",
            "character_zh": "",
            "element": elem_zh or str(prev.get("element") or ""),
            "variant": variant,
            "aliases": aliases,
        }
        s_merged += 1
    print(f"[huiji] SSR summons merged: {s_merged}")

    doc["version"] = "1.1"
    doc["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc["count"] = len(items)
    doc["characters"] = dict(sorted(characters_map.items()))
    doc["items"] = dict(sorted(items.items()))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INDEX_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, INDEX_PATH)
    print(f"[done] item_index.json updated: {len(items)} SSR items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
