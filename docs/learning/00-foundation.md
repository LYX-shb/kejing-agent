# 模块0：从一条请求读懂后端底座

完成日期：2026年10月28日。本地实现与验证完成，当前进入带读阶段；Docker与远程CI未运行，Git身份和新仓库目标尚缺。这里记录实际代码与证据，后续业务功能仍未实现。

## 这一轮解决什么

后端要先具备稳定入口：正确加载配置、响应HTTP请求、管理数据库连接、区分依赖故障与程序错误、留下可关联且不泄密的日志。以后培养方案查询、个人修读核验与Agent工具都在这个入口之上增加。

输入是HTTP健康检查请求与服务端配置。输出是约定JSON、状态码、请求ID和应用日志；数据库中仅有Alembic版本基线，没有用户、专业、课程或消息等业务表。模块不调用大模型，无需模型API Key。

## 先看一条真实调用链

启动：`python -m app` → `create_app()` → 校验配置 → lifespan建立惰性连接池 → Uvicorn接受请求。

请求：`GET /health/ready` → `RequestContextMiddleware`设置请求ID → FastAPI匹配`ready()` → `Depends(get_database)`取得当前应用的Database → 限时执行`Database.probe()` → 从池中取连接 → 检查版本表及版本 → 连接退出并归还 → 返回200/503 → 中间件加入响应头、记录耗时并重置上下文。

`GET /health/live`直接返回`{"status":"alive"}`，不进入数据库探测。实际故障记录见[验证JSON](00-foundation-verification.json)。

![真实健康检查时序](../diagrams/module-00-health-sequence.png)

## 五处核心代码

### 1. 配置入口：先阻止错误配置进入运行

[app/config.py](../../app/config.py)，`load_settings()`第43行；`Settings`及URL校验从第12行开始。

- 输入：环境变量优先，其次根目录`.env`；DATABASE_URL必填，超时默认2秒。
- 变化：URL放入`SecretStr`，校验驱动、地址、用户、密码、数据库及端口；拒绝占位密码和任意查询参数；不在这里连接数据库。
- 输出：合法的Settings对象。缺失或错误时只报告字段名，避免Pydantic原始错误带入用户输入与凭据。
- 取舍：配置不完整就停止启动；地址完整但数据库停机则允许服务响应live，ready报告依赖未就绪。这两种错误要分开处理。
- 验证：缺配置、错误配置脱敏、超时值范围均有应用测试。未覆盖复杂密码编码的全部组合，真实随机密码已验证。

### 2. 应用工厂：组件何时创建，何时关闭

[app/main.py](../../app/main.py)，`create_app()`第14行，内部`lifespan()`第19行。

- 输入：可传入Settings；正式启动时由配置入口加载。这样测试能提供独立配置，不依赖机器的真实`.env`。
- 变化：注册路由、中间件和错误处理；启动时创建Database，保存到`app.state`，关闭时`await database.close()`。
- 输出：FastAPI应用。引擎创建时不立刻建立数据库连接，所以数据库停机不阻塞live启动。
- 取舍：用应用生命周期托管连接池，避免每个请求都创建新引擎。多进程时每个进程拥有自己的池，不能把“五个连接”理解成全部署上限。
- 验证：关闭生命周期调用dispose的应用测试通过；真实测试与独立API进程均使用这个工厂。尚未运行多进程负载测试。

### 3. 请求中间件：一次请求怎样追踪，异常怎样返回

[app/observability.py](../../app/observability.py)，`RequestContextMiddleware.__call__()`第64行。

- 输入：ASGI请求及可选X-Request-ID。仅接受一个、1到64字符且符合白名单的ID，否则生成UUID；它只用于关联日志，不是身份凭证。
- 变化：ContextVar保存当前请求ID；包装响应发送过程，加入同一ID与no-store；JSON日志记录方法、路由模板、状态和耗时。finally恢复上下文，避免并发请求互相污染。
- 输出：正常响应或统一500。错误记录异常类型与文件/行号/函数名，不输出异常原文或局部变量；日志不记录查询参数、正文、Cookie或原始用户路径。
- 取舍：安全信息较少但定位仍有代码位置。完整堆栈和请求上下文不能直接开放记录，需要以后增加受控脱敏策略。尚未建立集中式日志系统。
- 验证：并发隔离、错误ID替换、重复ID、响应/日志关联、404/422/500脱敏通过。当前都是普通JSON响应；未来SSE流开始后发生错误不能重写已经发送的HTTP状态，须另设计流协议。

