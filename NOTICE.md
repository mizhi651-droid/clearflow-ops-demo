# 依赖与运行边界

仓库保留应用源码及合成数据生成器。运行前请查看 [Python 版本清单](requirements.txt) 与 [前端分发包清单](web/ui-lock.json)。构建器校验四份前端压缩包的 SHA-512，并将各包的许可文件随静态资源安装到容器内。预编译的 `web/app.js` 由 `web/src.jsx` 转译而来，未打包第三方运行库。

| 用途 | 组件 | 上游许可摘要 |
| --- | --- | --- |
| 服务与数据校验 | FastAPI、Pydantic、PyJWT | MIT |
| ASGI 与存储客户端 | Uvicorn、pg8000 | BSD |
| 缓存客户端 | redis-py | MIT |
| 报表 | XlsxWriter | BSD |
| 前端 | React、React DOM、Ant Design、Day.js | MIT |
| 数据服务 | PostgreSQL 16、Valkey 8 | PostgreSQL License、BSD |
| 类型与语言运行环境 | Python 3.12、[typing_extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) | PSF 系列许可 |

**许可范围提示**　FastAPI 等使用的 Python 类型兼容包 `typing_extensions` 按 PSF-2.0 发布。它是单独安装的间接依赖。若仅接受 MIT、Apache-2.0、BSD 与 PostgreSQL 许可，需要另行确认该包与 Python 运行时的适用范围。`scramp` 使用 MIT-0 变体。上述摘要未逐项覆盖基础镜像、系统工具及前端包内部所有传递依赖，不构成完整的分发许可审计。

演示使用本地模拟登录、生成数据与消息接收端，不提供外部服务账号或生产配置。第三方组件的权利与义务以各自上游许可文件为准。
