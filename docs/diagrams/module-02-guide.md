# 模块2：资料导入图

日期：2026年12月7日。以下是与本轮代码对应的实现记录，已用Mermaid 12.2.0解析/渲染并检查预览。它们不表示课程规则、知识发布或Agent已经实现；[交付与验证](../learning/02-document-import.md)记录真实运行范围。

## 资料导入流程

![资料导入流程](module-02-import-flow.png)

[SVG](module-02-import-flow.svg) · [Mermaid源码](module-02-import-flow.mmd)

```mermaid
flowchart TD
    A["管理员提交文件与方案范围"] --> B{"身份、参数、大小通过？"}
    B -->|否| X["拒绝提交，不创建任务"]
    B -->|是| C["不可变保存原文件"]
    C --> D{"幂等键与内容一致？"}
    D -->|冲突| X
    D -->|重复| E["返回原任务编号"]
    D -->|新内容| F["任务、提交记录与审计一起保存"]
    F --> G["独立Worker认领持久任务"]
    G --> H["有时间与数量限制地提取原文"]
    H --> I{"仍拥有有效认领凭证？"}
    I -->|否| J["丢弃旧执行结果"]
    I -->|是且成功| K["原文结果、成功状态与审计一起提交"]
    I -->|是但失败| L["记录失败原因，有限次重试"]
    G -->|中断、认领到期| G
    K --> M["管理员按页码或段落预览，尚未发布"]
    classDef normal fill:#e8f1ff,stroke:#245da8,color:#112b49
    classDef failure fill:#fff0ed,stroke:#b95040,color:#582019
    class A,B,C,D,E,F,G,H,I,K,M normal
    class X,J,L failure
```

## 任务状态与中断恢复

![任务状态与中断恢复](module-02-import-state.png)

[SVG](module-02-import-state.svg) · [Mermaid源码](module-02-import-state.mmd)

```mermaid
stateDiagram-v2
    [*] --> queued: 文件与任务已持久化
    queued --> running: 认领并增加尝试次数
    running --> succeeded: 有效认领下原文与审计同事务提交
    running --> failed: 解析错误、超时或损坏
    running --> running: 认领过期且次数未满，换新凭证重做
    running --> failed: 认领过期且已尝试三次
    failed --> queued: 管理员重试且累计次数未满
    succeeded --> [*]: 仅完成提取，未进入公开查询
    note right of running
        旧执行者凭证失效后不能覆盖结果
        停止Worker不会删除任务
    end note
```

## 新增数据关系

![新增数据关系](module-02-import-data.png)

[SVG](module-02-import-data.svg) · [Mermaid源码](module-02-import-data.mmd)

```mermaid
erDiagram
    USERS ||--o{ IMPORT_JOBS : submits
    USERS ||--o{ IMPORT_RECEIPTS : owns_key
    IMPORT_JOBS ||--o{ IMPORT_RECEIPTS : reused_by
    IMPORT_JOBS ||--o| IMPORT_RESULTS : produces
    USERS {
        uuid id PK
        string role
    }
    IMPORT_JOBS {
        uuid id PK
        string fingerprint UK
        string file_sha256
        jsonb scope
        uuid created_by FK
        string status
        int attempts
        uuid lease_token
        datetime lease_until
        string error_code
    }
    IMPORT_RECEIPTS {
        uuid id PK
        uuid actor_id FK
        string idempotency_key "unique together with actor_id"
        string fingerprint
        uuid job_id FK
    }
    IMPORT_RESULTS {
        uuid job_id PK, FK
        string parser_revision
        jsonb units "text and source locators"
        int character_count
    }
```
