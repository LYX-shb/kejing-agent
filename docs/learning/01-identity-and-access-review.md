# 模块1当前审查与交接基线

以下前面的审查与交接部分保留2026年11月1日最初状态，结论只描述当时：核心实现已通过本地检查，但边界测试与交付资料尚未完成。文末“交接后L1至L5执行结果”记录用户随后要求在本聊天继续执行后的现状；当前以文末为准。本地范围完成不代表生产可用。

## 已有实现，不要重新做一遍

- `app/modules/identity/`：账号模型、Argon2口令哈希、不透明Bearer令牌、服务端到期/撤销、当前身份、角色检查、来源限速、校验并发名额、审计及本地交互式建号命令。
- `app/modules/conversations/`：当前用户的对话创建、分页列表、读取与改名；读写均限定归属，不能通过请求体或头指定他人的身份。管理员也没有默认读取他人对话的旁路。
- `migrations/versions/0002_identity.py`：users、auth_sessions、conversations、audit_events四张表及约束；业务写入与对应审计同事务提交。
- `tests/api/test_identity.py`、`tests/integration/test_identity.py`及共享集成fixture：权限、过期/撤销、角色变化、并发隔离、事务回滚、真实HTTP与迁移一致性验证。
- `docs/modules/01-identity-and-access.md`：既定范围、接口与验收。两张模块1`.mmd`草稿已存在，尚未渲染，不算图交付完成。

## 本轮发现并处理的问题

| 编号 | 问题、证据与后果 | 处理与回归 |
| --- | --- | --- |
| R01 | 两类测试均名为test_identity.py，pytest默认导入方式发生import file mismatch，测试收集失败 | pyproject启用`--import-mode=importlib`，保留按用途分目录；两类测试均可收集和运行 |
| R02 | 密码校验限制为并发2，但等待者继续排队；屏障占住两个校验后，第三请求1秒内未返回，新增测试失败 | 改为`acquire_nowait()`，满额立即429；成功/异常后finally归还名额，Retry-After为1。保留`test_full_password_slots_reject_without_waiting`，修复后通过；来源固定窗口限速仍单独保留 |
| R03 | 实际运行`alembic check`把alembic_version列为remove_table，后续自动生成迁移可能给出误删建议 | 在迁移环境排除Alembic自身的版本表，保留显式public定位；`command.check()`加入真实集成测试，主开发库检查与集成回归均通过。没有执行误删操作 |
| R04 | 应用期望0002_identity，主开发库尚在0001_baseline；健康检查会因为结构版本不匹配拒绝就绪 | 主开发库执行正常upgrade到0002_identity，未降级或删除数据；current确认head。独立测试库另行验证干净库及基线升级 |

R02修复前运行结果为26项集成通过、1项失败；最终27项通过。R03通过实际CLI失败复现，不仅依赖静态推测。原测试与断言均保留，未通过删除测试获得绿色结果。

## 已运行的验证

| 检查 | 2026年11月1日结果 | 条件与局限 |
| --- | --- | --- |
| `python -m pytest -q -m "not integration"` | 32 passed，27 deselected | 包含模块0回归与新应用测试；使用TestClient，数据库故障等部分使用替身 |
| `python scripts/test_integration.py` | 27 passed，32 deselected | 专用随机测试库、PostgreSQL 17.11、非超级用户；每轮清理仅该测试库 |
| 上述集成中的独立HTTP子进程 | 通过 | 实际套接字登录、A/B归属、登出与日志凭据检查，不是浏览器端或生产认证验证 |
| `python -m alembic current/check` | 0002_identity head；无新升级操作 | 主开发库升级后校验；集成里也有真实command.check回归 |
| `python scripts/smoke_foundation.py` | 200/200 → 200/503 → 200/200 | 独立API进程，真实停库恢复；故障请求约2025毫秒，不是性能指标或绝对2秒硬截止保证 |
| Ruff、格式检查、uv锁检查、安装一致性 | 通过 | 运行工具检查，不等于完整生产审查 |

机器可用的项目Python为`.venv/Scripts/python.exe`。依赖声明新增pwdlib[argon2]与直接使用的anyio，uv.lock同步。仍有Starlette对httpx TestClient的已知弃用提示，未压制；本轮不做测试客户端迁移。

结构化证据与文件指纹见[本轮验证JSON](01-identity-and-access-verification.json)。测试数是本交接基线，Luna追加测试后应记录新结果，不能硬凑原数量。

## 剩余问题与明确边界

