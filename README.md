# 课径 · Kejing Agent

帮助学生读懂同学院专业差异、查询适用培养要求，并根据个人课程记录核对修读进度。同一个界面，个人记录按账号隔离，管理入口按权限提供。

[项目导航](docs/README.md) · [使用与演示](docs/guides/running-kejing.md) · [总体架构](docs/diagrams/overall-design.md) · [本轮交付](docs/learning/07-delivery.md) · [GitHub](https://github.com/LYX-shb/kejing-agent)

![Delivery checks](https://github.com/LYX-shb/kejing-agent/actions/workflows/backend.yml/badge.svg)

![统一工作台，合成演示资料](docs/images/workspace-desktop.png)

## 当前可用

0.4.0，无密钥本机交付：带出处的原文查询、完整课程比较、个人修读快照、成对对话、资料审核发布与回退。FastAPI、PostgreSQL、SQLAlchemy/Alembic 后端，React/TypeScript 前端。

LangGraph 受限工具编排及模型适配已实现并用替身验证。当前按用户要求先完成无需密钥的部分，页面使用原文证据模式；真实模型调用、语义 embedding 和模型质量尚未验收。公网环境未决定，已准备部署文件。

本机已有华南农业大学数学与信息学院（软件学院）2024 级 8 份真实资料、54 页、768 条课程记录，仍待审核，不随公开仓库上传。两份明确标注的合成方案用于公开流程复现。核验覆盖范围有限，未知条件保留，不作正式毕业认定。

## 本地启动

需要 Python 3.12、uv、Node 24、pnpm 11.25.0，以及 PostgreSQL；Windows 便携开发库操作见[环境说明](docs/guides/development-environment.md)。

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 setup
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 start
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 migrate
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 web-build
# 可选合成演示；本机账号写入被忽略的 .local/demo-accounts.json
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 demo
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 run
~~~

打开[课径界面](http://127.0.0.1:8000/)。导入资料需在另一个终端运行 dev.ps1 worker。公开仓库保存代码与文档，不代替后端服务部署。[容器与备份恢复](docs/guides/deployment.md) · [演示步骤](docs/guides/running-kejing.md)。

## 验证与学习

79 项应用/算法/模型替身测试、77 项真实 PostgreSQL 测试与 6 条浏览器流程通过。另有真实资料精确查找探测、有限本机负载测量和独立库备份恢复，详见[证据与限制](docs/learning/07-delivery.md)，不能包装为生产性能或模型准确率。

| 目的 | 入口 |
| --- | --- |
| 找代码、文件与目录规范 | [项目导航](docs/README.md) |
| 了解边界和实现顺序 | [产品范围](docs/design/product-scope.md)、[交付范围](docs/design/delivery-plan.md) |
| 读本轮核心代码与面试点 | [原文查询](docs/learning/04-evidence-query.md)、[业务工具](docs/learning/05-business-tools.md)、[Agent](docs/learning/06-controlled-agent.md)、[界面与交付](docs/learning/07-delivery.md) |
| 读身份、导入和规则历史 | [模块1](docs/learning/01-identity-and-access.md)、[模块2](docs/learning/02-document-import.md)、[规则版本](docs/learning/03-rule-versions.md) |
| 找自己的问题与待验证项 | [持续记录](docs/learning/questions-and-validation.md) |
| 确认哪些可以写简历 | [展示依据](docs/guides/resume-evidence.md) |
| 了解采用的 skill | [技能来源与适配](docs/guides/third-party-skills.md) |

项目从零构建，旧仓库只作经验与反例。AI 编码和验证，用户通过方案讨论、核心代码导读与问题审查参与。可直接在聊天中说：“按 agent-module-delivery 带我读模块5，用通俗话沿一次真实请求讲清核心代码和取舍。”

培养方案原件、完整提取、数据库、成绩、配置、账号和运行产物留在被忽略的 .local/ 与 .env。第三方技能和许可见接入说明；没有把未调用的模型或未运行的评测记为成果。
