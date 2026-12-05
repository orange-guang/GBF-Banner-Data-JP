# GBF-Banner-Data-JP

面向中文/日文用户的 **Granblue Fantasy（碧蓝幻想）日文卡池与 SSR 物品数据库**，格式兼容 [hyw-ell/GBF-Banner-Data](https://github.com/hyw-ell/GBF-Banner-Data)，并补齐以下能力：

- 每个卡池 `items` 同时包含 **日文原名 (`jpname` / `character_jp`)** 与 **英文名 (`name` / `character`)**；
- `data/item_index.json` 提供全量 SSR 武器/召唤石 `id ↔ jpname ↔ enname` 映射索引；
- `data/directory.json` 按时间倒序索引所有卡池，支持记录游戏官方 `random_key` 与 3%/6% 概率；
- 内置 GitHub Actions 定时工作流，每 4 小时自动同步新卡池并补全日文名，无需人工维护。

## 目录结构

```text
GBF-Banner-Data-JP/
├── data/
│   ├── directory.json                 # 卡池总目录（按时间倒序）
│   ├── item_index.json                # 全量 SSR 武器/召唤/角色日英对照索引
│   └── banners/{YYYY}/{MM}/{id}.json  # 单期卡池详情（info + items）
├── scripts/
│   ├── build_item_index.py            # 从 gbf.wiki Cargo 拉取/增量更新日英物品总索引
│   ├── sync_from_hywell.py            # 拉取 hyw-ell 卡池并用 item_index 自动补全日文名
│   ├── archive_live_banner.py         # 将游戏实机日文 /gacha/list + provision_ratio 直接归档入库
│   └── validate_db.py                 # 校验数据库完整性与索引覆盖率
└── .github/workflows/
    └── update-banners.yml             # GitHub Actions 定时自动更新与提交
```

## 快速运行（仅需 Python 3.10+，零第三方依赖）

```bash
# 1. 拉取/更新全量 SSR 日英物品索引（可选 --proxy http://127.0.0.1:7890）
python scripts/build_item_index.py

# 2. 同步最近 45 天卡池并自动补全日文名（加 --all 可同步全历史）
python scripts/sync_from_hywell.py --days 45

# 3. 校验数据完整性
python scripts/validate_db.py
```

## 归档实机日文卡池

当 Bot 或扩展拿到游戏官方日文 `/gacha/list` + `/gacha/provision_ratio` JSON 后，可直接入库（包含真实 `random_key`）：

```bash
python scripts/archive_live_banner.py path/to/live_banner.json
```
