# 课径项目导航：要找什么，从这里进

更新于 2026-12-20。v0.6.0 已完成真实模型工具调用、回退和基础评测。学校 8 份方案仍待审，仅在本机验证。

## 常用位置

| 我想找什么 | 打开哪里 |
| --- | --- |
| 核对课程、比较培养要求与个人缺项 | [验收目标](modules/05-plan-facts.md)、[代码导读与面试](learning/05-plan-facts.md)、[结果](learning/05-plan-facts-verification.json)、[只读检查](../scripts/check_plan_answers.py)、[流程图](diagrams/module-05-facts.svg) |
| 直接打开界面、演示与部署 | [运行步骤](guides/running-kejing.md)、[部署恢复](guides/deployment.md)、[初版交付](learning/07-delivery.md)、[本轮证据](learning/06-controlled-agent-verification.json) |
| 查询、比较、个人核验与 Agent 核心代码 | [模块4](learning/04-evidence-query.md)、[模块5](learning/05-business-tools.md)、[模块6](learning/06-controlled-agent.md)、[本轮图](diagrams/module-04-07-guide.md) |
| 查 v0.6.0 模型验收与简历证据 | [任务书](modules/06-controlled-agent.md)、[导读](learning/06-controlled-agent.md)、[逐题结果](learning/06-controlled-agent-verification.json)、[原题](evaluation/model-acceptance.json)、[脚本](../scripts/evaluate_agent.py)、[模型流程](diagrams/module-06-live.svg)、[简历边界](guides/resume-evidence.md) |
| 排查模型回答或回退 | [执行图](../app/modules/assistant/graph.py)、[范围与引用](../app/modules/assistant/guardrails.py)、[工具](../app/modules/assistant/tools.py)、[回归测试](../tests/api/test_live_agent.py) |
| 真实培养方案放在哪里、怎样核对课程表 | [归档位置与验证](learning/03-plan-review.md)、[PDF 版式](../app/modules/imports/plan_pdf.py)、[课程核对](../app/modules/publications/plan_review.py)、[回归](../tests/api/test_plan_review.py) |
| 当前规则版本保存与启用 | [任务](modules/03-rule-versions.md)、[导读与操作](learning/03-rule-versions.md)、[证据](learning/03-rule-versions-verification.json)、[服务代码](../app/modules/publications/rule_service.py) |
| 课程规则草稿与待确认项 | [任务](modules/03-plan-rules.md)、[导读](learning/03-plan-rules.md)、[证据](learning/03-plan-rules-verification.json)、[规则代码](../app/modules/publications/rules.py) |
| 当前架构与原文版本管理 | [架构](design/system-design.md)、[任务书](modules/03-source-publication.md)、[操作](guides/source-publication.md)、[导读](learning/03-source-publication.md)、[证据](learning/03-source-publication-verification.json)、[图](diagrams/module-03-guide.md) |
| 模块2资料导入、使用与证据 | [任务书](modules/02-document-import.md)、[操作说明](guides/document-import.md)、[交付导读](learning/02-document-import.md)、[验证记录](learning/02-document-import-verification.json)、[流程/状态/ER图](diagrams/module-02-guide.md) |
| 模块1任务、代码导读、审查与验证 | [模块任务书](modules/01-identity-and-access.md)、[代码导读](learning/01-identity-and-access.md)、[审查与验证](learning/01-identity-and-access-review.md)、[时序与ER图](diagrams/module-01-guide.md) |
| 自己问过的问题、解决方法、后续验证与面试追问 | [问题与验证记录](learning/questions-and-validation.md) |
| 现在学到哪里、模块1/0怎么读 | [问题记录的学习位置](learning/questions-and-validation.md#当前学习位置)、[模块1导读](learning/01-identity-and-access.md)、[模块0导读](learning/00-foundation.md) |
| 启动、停止数据库，运行API与测试 | [开发环境操作](guides/development-environment.md)、[统一脚本入口](../scripts/dev.ps1) |
| 看真实代码 | 下方“代码按功能定位” |
| 看项目做什么、以后做什么 | [业务范围](design/product-scope.md)、[总体设计](design/system-design.md)、[模块路线](design/project-roadmap.md) |
| 找图 | [图目录](diagrams/README.md) |
| 看测试结果与未验证项 | [模块1验证记录](learning/01-identity-and-access-verification.json)、[模块0历史验证](learning/00-foundation-verification.json)、各模块导读 |
| 看开发约定和skill | [项目约定](../AGENTS.md)、[技能接入说明](guides/third-party-skills.md) |

## 当前目录，每类内容放一个地方

```text
项目根目录/
├─ README.md                  项目说明、常用入口、最短启动步骤
├─ AGENTS.md                  AI开发与交付约定
├─ GLOSSARY.md                统一领域词义
├─ app/                       后端运行代码
│  ├─ __main__.py             python -m app启动入口
│  ├─ main.py                 创建应用、注册组件、管理生命周期
│  ├─ config.py               配置读取与校验
│  ├─ database.py             数据库引擎、连接池、版本探测
│  ├─ health.py               存活与就绪接口
│  ├─ observability.py        请求ID、中间件、日志与安全错误响应
│  └─ modules/               identity身份、conversations对话、imports资料导入、publications原文规则版本、catalog查询比较、studies个人核验、assistant编排执行
├─ frontend/                  React界面、样式、锁定依赖与Playwright流程\n├─ tests/                     自动化测试
│  ├─ conftest.py             两类测试共享的fixture
│  ├─ api/                    无需真实数据库的HTTP应用测试
│  └─ integration/            使用真实PostgreSQL的集成测试
├─ migrations/                数据库结构版本与迁移
├─ scripts/                   开发、环境检查与验证脚本
│  └─ dev.ps1                 日常操作统一入口
├─ docs/
│  ├─ README.md               本导航及目录规范
│  ├─ design/                 业务范围、总体设计与项目路线
│  ├─ guides/                 环境、流程、技能与版本操作说明
│  ├─ modules/                各模块任务书与验收要求
│  ├─ learning/               代码导读、用户提问与验证记录
│  ├─ diagrams/               图目录、Mermaid源码、SVG和PNG
│  └─ third-party/            第三方许可证
├─ .agents/skills/            项目使用的技能与原版资源
├─ .github/workflows/         CI配置
├─ .env.example              无真实密码的配置示例
├─ pyproject.toml / uv.lock   依赖声明、规范配置与精确版本
├─ alembic.ini                迁移入口配置
├─ Dockerfile / compose.yaml 容器与本地编排配置
├─ .venv/                     本地Python环境，不提交
└─ .local/                    本地数据库、运行日志和临时诊断，不提交
```

实际存在的`app/__init__.py`及Git、Docker忽略配置等辅助文件在树中省略；未来业务目录在模块真正实现时创建，不提前建立空目录。真实`.env`包含本机配置，不提交，也不要把内容复制到学习记录。

## 代码按功能定位

| 目的 | 文件与关键位置 |
| --- | --- |
| 看程序从哪里启动 | [app/__main__.py](../app/__main__.py)，`main()` |
| 看应用如何组装、资源何时清理 | [app/main.py](../app/main.py)，`create_app()`与`lifespan()` |
| 修改或理解配置校验 | [app/config.py](../app/config.py)，`Settings`与`load_settings()` |
| 修改或理解连接池、迁移版本要求 | [app/database.py](../app/database.py)，`Database.__init__()`、`probe()`与`close()` |
| 查存活/就绪接口和失败分支 | [app/health.py](../app/health.py)，`live()`与`ready()` |
| 查请求ID、日志和安全错误响应 | [app/observability.py](../app/observability.py)，`RequestContextMiddleware`、`JsonFormatter`与`error_response()` |
| 查登录、凭证、权限与本地建号 | [identity/router.py](../app/modules/identity/router.py)、[service.py](../app/modules/identity/service.py)、[dependencies.py](../app/modules/identity/dependencies.py)、[provision.py](../app/modules/identity/provision.py) |
| 查个人对话归属与修改事务 | [conversations/router.py](../app/modules/conversations/router.py)、[repository.py](../app/modules/conversations/repository.py)、[service.py](../app/modules/conversations/service.py) |
| 查资料提交、去重与私有原文件 | [imports/router.py](../app/modules/imports/router.py)、[service.py](../app/modules/imports/service.py)、[storage.py](../app/modules/imports/storage.py) |
| 查审核发布、版本竞争与回退 | [publications/router.py](../app/modules/publications/router.py)、[service.py](../app/modules/publications/service.py)、[models.py](../app/modules/publications/models.py)、[真实数据库测试](../tests/integration/test_publications.py) |
| 查持久任务、提取、重试与恢复 | [imports/models.py](../app/modules/imports/models.py)、[worker.py](../app/modules/imports/worker.py)、[parser.py](../app/modules/imports/parser.py) |
| 验证解析边界及真实导入链路 | [解析测试](../tests/api/test_import_parser.py)、[真实数据库与进程测试](../tests/integration/test_imports.py) |
| 看HTTP、配置、超时和请求ID测试 | [tests/api/test_foundation.py](../tests/api/test_foundation.py) |
| 看模块0真实数据库迁移、池耗尽与恢复测试 | [tests/integration/test_database_integration.py](../tests/integration/test_database_integration.py) |
| 看身份与权限的应用/真实集成测试 | [tests/api/test_identity.py](../tests/api/test_identity.py)、[tests/integration/test_identity.py](../tests/integration/test_identity.py)，集成库共用[conftest.py](../tests/integration/conftest.py) |
| 看迁移如何执行、有哪些版本 | [migrations/env.py](../migrations/env.py)、[迁移版本目录](../migrations/versions/) |
| 管理本项目便携数据库 | [scripts/local_postgres.py](../scripts/local_postgres.py)、[下载来源清单](../scripts/postgres-binaries.json) |
| 检查环境与普通角色连接 | [scripts/check_environment.py](../scripts/check_environment.py) |
| 在独立测试库运行集成测试 | [scripts/test_integration.py](../scripts/test_integration.py) |
| 实际停库、恢复并检查独立API进程 | [scripts/smoke_foundation.py](../scripts/smoke_foundation.py)，会短暂停止本项目开发库 |

导读中的行号以当前代码为准；本导航优先记录函数名，避免仅靠容易变化的行号找代码。

## 文档按用途归档

| 目录 | 文件与职责 |
| --- | --- |
| design/ | [product-scope.md](design/product-scope.md)定义范围；[system-design.md](design/system-design.md)定义总体设计；[project-roadmap.md](design/project-roadmap.md)安排实施顺序 |
| guides/ | [getting-started.md](guides/getting-started.md)说明协作步骤；[development-environment.md](guides/development-environment.md)记录操作命令与环境；[development-workflow.md](guides/development-workflow.md)记录参考流程取舍；[third-party-skills.md](guides/third-party-skills.md)记录技能来源与适配；[versioning.md](guides/versioning.md)说明提交、版本与同步 |
| modules/ | [00-foundation.md](modules/00-foundation.md)及后续任务书：目标、边界、输入输出和验收 |
| learning/ | [00-environment.md](learning/00-environment.md)、[00-foundation.md](learning/00-foundation.md)、[01-identity-and-access.md](learning/01-identity-and-access.md)：模块导读；对应`*-verification.json`：实际验证条件与结果；[questions-and-validation.md](learning/questions-and-validation.md)：持续追加用户问题、解决与验收待办 |
| diagrams/ | [README.md](diagrams/README.md)统一索引；[模块0图](diagrams/module-00-guide.md)与[模块1图](diagrams/module-01-guide.md)保存图源码及PNG/SVG，并标明设计稿或实现记录 |

## 后续新增代码与文件的规则

1. **先找职责，再定位置。** 应用运行逻辑放app，测试放tests，迁移放migrations，命令脚本放scripts，说明和学习记录放docs；运行数据及一次性诊断产物放被忽略的.local。根目录保留必要入口与工具配置。
2. **当前底座保持小而清楚。** 现有六个主要应用文件按上表定位，不为目录好看拆出空层。新增身份、培养方案、修读记录、检索或Agent业务时，按实际领域放到`app/modules/<领域>/`，同步更新本导航。
3. **业务模块按需要分工。** `router.py`负责HTTP输入输出与调用；`service.py`负责业务流程与规则；数据库访问、模型、参数结构分别在需要时拆到`repository.py`、`models.py`、`schemas.py`。不把SQL、模型调用、学分计算和权限逻辑全堆进路由，也不为凑层次创建空文件。
4. **测试按验证边界存放。** 当前HTTP应用测试在tests/api，真实依赖测试在tests/integration；共享fixture放tests/conftest.py。新测试文件使用明确主题的`test_<主题>.py`，能从名字判断验证对象。
5. **名称表达职责。** Python目录、模块、函数和变量用snake_case，类用PascalCase，常量用UPPER_SNAKE_CASE；新增公共接口写清输入输出与类型。避免`test1.py`、`tmp_fix.py`、`final2.py`或没有明确边界的杂物文件。
6. **格式由工具统一。** 使用项目既有Ruff与格式配置、Python 3.12和uv锁定依赖；注释说明设计理由、业务条件和失败边界，教学解释放导读，不把长篇聊天塞进源码。
7. **同一内容只有一个维护位置。** 用户问题追加到现有问题记录；模块导读按编号更新；其他文档链接引用，不复制出“最终版”“补充版”。专题图与证据跟随所属模块，禁止在根目录随手存放。
8. **改位置必须改引用。** 移动文件时同时更新导入、脚本、CI、文档与技能中的路径，检查链接和测试发现；涉及行为变化时运行对应测试。交付时给出“用途—目录—文件/函数”，不只甩文件名。

2026年10月29日整理：将8份原先平铺的文档归档到design/guides，测试归档到api/integration，并修正文档引用。应用入口、API代码、脚本命令与数据库数据位置保持原有约定。历史验证JSON保留原运行日期，不重写成新成绩。

整理验证：本地文件链接与旧路径检查、Ruff和格式检查通过；20项应用测试与6项真实数据库集成测试复跑通过，两个测试文件内容未改变。具体条件及未运行项记在[Q09](learning/questions-and-validation.md#q09-代码要有规范不要乱七八糟存放想找个东西都找不到)。
