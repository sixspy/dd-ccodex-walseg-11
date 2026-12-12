# WAL 段实验室 · walseg

## 所属领域

- **领域**：系统与存储
- **子方向**：畸形字节流对抗编解码
- **场景**：数据库 WAL 段文件（512 字节定长页、TLV 变长记录、页脚 CRC）

## 一键起栈

```bash
docker compose up -d --build
```

浏览器访问 `http://127.0.0.1:15421/`。

环境变量：`WALSEG_DB` 默认 `data/walseg.sqlite`（容器内为 `/data/walseg.sqlite`）。

## 开发自检

```bash
set PYTHONPATH=backend
set WALSEG_DB=data/walseg.sqlite
set WALSEG_FIXTURES=fixtures
uvicorn walseg.app:app --port 15411
pytest -q
python scripts/count_loc.py
```

## 登录

- 账号：`walseg01`
- 密码：`walseg01`

## 主链路

段卷列表 → 字节投喂 → TLV 解码预览 → 回放日志册。页级畸形由编解码层拒收或隔离，正式段与隔离廊分册记账。

## 切口 11 · 页头序号越窗（甲：无状态丢弃）

- 处置口径单选甲：页头序号跌出当前解码有效窗的过期页流当场无状态丢弃；
  窗内正式段卷维持原貌（零增零改）；隔离廊不存旧页载荷，只在`window_reject_rows`
  留页号/序号/原因；窗外拒止计数单调递增。
- 乙路径（越窗争议版本留档 + 值班派生修订页）**未采用**，实验台禁绝甲乙并用。
- 窗界 `[floor_lsn, head_lsn]` 由 `replay_commits` 账推导；窗内新页按序推进，
  已入卷序号重复重放同样拒覆。旧页晚到无法再盖掉窗内新账。
- 收工五页：日志 / 解码 / 投喂 / 段卷 / 值班登录。解码页窗口灯仅窗内新页标
  可覆盖齐套态；越窗旧页一律标禁覆。

### 自检

```bash
PYTHONPATH=backend WALSEG_DB=/tmp/walseg_selfcheck.sqlite \
    python3 scripts/selfcheck_walseg11.py   # 五页账实 + 越窗压测预算
```

拒覆预算：连续越窗旧页压测下单次投喂中位 ≤ 150ms、p95 ≤ 600ms。