### 4. 就绪路由：谁负责时间预算与错误分类

[app/health.py](../../app/health.py)，`ready()`第40行；`get_database()`第30行、`live()`第35行。

- 输入：依赖注入取得的Database和配置中的预算。
- 变化：在`asyncio.timeout`内执行完整probe，包含连接池等待、建连、存活探测和查询。把超时、结构版本不足、SQLAlchemy故障分别转换为安全原因。
- 输出：200 `ready`或503 `not_ready`，含database、reason和request_id。不可预期代码异常继续传播，由中间件返回500，避免把程序Bug伪装成数据库问题。
- 取舍：超时限制整段依赖检查，不能只给SQL设置超时而忽略排队。asyncio取消是协作式的，清理连接及操作系统调度可能增加耗时，不保证精确到毫秒的绝对截止时间。
- 验证：替身慢调用确实收到取消；真实pg_sleep被取消后池仍能服务下一次请求；占满池也会在预算内失败并恢复。尚未模拟跨主机丢包和DNS异常。

### 5. 数据库探测：连接池、事务与迁移版本

[app/database.py](../../app/database.py)，`Database.probe()`第27行；引擎配置第16行，`close()`第41行。

- 输入：已配置的异步引擎；连接池上限5、无额外溢出，借连接前启用pre-ping，连接超时2秒，SQL语句超时1.5秒。
- 变化：检查`public.alembic_version`是否存在、是否只有当前期望版本`0002_identity`。模块0完成时`0001_baseline`是历史起点；模块1新增身份表后，当前应用已提升期望版本。SQLAlchemy查询会隐式开启事务；退出连接上下文时回滚并归还连接，即使发生预期异常也会退出上下文。
- 输出：检查通过不返回业务数据；版本不满足抛SchemaNotReady；其他数据库异常交给路由分类。
- 取舍：能连通不等于结构能满足应用。版本基线通过[Alembic环境](../../migrations/env.py)和[首个revision](../../migrations/versions/0001_baseline.py)显式升级，无需为了展示迁移而虚构业务表。多版本滚动发布的兼容策略尚未实现。
- 验证：干净库升级、版本表为空/缺失时拒绝就绪、重新升级恢复、错误密码拒绝、临时写入回滚均通过。业务写入事务将在实际模块设计，不以临时表测试声称消息保存已经可靠。

Windows启动的额外入口见[app/__main__.py](../../app/__main__.py)。Psycopg异步连接使用Selector循环；Linux使用默认事件循环。这个适配由真实Windows请求验证。

