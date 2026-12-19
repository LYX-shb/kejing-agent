# 课径 · Kejing Agent

帮助学生读懂同学院专业差异、查询适用培养要求，并根据个人课程记录核对修读进度。同一个界面，个人记录按账号隔离，管理入口按权限提供。

[项目导航](docs/README.md) · [使用与演示](docs/guides/running-kejing.md) · [总体架构](docs/diagrams/overall-design.md) · [本轮交付](docs/learning/06-controlled-agent.md) · [GitHub](https://github.com/LYX-shb/kejing-agent)

![Delivery checks](https://github.com/LYX-shb/kejing-agent/actions/workflows/backend.yml/badge.svg)

![统一工作台，合成演示资料](docs/images/workspace-desktop.png)

## 当前可用

**v0.6.0** 支持按原文逐行查课、比较完整培养要求、核对个人缺项和回看历史结果。后端采用 FastAPI、PostgreSQL、SQLAlchemy 和 Alembic，前端采用 React 和 TypeScript。

例如，同为《操作系统》，2024 级计算机科学与技术要求必修 3 学分，信息与计算科学列为选修 2 学分。课径展示各自的课程号、建议学期和原文位置，保留无法确定的互认条件。下图展示公开演示数据。

![对照学分分布、核心课程与共同课程号，合成数据](docs/images/comparison-desktop.png)

LangGraph 让模型按需选择原文查询、完整比较和本人修读核验。未配置模型、方案待审或模型调用失败时，服务端提供本机证据路径。网页不需要填写模型凭据。

**20 道固定验收题全部通过**。10 题实际调用模型，9 题由服务端直接处理，1 题模拟超时。合成方案与模拟成绩只用于验证调用链，真实学生问答质量和公网运行仍待验证。[逐题结果](docs/learning/06-controlled-agent-verification.json) · [执行流程](docs/diagrams/module-06-live.svg)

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

本机通过 102 项应用与替身测试、79 项 PostgreSQL 集成测试、9 条浏览器流程。另在真实模型参与下从页面完成查课与完整比较。真实学校资料只做本机验证，覆盖 196 条培养要求和 28 个两两组合。[模型验收与限制](docs/learning/06-controlled-agent.md) · [真实方案核对](docs/learning/05-plan-facts.md)。

| 目的 | 入口 |
| --- | --- |
| 找代码、文件与目录规范 | [项目导航](docs/README.md) |
| 了解边界和实现顺序 | [产品范围](docs/design/product-scope.md)、[交付范围](docs/design/delivery-plan.md) |
| 读本轮核心代码与面试点 | [原文查询](docs/learning/04-evidence-query.md)、[业务工具](docs/learning/05-business-tools.md)、[Agent](docs/learning/06-controlled-agent.md)、[界面与交付](docs/learning/07-delivery.md) |
| 读身份、导入和规则历史 | [模块1](docs/learning/01-identity-and-access.md)、[模块2](docs/learning/02-document-import.md)、[规则版本](docs/learning/03-rule-versions.md) |
| 找自己的问题与待验证项 | [持续记录](docs/learning/questions-and-validation.md) |
| 确认哪些可以写简历 | [展示依据](docs/guides/resume-evidence.md) |
| 了解采用的 skill | [技能来源与适配](docs/guides/third-party-skills.md) |

项目从零构建，旧仓库只作经验与反例。AI 编码和验证，用户通过方案讨论、核心代码导读与问题审查参与。可直接在聊天中说：“按 agent-module-delivery 带我读模块6，用通俗话沿一次真实请求讲清核心代码和取舍。”

模型服务凭据仅由仓库外的私有配置提供。学校原件、完整提取、数据库和账号不随仓库公开。
