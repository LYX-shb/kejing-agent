# 本地开发环境

截至 2026 年 12 月 14 日，主开发库为 0005_rules，应用版本 0.3.2。规则快照、审核与启用完成本地验证，见[当前交付](../learning/03-rule-versions.md)。既有 GitHub 检查已验证 Linux 测试和 Docker 构建，容器业务运行、完整规则及公网部署仍待验证。

## 当前配置

- 项目Python：3.12.13，位于`.venv`，由`.python-version`指定。
- 依赖：`pyproject.toml`声明范围，`uv.lock`保存本次解析出的精确版本及包校验信息。
- 数据库：PostgreSQL 17.11，开发库`academic_agent`，应用角色`academic_app`，仅监听`127.0.0.1:25432`。2026年12月7日原55432被其他程序占用，保留原集群数据，仅同步调整忽略区配置和凭据记录；新初始化也默认25432。已有安装以本机凭据记录为准。
- 服务进程通过项目脚本手动启停，未注册系统服务；关闭或重启电脑后需再次启动。
- 本机Docker尚未就绪，因此使用项目内便携开发库；容器与部署验证属于后续工作。当前没有安装pgvector扩展，检索模块实施时再处理。

## 操作入口

在项目目录运行，代码由AI执行时用户不需要逐条输入：

```powershell
# 同步锁定依赖，准备并启动本地数据库，再检查真实连接
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 setup

# 已准备好环境时：查询状态、检查连接、停止、再次启动
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 status
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 stop
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 start

# 应用迁移（基线无业务表），然后启动API，Ctrl+C停止API
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 migrate
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 run

# 资料提取：另一个终端运行，Ctrl+C停止；停止不会清空待办
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 worker

# 在另一个终端验证；integration自行创建并清理专用测试库
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 test
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 integration

# 故障验证：API端口8000须空闲，会短暂停止并恢复本项目开发数据库
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 smoke
```

ExecutionPolicy参数仅用于本次PowerShell进程，不修改机器的长期策略。脚本从PATH或当前用户的`.local/bin/uv.exe`查找uv；项目无虚拟环境时先执行setup。该入口针对Windows，本地数据库助手同样只支持Windows。

## 创建本地演示账号

模块1没有开放注册接口。账号由本地管理员在交互终端创建，密码输入不会回显，也不能写在命令参数中：

```powershell
python -m app.modules.identity.provision <username> --role member
python -m app.modules.identity.provision <username> --role admin
```

省略`--role`时默认为`member`；创建管理员必须明确写`--role admin`。命令会要求输入并确认12至128字符的密码，只打印账号ID、用户名和角色。先确认开发数据库已启动并迁移到当前head（`0005_rules`）。

`setup`首次可能需要下载Python依赖及约364MiB的PostgreSQL归档，运行所需文件约134MiB。重复执行会复用本地环境、数据和凭据，不重建已有集群，不覆盖已有`.env`。已经自行创建`.env`时，其数据库配置必须与实际开发库一致。

## 哪些内容保存到Git

提交：依赖声明、锁文件、Python版本、脚本、无真实密码的`.env.example`以及验证和学习说明。

不提交：`.venv/`、`.local/`、真实`.env`、数据库文件、密码和运行日志。首次setup会生成随机凭据和本地`.env`，无需先复制含占位密码的示例文件。

本地数据库超级用户只用于初始化、创建角色和临时测试库；API与迁移使用独立非超级用户。当前应用角色拥有自己的开发库，后续按实际需求拆分迁移与运行权限，不能描述为已完成生产权限治理。

## 配置、API与迁移

环境变量优先于项目根目录`.env`。`DATABASE_URL`必填且必须为完整`postgresql+psycopg` URL，占位密码和URL查询选项被拒绝；缺失或不合法时启动失败，只报告字段名。`APP_ENV`可选development/test/production，production关闭交互文档。`READINESS_TIMEOUT_SECONDS`默认2，允许0.05至10秒。

Windows使用`python -m app`或`dev.ps1 run`启动，入口明确选择Selector事件循环；不要直接套用默认Proactor循环。Linux容器使用Uvicorn入口。

| 请求 | 实际返回 |
| --- | --- |
| GET /health/live | 200，`{"status":"alive"}`；不查询数据库 |
| GET /health/ready | 200或503，含`status/database/reason/request_id` |
| 未匹配路径 | 404，统一`error`和`request_id` |
| 参数错误 / 非预期异常 | 422 / 500，统一安全错误响应 |

