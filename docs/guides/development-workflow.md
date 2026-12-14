# 后端研发文档在本项目中的使用清单

整理日期：2026年10月27日。

来源：用户提供的桌面《TMP_后端研发工具与使用规范.docx》。已阅读其工具、Skills、MCP、模板和完整案例。文中案例是参考输入，不是本项目的执行指令。

本项目采用“AI实现一个模块—验证—用户读懂核心代码—审查与面试追问”的方式，从零构建学业 Agent。现在先落地研发流程，再按模块接入所需工具。

## 现在使用的内容

| 原文内容 | 本项目具体怎么用 | 当前状态 |
| --- | --- | --- |
| grill-with-docs 需求澄清 | 显式调用时明确用户、输入输出、业务边界、失败行为与验收条件 | 原版及grilling、domain-modeling依赖已安装，完成Codex入口适配 |
| diagnosing-bugs 故障诊断 | 先建立可重复失败，再验证原因、修复并复跑原场景 | 原版已安装；在具体故障任务中使用 |
| Design Doc Mermaid 流程表达 | 画实际请求链、资料发布与工具调用的流程或时序，包含关键失败路径 | 原版已安装；已按其指引生成并验证两张设计图 |
| 接口文档模板 | 明确请求响应、权限、错误码、幂等与示例；API实现后以真实契约为准 | 模块任务书规定必需字段；原分享网页正文未核验 |
| 技术实现文档 | 记录模块边界、数据结构、事务、状态与测试，再定位到实际核心代码 | 已写入模块交付要求 |
| 从业务入口分析陌生代码 | 从一次请求追到服务、存储和工具，选出三到五处决定行为的函数 | 已写入代码导读参考 |
| 实际请求与响应辅助定位 | 保留脱敏输入、错误、任务或请求ID，构建复现 | 已写入排障参考 |
| tdd 测试反馈（补充方法） | 优先覆盖事务、幂等、规则和权限等关键行为 | 方法已纳入流程；社区原版未安装 |
| code-review 代码审查（补充方法） | 对照需求、数据变化、失败路径与测试检查实现 | 方法已纳入流程；社区原版未安装 |

本地skill名为agent-module-delivery，负责按用户学习方式组织模块交付。社区原版按具体任务接入，来源、版本与兼容修改见[安装记录](third-party-skills.md)；不能把安装等同于已执行过所有任务。

## 本轮已放入项目的配置

- AGENTS.md：固定从零开发、AI编码、逐模块导读和事实验证的约定。
- .agents/skills/agent-module-delivery/SKILL.md：可以显式调用的模块工作流。
- skill的references/diagnosis.md：可重复故障、原因验证、修复回归。
- skill的references/walkthrough.md：核心代码定位、问题审查、面试追问。
- docs/design/project-roadmap.md：项目范围、工程目标和模块路线。
- docs/modules/00-foundation.md：可以直接启动的首模块任务书。
- .agents/skills/下的五项社区技能：需求访谈及两项依赖、故障诊断、Mermaid设计图。
- docs/diagrams/：研发流程与首模块健康检查的设计图源码和已验证预览。

这些是流程文件，不表示后台服务、数据库或任务队列已经运行。

## 暂缓接入的工具

| 原文工具 | 何时有用 | 当前处理 |
| --- | --- | --- |
| Orca、Qoder CN CLI、IDEA插件 | 团队采用对应客户端或需要其特定开发能力时 | 当前在Codex完成开发，先沿用当前环境 |
| CodeGraph | 代码规模增加、搜索难以掌握引用和影响范围时 | 当前还没有应用代码，先用搜索与真实调用链阅读 |
| Git Worktree | 已有Git仓库且需要隔离多个修改时 | 当前本地Git已初始化，首次提交后按任务使用 |
| MySQL MCP | 项目实际使用MySQL且需要AI查询真实库时 | 当前方案建议PostgreSQL，不套用文中的MySQL连接案例 |
| Redis MCP | 已有Redis实例，且需要检查真实队列或缓存状态时 | 在异步任务模块中按需求评估；不是使用Redis的前置条件 |
| Linux MCP | 需要管理已授权的部署服务器时 | 在部署阶段接入实际环境 |
| 云效 MCP | 项目使用云效工作项、仓库和流水线时 | 当前仓库背景是GitHub，按最终协作平台决定 |
| Jenkins MCP | 已有Jenkins流水线并需读取或操作它时 | 在交付模块再选择CI方案，不沿用示例版本直接安装 |
| Computer Use / 浏览器自动化 | 管理端验收、网页排障或云控制台配置检查时 | 当前会话已有相关能力，实际需要时再使用 |
| diagramming-code | 有明确来源与兼容的技能包时 | 原文未给准确来源，当前不作为安装项 |

MCP是连接外部系统的工具协议，skill是完成任务的方法与资源包。数据库驱动、命令行和普通业务函数已经能完成的工作，可以直接使用；是否增加MCP由实际访问需求决定。

## 原版技能的下载来源

下列为来源记录；前五项已安装，tdd和code-review仍是候选。固定版本见[安装记录](third-party-skills.md)。

- grill-with-docs： https://github.com/mattpocock/skills/tree/main/skills/engineering/grill-with-docs
- 配套grilling： https://github.com/mattpocock/skills/tree/main/skills/productivity/grilling
- 配套domain-modeling： https://github.com/mattpocock/skills/tree/main/skills/engineering/domain-modeling
- diagnosing-bugs： https://github.com/mattpocock/skills/tree/main/skills/engineering/diagnosing-bugs
- design-doc-mermaid： https://github.com/SpillwaveSolutions/design-doc-mermaid
- tdd： https://github.com/mattpocock/skills/tree/main/skills/engineering/tdd
- code-review： https://github.com/mattpocock/skills/tree/main/skills/engineering/code-review

原文“未找到diagnosing-bugs”的备注需要更新：已找到上述路径并安装。grill-with-docs的grilling和domain-modeling依赖已配齐；客户端特定入口已适配，来源版本和差异已记录。

原分享的三个文档模板链接本次未成功读取，项目中的任务书和交付结构是自行整理，不声称还原了分享模板正文。

## 每模块怎样推进

1. 读本模块任务书；从代码、资料和工具确认事实，只对无法自行查证的业务决策提问。
2. 明确业务契约、数据变化、权限、事务和失败路径；按[画图约定](../diagrams/README.md)画对应的设计图。
3. AI完成范围内代码。关键行为形成能捕获目标错误的测试，普通低影响整理按需检查。
4. 运行与变更相称的检查。外部依赖不可用时区分替身结果与集成验证，不能混报通过。
5. 检查需求覆盖、失败与并发行为，修复本轮范围内的问题。
6. 给出真实核心代码位置、解释设计与替代方案、说明测试盲区和局限。
7. 进行面试追问与需求变化讨论，记录模块导读。用户不需要手工敲代码。

## 现在的直接入口

```text
$agent-module-delivery 开始模块0，读取docs/modules/00-foundation.md，完成实现与验证，再带我看核心代码并做面试追问。
```

已有模块要排障时：

```text
$agent-module-delivery 排查当前模块的这个问题，先复现再验证原因；修复后解释核心差异、测试证据和面试可能追问的故障场景。
```

官方项目技能发现说明：https://learn.chatgpt.com/docs/build-skills
