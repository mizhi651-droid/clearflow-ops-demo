# 验证记录

Linux 虚拟机内使用 Docker Engine 28.3.3、Compose 2.36.2，服务使用 Python 3.12.16、PostgreSQL 16.16 与 Valkey。仅使用本地合成样本。

## 复跑

在仓库根目录执行下列命令。空数据卷首次启动已自动生成样本。若要重建演示事件，在独立测试环境运行 `docker compose exec -T api python -m tools.seed --count 12000`。生成器保留完整会话，条数会略超下限。重新生成后若已有缓存，等待 30 秒再核对。

```sh
docker compose up -d --wait --build
docker compose exec -T api python -m unittest discover -s tests -q
docker compose exec -T api python -m tools.check_stack
```

实测测试套件通过 30 项，覆盖样本分布、指标、HTTP 契约和通知处理。套件使用独立临时数据，运行中的服务另外通过以下六组 PostgreSQL 对照。每组都要求全部指标值相等。

| 条件 | 输入 | 结果 |
| --- | --- | --- |
| 全量 | 空参数 | 一致 |
| 城市 | 云川 | 一致 |
| 渠道 | 内部推荐 | 一致 |
| 站点 | 星渡站 | 一致 |
| 日期 | 2026-11-11 至 2026-11-21 | 一致 |
| 联合筛选 | 青屿、晴港站、短视频、2026-11-02 至 2026-11-22 | 一致 |

### 直接核对 SQL

在支持输入重定向的 shell 执行，PowerShell 可改用 `Get-Content -Raw -Encoding utf8 sql/verify.sql | docker compose exec -T db psql -U clearflow -d clearflow -v ON_ERROR_STOP=1`。

```sh
docker compose exec -T db psql -U clearflow -d clearflow -v ON_ERROR_STOP=1 < sql/verify.sql
```

默认 12,001 条事件，按进线日归属。下表为 SQL 与接口实测结果。百分比和均值四舍五入到小数点后两位。分母为零时显示零。

| 指标 | 口径 | 结果 |
| --- | --- | ---: |
| 进线 | 按会话去重 | 2,401 |
| AI 接待率 | AI 接待 / 进线 | 90.13% |
| 报名完整率 | 完整报名 / 进线 | 65.26% |
| 首次响应 | 首次 AI 接待减进线时间，均值与最近秩 P95 | 3,463.87 ms / 9,926 ms |
| 到面率 | 到面 / 曾预约 | 65.18% |
| 转人工率 | 转人工 / AI 接待 | 20.93% |
| 入职 | 有入职标记的会话 | 353 |

## 分布验证

`generate_events.py` 可指定 10,000 到 200,000 条事件的目标下限。权重为 0 至 10,000 的整数，每组至少一个正数。日期以进线日为准，后续到面或入职可晚于进线日。

| 参数 | 顺序或范围 |
| --- | --- |
| `--channels` | 招聘平台、短视频、公众号、内部推荐 |
| `--stations` | 北湾站、栖光站、晴港站、岚汐站、星渡站、松环站 |
| `--first-day`、`--last-day` | 2026 年 11 月 1 至 30 日，含起止日 |
| `--hours` | 东八区进线小时与权重，如 `9:1,18:3`。可选 0 至 21 点，为跨小时会话留出时间。未指定的小时权重为零。省略参数时采用默认多峰分布。 |

在本地演示服务上依次运行。第三行恢复默认样本。

```sh
docker compose exec -T api python generate_events.py --count 10000 --channels 0,1,0,0 --stations 0,0,1,0,0,0 --first-day 10 --last-day 10 --hours 18:1
docker compose exec -T api python -m tools.check_stack
docker compose exec -T api python generate_events.py
```

实测第一行生成 10,003 条事件。2,098 条进线全部分布于 11 月 10 日 18 时的短视频渠道、晴港站。入职 248 人。六组接口与 SQL 对照再次一致，包括无匹配样本的筛选组。查看网页前先刷新并重置筛选。

## 权限与导出

- 契约测试递归检查聚合响应，检查异常筛选、无效令牌、越权、未复核发布、过期草稿、回滚复核与隐藏字段的 `deny_model` 标记。通知测试覆盖验签、幂等及重试。
- 浏览器实测打开日期控件，选择短视频，提交容量变更并切换模拟身份复核发布。检查了 1440 和 1280 像素宽度。第 2 版在本地通知列表的状态为 `sent`。
- 对运行中的服务分别调用 CSV、XLSX 导出，读取 CSV 字节与 XLSX 工作表 XML，分别匹配导出记录里的水印。在线 OpenAPI 与仓库快照一致。

这些结果仅对应合成输入与本地模拟接口，不包含生产认证、外部消息送达或负载测试。
