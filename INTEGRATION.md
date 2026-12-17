# 澄流 · 离线适配说明

## 配置生效通知与对话服务

配置发布将新版本和 `events.enqueue(conn, version, config)` 放在同一个数据库事务，调用方统一提交。启动或定时调度可以调用 `events.dispatch(conn, key)`，调用方也负责提交。`events.recent(conn)` 可供 `/api/v1/notifications` 返回事件编号、配置版本、尝试次数、状态、时间及固定错误码。

本地接收方验证规范化 UTF-8 JSON 的 HMAC-SHA256，随后检查 `end_minor` 仍启用，限制类字段已设置 `deny_model=true`、`model_visible=false`。通知中的 `payload` 仅含下列三项。

| 数据 | 发送内容 |
| --- | --- |
| `fields` | `key`、`label`、`model_visible`、`required`、`level`、`retention_days`、`deny_model` |
| `nodes` | `key`、`label`、`enabled` |
| `policies` | `city`、`version`、`content_sha256`。接收方据此定位应重新读取的策略版本，演示以本地回执表示该步骤。 |

消息按配置版本生成事件 ID。相同事件和正文重复送达时沿用首份回执。相同 ID 与不同正文会被拒绝。临时接收失败最多尝试四次，等待间隔为 5 秒、15 秒、45 秒。签名、结构或合规检查失败进入终止状态。回执存储事件 ID、正文摘要和接收时间。

对话服务的接待、会话峰值和质检在当前演示中来自合成数据。适配时用合成会话代理键关联首次 AI 接待、会话开始和结束、抽检、违规及知识缺口分类。首次接待以首个 `ai_greeted` 标记为准，并发使用 `[开始, 结束)` 区间的小时峰值，质检和知识缺口按抽检会话去重。聚合层只接收合成代理标识、时间、维度和分类。

## 业务服务的六类上游合成事件

下表是对接约定。接入时按上游事件 ID 去重，并按演示专用会话代理键归并状态。会话的进线日期用于整个漏斗的日期筛选，渠道、城市和站点沿用进线维度。

| 上游事件 | 看板适配 |
| --- | --- |
| `candidate.created` | 每个合成会话的首次创建计一条 `lead`。 |
| `candidate.updated` | 记录候选状态转移，首次到 `hired` 时计 `hired`。 |
| `candidate.completed` | 首次完成计 `registration_completed`。 |
| `booking.created` | 首次预约计 `appointment_booked`。预约状态到 `done` 时计 `appointment_attended`。 |
| `booking.cancelled` | 记录取消，去掉当前有效预约占用。历史漏斗的曾预约分母保留。 |
| `handoff.requested` | 首次转人工请求计 `handoff`。 |

候选状态枚举为 `new`、`collecting`、`complete`、`booked`、`interviewed`、`hired`、`rejected`、`handoff`。到面统计采用预约的 `done` 状态。上线真实适配前，应对照上游确认事件 ID、状态字段和重放顺序。当前分析表由本地固定随机种子生成，无上游连接。

## 权限服务模拟

演示角色为 `editor`、`reviewer`、`viewer`。`editor` 编辑草稿并提交审核，`reviewer` 审核变更，已审核版本可由起草员或复核员发布，`viewer` 只读。由本地服务对配置写入和发布路由做服务端角色校验。outbox 只接受同一发布事务产生的有效配置版本，通知查询接口返回状态元数据。真实身份认证与令牌生命周期由上游鉴权层负责。