## 实际运行结果与怎么复现

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 test
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 integration
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 smoke
```

| 验证层 | 已运行结果 | 证明与边界 |
| --- | --- | --- |
| 应用与替身依赖 | 20 passed | 请求、配置、超时、错误、并发ID、关闭池；不能代替真实数据库 |
| 独立真实PostgreSQL测试库 | 6 passed | 干净库迁移、版本拒绝/恢复、慢SQL、池耗尽、回滚、错误凭据；仅本机PG17.11 |
| 独立API进程与真实停库 | live/ready由200/200→200/503→200/200 | 证明进程与依赖检查分离、停库后恢复；不是业务负载或吞吐测试 |
| Ruff / 格式 / 依赖锁与安装一致性 | 通过 | 静态与依赖检查，不证明业务正确 |
| Docker / GitHub CI | 未运行 | 配置已保存，缺本机Docker与远程仓库条件 |
| RAG / Agent / 模型质量 | 未运行 | 当前没有这些实现 |

停库一次实测就绪返回约1999毫秒；恢复前后约233/212毫秒。这是三个请求的故障证据，不代表延迟分位数、稳定性或性能指标。

`scripts/test_integration.py`确认数据目录属于本项目后，创建唯一`academic_agent_test_<随机值>`库，应用普通角色执行测试，finally仅清理该次创建的库。主开发库不用于降级与删除版本表测试。CI则必须提供同名前缀的专用干净TEST_DATABASE_URL，未提供时pytest明确skip，不算集成成功。

`smoke`会短暂停止并恢复本项目开发数据库，先检查8000端口空闲，再独立启动和终止API进程；它不代表API已常驻运行。复现日常启动见[开发环境](../guides/development-environment.md)。

## 本轮审查与当前边界

没有留下本轮已复现而未修复的功能失败。初轮应用和真实数据库测试均通过；没有把预期故障当作新Bug，也没有虚构修复记录。

- Starlette对现有httpx测试客户端发出弃用提示：锁定版本仍全部通过；提示保留，后续升级时迁移，不声称零警告。
- 尚未构建或启动Docker，CI没有远程执行；Compose的初始化角色为开发超级用户，不能当成生产权限方案。Windows已验证API使用非超级用户，两者条件不同。
- 当前一个必要依赖，没有用户鉴权、业务表、外部模型、Redis、文件上传、前端和Agent。生产TLS、备份、密钥管理、指标、容量、多进程和滚动升级也未验证。
- 健康请求与业务请求暂时共用连接池。池满会ready失败，符合当前无法取得DB连接的事实；是否独立健康池须在真实负载下权衡，独立池也不能掩盖业务池饱和。
- 基线迁移只建立版本起点，未验证复杂DDL、数据迁移或降级保留业务数据。
- 本地文件与图已保存并暂存。无提交身份和远程目标，因此无真实commit、tag、GitHub上传或公网部署。

## 面试追问：只讲已经做过的

| 层次 | 问题 | 本项目回答依据 |
| --- | --- | --- |
| 基础 | live和ready为什么分开？ | live测进程响应，ready测数据库与结构；真实停库后200/503，避免依赖停机导致盲目重启应用 |
| 基础 | 连接归还等于提交事务吗？ | 不等于。探测SELECT隐式开启事务，退出回滚再归还；真实临时写入回滚验证通过 |
| 设计 | 为什么用应用工厂和依赖注入？ | 工厂隔离配置与生命周期；路由取当前应用Database，测试可替换probe，真实DB另跑，避免写死全局连接 |
| 设计 | SELECT 1能不能判定业务就绪？ | 只能证明连接和简单SQL可用；本项目还校验迁移版本，但也不能代表所有未来业务依赖健康 |
| 故障 | 查询超时了，后面的请求怎么办？ | 协作取消并退出连接上下文，异常连接由驱动/池处理；已验证pg_sleep取消后下一次ready成功，尚无跨网络故障结论 |
| 故障 | 为什么不把所有异常都返回503？ | SQL依赖故障是503，程序缺陷是500；已测试意外ValueError不会被掩盖，日志可关联同一请求ID与错误位置 |

可诚实描述：完成FastAPI后端底座，使用SQLAlchemy管理异步连接池与Alembic版本基线，区分存活/就绪状态，建立请求追踪及安全错误处理，并通过真实停库、慢SQL和池耗尽验证恢复行为。现在还不能描述为已经完成培养方案Agent或生产平台。

## 需求变化，留给你判断

以后加入Redis做资料导入任务队列。Redis停机时，专业比较仍能查已发布数据，但新文件无法导入。你认为整个服务的ready应该立即503吗？

先说哪些功能受影响、哪些入口应该拒绝、如何验证。当前没有接入Redis，不预先改健康代码；下一步根据业务依赖强弱和部署方式讨论，再由AI实施需要的修改。

## 实现依据

- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/)：生命周期资源管理。
- [SQLAlchemy asyncio](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)：异步引擎、连接与dispose。
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)：迁移环境与版本脚本。
- [Psycopg异步并发与Windows注意事项](https://www.psycopg.org/psycopg3/docs/advanced/async.html)：Windows循环及取消行为；本轮本机结果以测试记录为准。
