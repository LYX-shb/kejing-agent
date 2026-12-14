# 模块3第一部分配图

2026年12月14日对照实现更新并完成Mermaid解析、SVG/PNG渲染与目视检查。仅原文审核发布，不含课程规则和索引发布。总体架构见[更新记录](overall-design.md)。

## 审核、发布、失败与回退

![审核、发布、失败与回退](module-03-publication-flow.png)

[SVG](module-03-publication-flow.svg) · [源码](module-03-publication-flow.mmd)

```mermaid
flowchart TD
    A["管理员选择提取成功的资料"] --> B{"范围、版本标签与原文完整？"}
    B -->|否| F["拒绝，不改当前版本"]
    B -->|是| C["建立不可变原文候选快照"]
    C --> D{"管理员确认范围、原文、冲突？"}
    D -->|拒绝| F
    D -->|确认| E["审批通过，仍未生效"]
    E --> G{"当前版本序号与预期一致？"}
    G -->|冲突| H["返回冲突，不覆盖别人的发布"]
    G -->|一致| I["指针、发布事件和审计同事务保存"]
    I -->|失败| F
    I -->|成功| J["当前原文版本生效，保留旧版"]
    J --> K["一次读取固定版本ID"]
    J --> L["按预期序号回退到本范围已生效旧版"]
    L --> G
    classDef normal fill:#e8f1ff,stroke:#245da8,color:#112b49
    classDef failure fill:#fff0ed,stroke:#b95040,color:#582019
    class A,B,C,D,E,G,I,J,K,L normal
    class F,H failure
```

## 数据关系（省略已有表字段与部分追踪字段）

![数据关系（省略已有表字段与部分追踪字段）](module-03-publication-data.png)

[SVG](module-03-publication-data.svg) · [源码](module-03-publication-data.mmd)

```mermaid
erDiagram
    USERS ||--o{ SOURCE_RELEASES : creates_reviews
    IMPORT_JOBS ||--o| SOURCE_RELEASES : snapshots
    SOURCE_RELEASES |o--o{ PUBLICATION_POINTERS : current
    SOURCE_RELEASES ||--o{ PUBLICATION_EVENTS : target
    SOURCE_RELEASES |o--o{ PUBLICATION_EVENTS : previous
    USERS ||--o{ PUBLICATION_EVENTS : operates
    SOURCE_RELEASES {
        uuid id PK
        uuid import_job_id FK,UK
        string scope_key "范围与版本标签联合唯一"
        string version_label
        string manifest_sha256
        jsonb scope
        jsonb units "固定原文快照"
        string review_status "pending / approved / rejected"
        uuid reviewed_by FK
    }
    PUBLICATION_POINTERS {
        string scope_key PK
        uuid release_id FK "首次发布前可空"
        int generation "并发保护序号"
    }
    PUBLICATION_EVENTS {
        uuid id PK
        string scope_key "与generation联合唯一"
        int generation
        uuid release_id FK
        uuid previous_release_id FK
        string action "publish / rollback"
        string reason
    }
```

ER中scope_key与release.scope_key相同的业务条件由服务校验；没有复合外键。后台直接改表不属于普通API的不可变保证。回退路径同样检查审批状态、同范围、摘要与曾生效记录，不能跳过发布校验。

## 执行计划核对

2026 年 12 月 14 日实现记录，已渲染并检查。建立候选由管理员单独发起，核对接口没有发布权限。

![执行计划核对](module-03-plan-review.png)

[SVG](module-03-plan-review.svg) · [源码](module-03-plan-review.mmd) · [验证](../learning/03-plan-review.md)

```mermaid
flowchart TD
    A["管理员上传执行计划"] --> B{"识别到执行计划表头？"}
    B -->|否| C["保留通用原文预览"]
    B -->|是| D["按页排好标题和课程行"]
    D -->|列错位或缺失| X["中止并核对原件"]
    D -->|提取完成| E["保存原文，建立待审版本"]
    E --> F{"摘要、专业和届别匹配？"}
    F -->|否| X
    F -->|是| G["分开读取学分要求和课程清单"]
    G -->|列不明或章节不完整| X
    G --> H["按章节核对，列出差异和页码"]
    H --> I["管理员查看核对表，保留待审状态"]
    classDef read fill:#e8f1ff,stroke:#245da8,color:#112b49
    classDef stop fill:#fff0ed,stroke:#b95040,color:#582019
    class A,B,D,E,F,G,H,I read
    class C,X stop
```

## 课程规则草稿

2026 年 12 月 14 日实现记录，已渲染检查。上级引用子项，配套待确认。

![课程规则草稿](module-03-plan-rules.png)

[SVG](module-03-plan-rules.svg) · [源码](module-03-plan-rules.mmd) · [验证](../learning/03-plan-rules.md)

```mermaid
flowchart TD
    A["管理员指定原文版本"] --> B{"权限、摘要与方案范围通过？"}
    B -->|否| X["拒绝生成"]
    B -->|是| C["读取完整章节、课程与说明"]
    C --> D{"汇总项还是直接课程要求？"}
    D -->|汇总| E["只引用子规则，不再累加课程"]
    D -->|直接要求| F["逐门要求、学分下限、任选或待确认"]
    E --> G["保留版本、课程行和页码"]
    F --> G
    G --> H{"有重复、错位或学分矛盾？"}
    H -->|是| I["保留证据并标出阻断问题"]
    H -->|否| J["生成规则草稿"]
    I --> J
    J --> K["配套、课程归属与跨组认定列为待确认"]
    K --> L["管理员核对，学生进度核验尚不可用"]
    classDef work fill:#e8f1ff,stroke:#245da8,color:#112b49
    classDef stop fill:#fff0ed,stroke:#b95040,color:#582019
    class A,B,C,D,E,F,G,H,J,K,L work
    class I,X stop
```