- **交付尚未收尾**：补几个明确边界回归、模块1图预览和导读；这些已拆成[执行清单](../guides/luna-module-01-handoff.md)，无需重新设计流程。
- **登录并非公网完整方案**：无开放注册、找回密码、密码轮换、MFA或校园统一认证；本地命令创建账号，当前没有为用户生成真实演示账号。密码/令牌原文只用于输入与一次登录响应，不能写入文档、Git或日志。
- **限流边界**：单进程来源固定窗口与密码校验名额不等于分布式限流；反向代理、多进程来源识别、入口请求体限制及统一预算属于后续部署设计。现有请求ID只负责追踪，不能用来授权。
- **令牌边界**：逐请求重查账号状态/角色与到期撤销；已经通过认证并在执行中的请求，不承诺被并发登出瞬间取消。过期令牌行的定期清理与审计保留策略未实现。
- **浏览器边界**：当前Authorization Bearer API，不是Cookie登录；尚无前端令牌保管实现。后续不能直接宣称HttpOnly、CSRF防护或安全浏览器存储已经完成。对外部署必须HTTPS。
- **业务边界**：没有培养方案发布端点、消息或修读记录。因此不能把“member不能读审计”说成已经测过“member不能发布资料”，也不能将对话与审计事务测试称作消息整轮事务已验证。
- **运行交付边界**：Docker和远程CI未执行，无公网部署、压测、真实模型评测。无Git作者身份和远程目标，本地暂存不是commit、tag或GitHub上传。

本轮未留下已复现且未修复的阻断性功能失败；这不代表没有潜在缺陷。Luna若出现与清单不符的失败，保留证据、报告具体文件/命令，不自行换方案或跳过测试。

## 交接后L1至L5执行结果

执行日期：2026年11月1日。用户随后要求在本聊天按固定清单继续；以下是当前助手实际执行结果，未调用Luna或其他聊天。

### L1基线与L2修整

- 按清单复现：`uv sync --locked`、启动本地开发库、Ruff检查与格式、应用测试、独立测试库集成测试、Alembic current/check均通过。基线仍为32项应用测试、27项集成测试，数据库版本`0002_identity`。
- 新增三项真实数据库集成边界验证：禁用账号不能重新登录；改名请求携带他人`owner_id`时返回422且数据不变；Argon2校验抛异常后返回安全500、没有会话、并发名额归还，并可在同一客户端重新登录。
- 新增启动准备失败清理测试。修复前真实复现了`Database.close()`未被等待（await次数0）；将创建数据库后的lifespan准备移动到`try`内后，回归通过且关闭被等待一次。

### L3图和L4文档

- 模块0健康时序已改为当前要求`0002_identity`，并标注`0001_baseline`为历史起点；原模块0验证JSON未修改。
- 模块1时序图覆盖密码校验满额429、无效/撤销凭证401、对话越权404、member审计403/admin允许及连接故障503/程序异常500。ER图对照现有四张表、PK/FK/唯一约束；审计`resource_id`不画外键。
- Mermaid 12.2.0解析成功并输出三张SVG/PNG；目视检查通过。第一次ER渲染因临时目录缺少已在本机归档中的ER图渲染chunk失败；从现有固定版本包提取该资源到临时渲染目录，再运行成功，没有新增后端依赖。
- 新增[模块1代码导读](01-identity-and-access.md)，包含真实请求链、五处代码行号、失败行为、测试、限制、面试追问和一题需求变化讨论；同步根README、文档导航、系统设计、路线、账号创建操作与Q/V记录。

### L5最终复验

| 检查 | 结果 |
| --- | --- |
| `ruff check .`、`ruff format --check .` | 通过；60个Python文件格式符合配置 |
| `pytest -q -m 'not integration'` | 33 passed，30 deselected |
| `scripts/test_integration.py` | 30 passed，33 deselected；独立临时PostgreSQL库 |
| `alembic current`、`alembic check` | `0002_identity (head)`；无待生成迁移 |
| `uv lock --check`、`uv pip check` | 均通过 |
| `scripts/smoke_foundation.py` | live/ready：200/200 → 200/503 → 200/200；数据库已恢复、API子进程已停止 |
| 文档与图 | 222个本地Markdown链接有效；三处Mermaid源码块与`.mmd`一致；五处核心函数行号均有效 |

smoke在运行前确认8000端口空闲，耗时分别为34.67ms、1999.5ms和265.91ms。这是一次本机故障演练，不是性能或容量结论。测试仍显示Starlette/httpx弃用提示。Docker、远程CI、公网部署、浏览器令牌方案、分布式限流、负载测试与模型质量评测未运行。Git按现有授权只暂存；没有作者身份和远程目标，未创建commit、tag或推送。

## 开始学习前复核：2026年11月1日

应用测试33项、真实PostgreSQL集成测试30项、Ruff与格式检查再次通过；迁移为`0002_identity`，`alembic check`无新增操作。本轮没有发现已复现的新阻断功能失败，未重复停库演练。

发现并修正了两处教学资料问题：时序图应先读取账号、结束只读事务，再申请密码校验名额；密码校验后的账号复查发生在拒绝/成功判断之前。导读中“返回一次性的原始令牌”改为“原始令牌在有效期内可多次使用，直到过期或撤销”。更新时序图源码、嵌入块与SVG/PNG并目视检查。应用代码保持本轮复核时的实现。

本轮新增的学习位置是登录凭证入门；用户理解仍待问答确认。验证JSON追加本次结果，并在文档定稿后刷新文件指纹，避免旧指纹误代表已修改文件。
