# 课径 Kejing Agent

专业比较与修读规划 Agent，面向同一学院的专业认知与培养要求查询。当前处于后端与规则建设阶段，RAG、Agent 编排和用户界面正在后续规划中。

[项目仓库](https://github.com/LYX-shb/kejing-agent) · [项目导航](docs/README.md) · [总体架构](docs/diagrams/overall-design.md) · [最新交付](docs/learning/03-plan-rules.md)

面向两类用户：帮助报考本校该学院的考生理解交叉专业的差异与培养侧重，为自主排列专业志愿顺序提供依据；帮助在校生查询适用培养方案，并结合个人修读记录掌握进度。以完整后端、可追溯RAG和受约束Agent构建业务闭环。

本项目从零构建。AI 负责编码，每个模块完成后带读核心代码、检查问题并练习面试追问。

采用同一个用户界面与统一对话入口，支持专业比较、培养要求查询和个人修读进度核验。两类人群共享这些功能，个人记录和管理操作按权限访问。

2026 年 12 月 14 日，模块 3 已增加[课程规则草稿](docs/learning/03-plan-rules.md)。8 份执行计划的 768 条课程生成 196 项分层规则，配套、跨门类及外部课程目录待确认。61 项应用测试、60 项真实数据库测试通过。资料全部待审，规则尚不能用于个人进度判断。开发库为 0004_sources，学生查询、RAG 与 Agent 仍待实现。

## 快速定位

| 要找什么 | 从这里打开 |
| --- | --- |
| 最新规则草稿、课程核对与待确认项 | [规则交付](docs/learning/03-plan-rules.md)、[真实资料验证](docs/learning/03-plan-review.md)、[流程图](docs/diagrams/module-03-guide.md) |
| 原文审核发布、版本回退与架构升级 | [版本管理交付](docs/learning/03-source-publication.md)、[操作说明](docs/guides/source-publication.md)、[流程与ER图](docs/diagrams/module-03-guide.md) |
| 模块2做了什么、怎样导入资料 | [模块2交付](docs/learning/02-document-import.md)、[操作说明](docs/guides/document-import.md)、[流程和状态图](docs/diagrams/module-02-guide.md) |
| 找代码、文件位置、存放规范 | **[项目总导航](docs/README.md)** |
| 查看模块1执行清单与审查历史 | [固定执行清单](docs/guides/luna-module-01-handoff.md)、[当前审查与验证](docs/learning/01-identity-and-access-review.md) |
| 我问过的问题、解决方法、后续验证、面试追问 | **[问题与验证记录](docs/learning/questions-and-validation.md)** |
| 按需读核心代码 | **[模块2导入导读](docs/learning/02-document-import.md)**、[模块1身份与对话归属导读](docs/learning/01-identity-and-access.md)、[模块0底座导读](docs/learning/00-foundation.md) |
| 启动、停止、配置、运行测试 | [开发环境操作](docs/guides/development-environment.md) |
| 总体方案和后续开发顺序 | [总体设计](docs/design/system-design.md)、[模块路线](docs/design/project-roadmap.md) |

## 本地运行

在项目目录执行；由AI操作时不要求用户手动输入：

```powershell
# 初次准备；已有环境可跳过
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 setup
# 启动数据库，应用迁移，再启动API（当前终端持续运行）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 start
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 migrate
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 run
```

访问[API交互文档](http://127.0.0.1:8000/docs)、[存活检查](http://127.0.0.1:8000/health/live)和[就绪检查](http://127.0.0.1:8000/health/ready)。API没有自启服务，需先运行上述启动命令。模块0无需模型API Key。

运行应用测试使用`dev.ps1 test`，真实数据库集成使用`dev.ps1 integration`。详细命令、配置与验证边界见[开发环境](docs/guides/development-environment.md)，先学习[模块0代码导读](docs/learning/00-foundation.md)。

处理资料还需在另一个终端执行`dev.ps1 worker`。API与Worker共享持久文件目录；当前没有上传页面，见[资料导入操作](docs/guides/document-import.md)。

## 现在可以直接使用

在本项目的聊天中输入：

```text
$agent-module-delivery 带我读模块0，沿一次 /health/ready 请求解释核心代码，再检查失败路径并练习面试。
```

模块完成后可以继续：

```text
按项目约定带我读刚完成的模块，先定位核心入口和三到五处关键函数，再检查失败路径和测试盲区。
```

遇到问题时可以输入：

```text
$agent-module-delivery 排查这个问题：先建立可重复的失败场景，给出证据，再修复并回归，最后带我读关键差异。
```

若新技能尚未出现在选择器中，可以直接要求读取 `.agents/skills/agent-module-delivery/SKILL.md` 后执行；这也能使用完整流程。

完整文件目录、代码按功能定位和新增文件规范统一维护在[项目总导航](docs/README.md)。

## 迭代保存

本项目以 Kejing Agent 为名保存在用户指定的公开仓库 [LYX-shb/kejing-agent](https://github.com/LYX-shb/kejing-agent)，后续按模块提交代码、测试、图与导读。历史验证记录保留当时状态，当前提交和远程状态以 Git 为准。仓库托管范围为代码和文档，API 与数据库需要单独运行。

培养方案原件、提取明细、本地数据库及真实配置保存在被忽略的 `.local/` 和 `.env` 中。复现实测需提供自己的资料，自动化测试使用明确标注的合成样例。第三方技能来源和许可见[接入记录](docs/guides/third-party-skills.md)。