响应均含`X-Request-ID`和`Cache-Control: no-store`。就绪检查查询数据库迁移版本，版本不符或未迁移返回`schema_not_ready`。数据库连接或SQL错误返回`database_unavailable`；超时返回`database_timeout`。它们是503。未预期程序缺陷返回500。

`python -m alembic upgrade head`显式执行迁移，不在API启动时自动改表。`0001_baseline`无业务表；`0002_identity`建立账号、登录凭证、对话与审计四表；`0003_imports`增加导入任务、幂等提交记录、原文结果三表，`0004_sources`增加原文快照、当前版本指针及发布事件三表，0005_rules 增加规则快照、规则指针及切换事件，当前就绪要求 0005_rules。只在专用测试库验证降级，勿对有业务数据的库随意降级。

资料接口及限制见[导入操作](document-import.md)。`IMPORT_STORAGE_DIR`默认为项目`.local/imports`；API与Worker必须共享同一持久目录，私有原文件不进入Git或公开静态目录。

日志为应用JSON事件，Uvicorn仍可能输出普通启动信息。日志记录路由模板而非用户路径和查询参数；错误记录类型和代码位置，不记录异常原文、请求正文、密码或原始连接串。该策略保守但细节有限，未来应在受控脱敏前提下增加故障上下文。

## 容器启动基础（尚未运行）

本机没有可用Docker，以下为待验证命令，不能视为已经容器化部署成功：

```powershell
# 为开发容器单独设置随机密码，不复用本地数据库密码；URL中的密码须正确编码
$env:POSTGRES_PASSWORD = '<开发容器密码>'
$env:CONTAINER_DATABASE_URL = 'postgresql+psycopg://academic_app:<URL编码后的开发容器密码>@db:5432/academic_agent'
docker compose config --quiet
docker compose up --build
```

编排顺序：数据库健康 → migrate成功退出 → API与Worker启动；两者共享私有原文件命名卷，API仅映射本机8000端口。容器数据库端口不向宿主机发布。Dockerfile以非root用户运行API与Worker。当前Compose是待验证开发示例，Postgres镜像初始化角色为超级用户；它与已验证的Windows非超级用户方案不同，上线前必须拆分初始化、迁移和运行权限。构建及运行未验证，也未实现TLS、备份、发布回滚。

GitHub Actions配置在`.github/workflows/backend.yml`，计划运行锁依赖安装、Ruff、含真实Postgres的pytest和Docker构建。尚无远程仓库，所以没有CI运行结果。

## 下载与路径处理

PostgreSQL来源为[官方Windows下载页](https://www.postgresql.org/download/windows/)指向的[EDB二进制页面](https://www.enterprisedb.com/download-postgresql-binaries)。`scripts/postgres-binaries.json`记录实际归档URL、版本和首次HTTPS下载得到的SHA-256。该哈希是项目固定下载内容的复现校验，并非独立取得的厂商签名或厂商校验值。

只提取服务器与客户端需要的bin、lib、share目录，全部放入本项目`.local/postgres`。脚本不递归删除或迁移已有数据。

原生Windows工具在当前中文路径下初始化时出现UTF-8错误。助手将路径转换为指向同一目录的ASCII短路径，保留项目中文名称；若其他机器未提供可用短路径，会明确失败，不修改系统短文件名策略。

## 本阶段验证与边界

- 依赖锁检查、离线同步和安装依赖一致性检查通过。
- Ruff代码检查、格式检查和PowerShell语法检查通过。
- 用真实数据库验证连接、普通角色、临时表写入和事务回滚。
- 重复setup后`.env`及凭据未变化；错误密码被拒绝。
- 停库后检查失败，再启动后检查成功；数据库只监听本机地址。
- `.env`、虚拟环境、数据库及密码文件已确认被Git忽略。

以上为前一步环境检查。现已额外执行20项应用测试、6项真实数据库集成测试、Alembic基线迁移及独立进程HTTP故障检查，详见[模块0验证记录](../learning/00-foundation-verification.json)。Starlette当前对测试依赖httpx给出弃用提示，锁定组合仍通过本轮测试；后续依赖升级时迁移至其支持的测试客户端，不屏蔽提示。业务规则测试、真实模型评测、业务表迁移、Docker及远程CI尚未执行。

详见[本轮导读与排障](../learning/00-environment.md)及[验证记录](../learning/00-environment-verification.json)。

实现依据：[uv项目管理](https://docs.astral.sh/uv/guides/projects/)、[PostgreSQL initdb](https://www.postgresql.org/docs/17/app-initdb.html)、[pg_ctl](https://www.postgresql.org/docs/17/app-pg-ctl.html)、[SQLAlchemy psycopg驱动](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg)。
