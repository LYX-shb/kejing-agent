# 总体设计配图

2026年12月14日架构更新：总体架构区分已实现模块与后续规划，实线为当前运行边界，虚线为尚未实现的界面、工具与模型。统一任务流和完整知识发布图仍为目标设计；原文发布实现另见[模块3第一部分](module-03-guide.md)。

[总体设计与实施计划](../design/system-design.md)

Mermaid代码块与同名.mmd源码保持一致；修改源码后须重新渲染并同步代码块。

## 总体架构

![总体架构设计稿](system-architecture.png)

[SVG](system-architecture.svg) · [源码](system-architecture.mmd)

```mermaid
flowchart TB
    ui["统一界面与对话入口（待实现）"] -.-> api["FastAPI：身份、参数、请求ID"]
    subgraph online["API进程：模块化单体（已实现）"]
        identity["identity：登录、权限"]
        conversation["conversations：个人对话归属"]
        imports["imports：提交、去重、任务状态"]
        releases["publications：原文快照、审核、发布回退"]
    end
    api --> identity
    api --> conversation
    api --> imports
    api --> releases
    imports --> files[("私有原文件：内容摘要寻址")]
    imports --> db[("PostgreSQL：业务、持久任务、审计、版本")]
    releases --> db
    identity --> db
    conversation --> db
    worker["独立Worker：租约领取、隔离提取、恢复"] -->|"领取任务并提交结果"| db
    worker --> files
    subgraph planned["后续模块：虚线为规划，尚未实现"]
        agent["Agent：状态、补问、预算、停止"]
        gate["工具层：身份与范围约束、固定版本ID"]
        tools["RAG证据检索 / 完整课程比较与修读核验"]
        models["服务端LLM与Embedding适配"]
    end
    api -.-> agent
    agent -.-> gate
    agent -.-> models
    gate -.-> tools
    tools -.->|"课程规则与索引就绪后接入"| db
    tools -.-> models
    classDef actual fill:#e8f1ff,stroke:#245da8,color:#112b49
    classDef future fill:#f5f5f5,stroke:#777,color:#333,stroke-dasharray:5 5
    class api,identity,conversation,imports,releases,files,db,worker actual
    class ui,agent,gate,tools,models future
```

## 统一入口的任务执行

![统一入口的任务执行设计稿](unified-user-flow.png)

[SVG](unified-user-flow.svg) · [源码](unified-user-flow.mmd)

```mermaid
flowchart TD
    question["在同一界面提出问题"] --> scope["明确方案范围与所需输入"]
    scope --> ready{"条件与访问范围明确？"}
    ready -->|"否"| clarify["补问缺项或说明不可访问"]
    ready -->|"是"| choose["按目标选择与组合工具"]
    choose --> compare["专业比较：完整课程与差异"]
    choose --> search["要求查询：检索适用原文"]
    choose --> progress["修读核验：个人记录与规则"]
    compare --> feedback["检查工具结果、证据与缺失项"]
    search --> feedback
    progress --> feedback
    feedback --> again{"还需调用且预算允许？"}
    again -->|"是"| choose
    again -->|"否"| response["整理结果、出处或未完成原因"]
    response --> saved["保存需留存的会话与核验依据"]
    saved --> display["在同一界面展示最终结果"]

    classDef action fill:#E8F0FE,stroke:#355C9A,color:#172D4D
    classDef decision fill:#FFF1CC,stroke:#966700,color:#453000
    classDef result fill:#E6F4EA,stroke:#337044,color:#173D22
    class question,scope,choose,compare,search,progress,feedback action
    class ready,again decision
    class clarify,response,saved,display result
```

## 资料处理与版本发布

![资料处理与版本发布设计稿](knowledge-publication.png)

[SVG](knowledge-publication.svg) · [源码](knowledge-publication.mmd)

```mermaid
flowchart TD
    upload["管理员上传资料与来源"] --> task["校验并创建持久任务"]
    task --> dispatch["投递队列，失败可补偿"]
    dispatch --> build["Worker幂等解析与候选构建"]
    build --> valid{"处理与核对通过？"}
    valid -->|"否"| repair["记录失败或冲突，修正后重试"]
    repair --> build
    valid -->|"是"| candidate["完整候选：课程、规则与证据索引"]
    candidate --> release["检查权限与并发，事务切换发布指针"]
    release --> success{"发布成功？"}
    success -->|"否"| keep["保留旧有效版本，记录错误"]
    success -->|"是"| active["新请求固定到新发布版本"]
    active -.->|"发现问题时"| rollback["审计回退发布指针"]

    classDef action fill:#E8F0FE,stroke:#355C9A,color:#172D4D
    classDef decision fill:#FFF1CC,stroke:#966700,color:#453000
    classDef failure fill:#FCE8E6,stroke:#AD3434,color:#5F1717
    classDef result fill:#E6F4EA,stroke:#337044,color:#173D22
    class upload,task,dispatch,build,candidate,release action
    class valid,success decision
    class repair,keep failure
    class active,rollback result
```
