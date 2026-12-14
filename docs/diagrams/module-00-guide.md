# 模块0配图与阅读指南

状态：健康时序按当前代码校正至模块2要求的`0004_sources`。模块0验证记录保留2026年10月28日的历史结果；`0001_baseline`只是历史起点。健康时序是实现记录；总体业务架构仍为设计稿。容器和CI配置未运行，Git提交待作者身份和远程目标。

[模块0任务书](../modules/00-foundation.md) · [真实代码导读](../learning/00-foundation.md) · [验证记录](../learning/00-foundation-verification.json)

先用流程图了解已完成范围，再沿时序图读一次请求。图源码与PNG/SVG由Mermaid 12.2.0解析、渲染；图正确和应用运行正确分别验证。本模块没有新增领域实体，不需要虚构业务ER图；Alembic只建立版本起点。

## 阅读重点

- 应用进程存活无需数据库或模型，live返回200。
- ready在默认2秒预算内检查数据库连接与迁移版本；连接错误、超时、缺版本分别返回安全503原因。超时取消是协作式的，清理可能增加耗时。
- 非预期程序异常返回500，避免掩盖Bug。
- 请求ID关联返回与日志，finally重置上下文。所有连接退出上下文时清理；连接成功且版本符合分支中显示归还，其余分支同样依靠上下文清理。
- 图中的原生数据库和连接池已在Windows真实验证，不代表Docker、远程部署或业务能力验证。

## 实施流程：本地完成与待验证项

![模块0实施进展](module-00-workflow.png)

[SVG](module-00-workflow.svg) · [Mermaid源码](module-00-workflow.mmd)

```mermaid
flowchart TD
    inspect["环境复查：完成"] --> setup["隔离环境、锁依赖与本地Postgres：完成"]
    setup --> scaffold["应用工厂与配置校验：完成"]
    scaffold --> database["连接池与迁移基线：完成"]
    scaffold --> logging["请求ID、JSON日志与安全异常：完成"]
    database --> health["存活与就绪接口：完成"]
    logging --> health
    health --> verify{"正常、断库、超时及恢复验证"}
    verify -->|"失败时"| fix["定位、修复并复跑失败场景"]
    fix --> verify
    verify -->|"本机通过"| learning["校正图、保存证据与核心代码导读"]
    learning --> container["容器与CI配置已编写，运行待验证"]
    learning --> version["本地文件已保存，Git提交与远程同步待身份及目标"]

    classDef done fill:#E6F4EA,stroke:#337044,color:#173D22
    classDef pending fill:#FFF1CC,stroke:#966700,color:#453000
    classDef failure fill:#FCE8E6,stroke:#AD3434,color:#5F1717
    class inspect,setup,scaffold,database,logging,health,learning done
    class verify,container,version pending
    class fix failure
```

## 健康检查：真实调用与失败分支

![模块0健康检查实现时序](module-00-health-sequence.png)

[SVG](module-00-health-sequence.svg) · [Mermaid源码](module-00-health-sequence.mmd)

```mermaid
sequenceDiagram
    participant caller as 调用方
    participant middleware as 请求中间件
    participant health as health路由
    participant pool as Database与连接池
    participant pg as PostgreSQL

    caller->>middleware: GET /health/live
    middleware->>health: 设置请求ID并调用live
    health-->>middleware: 200 status=alive，不查数据库
    middleware-->>caller: 响应与X-Request-ID

    caller->>middleware: GET /health/ready
    middleware->>health: 设置请求ID并调用ready
    Note over health,pg: asyncio超时预算默认2秒，覆盖等待连接、建连与SQL
    health->>pool: await database.probe()
    pool->>pg: 查询alembic_version
    Note over pool,pg: 当前就绪要求0004_sources
    Note over pool,pg: 0001_baseline仅为历史起点
    alt 连接成功且版本符合
        pg-->>pool: 版本符合
        pool-->>health: 检查通过并归还连接
        health-->>middleware: 200 status=ready
    else 版本表缺失或版本不符
        pool-->>health: SchemaNotReady
        health-->>middleware: 503 schema_not_ready
    else 连接或SQL错误
        pool-->>health: SQLAlchemyError
        health-->>middleware: 503 database_unavailable
    else 超过预算
        health->>pool: 取消探测并清理连接
        health-->>middleware: 503 database_timeout
    else 非预期代码异常
        health-->>middleware: 异常向外传播
        middleware->>middleware: 记录错误类型与位置
        middleware->>middleware: 构造500 internal_error
    end
    middleware-->>caller: 安全JSON与同一X-Request-ID
    middleware->>middleware: 记录耗时，重置请求上下文
```
