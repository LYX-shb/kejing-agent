# 总体设计配图

2026-12-20 更新。真实模型已在合成方案中完成工具调用。待审资料走本机路径，语义向量仍待实现。实线表示已实现，虚线表示规划。统一任务流和完整索引发布图保留设计稿，实际执行见[模块 6](module-06-live.svg)。

[总体设计与实施计划](../design/system-design.md)

Mermaid代码块与同名.mmd源码保持一致；修改源码后须重新渲染并同步代码块。

## 总体架构

![总体架构设计稿](system-architecture.png)

[SVG](system-architecture.svg) · [源码](system-architecture.mmd)

```mermaid
flowchart TB
    ui["React / TypeScript<br/>统一对话、比较、修读与管理"] --> api["FastAPI<br/>身份、参数、归属、请求ID"]
    subgraph online["模块化单体 API（已实现）"]
        identity["身份与个人对话"]
        catalog["固定版本查询与完整课程比较"]
        studies["个人记录快照与确定性核验"]
        assistant["LangGraph 受限编排<br/>步数、工具、超时、引用检查"]
        baseline["无密钥原文证据模式"]
        publication["原文与规则审核、启用、回退"]
    end
    api --> identity
    api --> catalog
    api --> studies
    api --> assistant
    api --> baseline
    api --> publication
    assistant -- "待审版本或故障" --> baseline
    assistant --> catalog
    assistant --> studies
    assistant -- "已审核版本 · 真实模型已用合成数据验证" --> model["服务端模型 API"]
    baseline --> catalog
    api --> queue["PostgreSQL 持久导入任务"]
    queue --> worker["独立 Worker<br/>有界子进程解析"]
    worker --> source["提取结果<br/>供管理员建立不可变候选"]
    source --> publication
    publication --> db[("PostgreSQL<br/>版本、指针、快照、执行与审计")]
    identity --> db
    studies --> db
    catalog --> db
    assistant --> db
    worker --> files[("私有原文文件")]
    catalog -. "后续扩展" .-> embedding["语义向量与独立质量评测"]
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
