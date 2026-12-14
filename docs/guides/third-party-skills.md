# 社区技能来源与接入记录

接入日期：2026年10月27日。安装范围为本项目的.agents/skills，未写入全局技能目录。

## 已安装

| 技能 | 用途 | 来源版本 |
| --- | --- | --- |
| grill-with-docs | 显式调用后澄清设计，并结合领域术语与决策文档 | mattpocock/skills，5beb35b040e3de97e54fa9e386d7e42d15c295c2 |
| grilling | grill-with-docs的需求访谈依赖 | 同上 |
| domain-modeling | grill-with-docs的领域建模依赖 | 同上 |
| diagnosing-bugs | 实际故障的复现、诊断、修复与回归 | 同上 |
| design-doc-mermaid | 流程、时序、ER、状态与架构图 | SpillwaveSolutions/design-doc-mermaid，c36d83503d2ba9c1e51638dc2d8a34758a377dea |

原始来源：

- https://github.com/mattpocock/skills
- https://github.com/SpillwaveSolutions/design-doc-mermaid

mattpocock技能的MIT许可证保存在[许可证文件](../third-party/mattpocock-skills-LICENSE)。安装版本的design-doc-mermaid根目录未附独立LICENSE文件，来源信息保留在此，不自行声明其许可证。

## Codex兼容适配

grill-with-docs原版使用disable-model-invocation前置字段，并要求调用客户端特定的Skill工具。本项目做了两处适配：移除本地格式校验不支持的前置字段；将入口改为读取两个已安装的同级技能。上游agents/openai.yaml中的allow_implicit_invocation: false保持不变，保留显式调用方式。

其余技能内容保持安装版本。遇到引用的工具或资源不可用时，依据当前环境选择实际存在的替代能力并说明结果，不能宣称调用了不存在的工具。

原版grilling包含多轮提问与确认流程，仅在用户明确要求该设计访谈时使用。已确认的项目事实与授权继续有效；不为每项例行操作重复申请许可。本地agent-module-delivery继续负责每模块的实现、验证、代码导读与面试学习。

## 图的使用与验证

本项目保留.mmd源码及便于预览的SVG、PNG图片，并在Markdown中链接源码、嵌入预览。先验证语法并渲染，再将图嵌入文档。图必须说明是设计稿还是实现记录；实现后按真实代码更新，不能把设计图当成运行证据。

本次渲染使用Mermaid 12.2.0与隔离的无界面浏览器。Mermaid包来自官方npm源并校验SHA-512完整性，工具运行依赖放在临时目录，未给Python后端增加Node业务依赖。本方法使用Mermaid原生解析与SVG渲染作为验证，不声称执行了未安装的mmdc命令。

## 尚未安装

tdd与code-review原版尚未安装；相关工程方法已包含在项目本地工作流中。CodeGraph与外部MCP按实际代码规模、服务和访问需求接入。

## 调用示例

```text
$grill-with-docs 澄清本模块的业务边界、异常场景和设计取舍，结合当前任务书和已有项目约定。
```

```text
$design-doc-mermaid 为当前模块画流程图和关键时序图；设计阶段标注设计稿，实现后对照代码校正。
```

```text
$diagnosing-bugs 排查这个可复现问题，先建立失败验证，再验证原因、修复并回归。
```

技能已放入项目发现目录。若后续会话的技能列表尚未刷新，可重启Codex后检查；本轮已直接读取其SKILL.md并遵循适用指引。安装、格式校验和一次图渲染不能代替未来具体任务的行为验证。
