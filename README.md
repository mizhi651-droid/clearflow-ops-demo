# 澄流 · 招募运营台

面向桌面浏览器的本地演示。用 12,001 条可重复生成的事件，追踪从进线到入职的转化，并模拟一次有复核、能追溯的配置变更。数据、站点及身份均为虚构。

[验证记录](docs/verification.md) · [OpenAPI](docs/openapi.json) · [接口适配](INTEGRATION.md) · [依赖说明](NOTICE.md)

## 启动

在仓库根目录运行。需要 Docker Engine、Compose v2 和首次构建时的网络连接。首次构建会从镜像仓库、PyPI 和 npm 取依赖，无需 API 密钥或本地 Node 环境。

```sh
docker compose up
```

服务就绪后打开 [本地运营台](http://127.0.0.1:8080)。首次启动会建表并生成样本。默认只有网页和 API 通过本机 8080 端口提供服务。可用环境变量 `DEMO_PORT` 修改。停止时执行 `docker compose down`，命名卷会保留版本和导出记录。

另开终端执行测试。第一行运行全部单元与契约测试，第二行用当前运行的 PostgreSQL、Valkey 和 HTTP 服务核对数据。

```sh
docker compose exec -T api python -m unittest discover -s tests -q
docker compose exec -T api python -m tools.check_stack
```

![合成事件看板，含转化、并发、渠道、站点与质检](docs/overview.png)

## 改变样本分布

用 [generate_events.py](generate_events.py) 可设置渠道权重、站点权重、日期范围和进线时段。以下命令替换本地演示事件，不会修改配置历史。第一行模拟单站晚高峰，第二行恢复默认样本。

```sh
docker compose exec -T api python generate_events.py --count 10000 --channels 0,1,0,0 --stations 0,0,1,0,0,0 --first-day 10 --last-day 10 --hours 18:1
docker compose exec -T api python generate_events.py
```

参数顺序、权重设置和可核对的预期结果见[分布验证](docs/verification.md#分布验证)。

## 三条验证路径

1. **排查缺口**　运营总览初始显示 2,401 条进线。切换到短视频，再选择城市、站点及 2026 年 11 月内的日期范围。观察漏斗、渠道、名额、并发与质检联动。并发按小时峰值绘制，虚线为已发布的容量。
2. **调整容量**　起草员在配置管理的流程节点页修改容量，提交草稿。在版本与审批页查看差异。切换模拟身份为复核员，通过并发布。回到总览查看虚线。起草员可从历史版本一键发起回滚，复核通过后再发布，旧记录保留。采集字段、节点顺序、城市政策、名额与账号沿用相同流程。
3. **核查导出**　按当前筛选下载 CSV 或 Excel。文件首行包含模拟身份与唯一水印，到导出记录核对同一编号。Excel 打印页眉和页脚也带水印。

## 实现与边界

- `app/analytics.py` 通过事件归并计算指标，`sql/verify.sql` 独立聚合。两个实现共享指标定义和输入数据。缓存按已发布版本与筛选条件区分。
- `app/domain.py` 处理权限、校验与版本。`app/events.py` 在发布事务内写入通知，使用 HMAC-SHA256 和本地模拟接收端演示验签、重试与去重。
- `app/main.py` 提供 FastAPI 接口及静态网页。`/api/v1/openapi.json` 为在线规范。演示身份接口签发短期 JWT，页面可直接切换角色。联调前应替换演示登录、接收端及合成上游，确认指标口径与依赖许可。请仅在隔离的本机环境运行，不要接入真实人员资料、凭据或生产服务。
- `web/src.jsx` 是 React 源码。`web/app.js` 为预编译文件，修改 JSX 后可用 `esbuild web/src.jsx --outfile=web/app.js` 重新生成，再运行 `docker compose up --build`。
