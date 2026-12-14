# 模块1身份与对话归属图

状态：2026年11月1日，图已按实现与测试校正，并由Mermaid 12.2.0解析、渲染为SVG/PNG和目视检查。API能力限于账号登录、当前身份、登出、个人对话容器和管理审计；消息、修读记录、培养方案发布与Agent均未实现。

代码带读见[模块1导读](../learning/01-identity-and-access.md)，测试和未验证边界见[模块1审查](../learning/01-identity-and-access-review.md)。

## 身份与对话归属时序

![身份校验、对话归属与审计权限时序](module-01-access-sequence.png)

[SVG预览](module-01-access-sequence.svg) · [独立Mermaid源码](module-01-access-sequence.mmd)

阅读时抓住三处边界：密码校验名额满时立即429；认证成功后仍由数据库逐请求确认令牌和当前账号；读取/改名对话时把资源ID和当前用户ID一起放进查询。`admin`只获得审计接口权限，不会因此读到别人的对话。数据库连接故障或连接池等待超时返回503，未预期程序缺陷返回500。

```mermaid
sequenceDiagram
    participant client as 调用方
    participant api as API与请求中间件
    participant auth as 身份服务
    participant worker as 口令校验线程
    participant db as PostgreSQL

    client->>api: POST /api/auth/login，账号与口令
    api->>api: 来源限速与请求参数校验
    alt 来源超限或参数非法
        api-->>client: 429 或 422，不进入身份服务
    else 请求可继续
        api->>auth: 开始登录校验
        auth->>db: 查账号与密码摘要
        auth->>db: 回滚只读事务，先归还连接
        auth->>auth: 申请口令校验名额，最多2个且不排队
        alt 两个名额都被占用
            auth-->>api: 立即拒绝
            api-->>client: 429 Retry-After=1
        else 获得名额
            auth->>worker: 在线程中验证Argon2口令
            alt 口令校验抛异常
                worker-->>auth: 异常
                auth->>auth: finally归还校验名额
                api-->>client: 安全500，不返回令牌
            else 校验已完成
                worker-->>auth: 匹配或不匹配
                auth->>auth: finally归还校验名额
                auth->>db: 再读账号并核对状态与密码摘要
                alt 口令错误、账号禁用或校验期间密码变化
                    auth->>db: 提交拒绝审计，不创建登录凭证
                    api-->>client: 401与WWW-Authenticate: Bearer
                else 校验成功且账号可用
                    auth->>db: 同一事务保存令牌摘要与登录审计
                    api-->>client: 200，仅响应中返回原始令牌
                end
            end
        end
    end

    client->>api: 携Bearer读取或改名自己的对话
    api->>auth: 解析凭证并取得当前身份
    auth->>db: 按令牌摘要检查到期、撤销与账号状态
    alt 凭证无效、过期、撤销或账号禁用
        api-->>client: 401与请求ID
    else 凭证有效
        api->>db: 查询或更新同时限定对话ID与当前账号
        alt 不存在或不属于当前账号
            api-->>client: 404，不透露他人资源是否存在
        else 归属符合
            opt 修改标题
                api->>db: 同一事务保存改名与审计
            end
            api-->>client: 200与请求ID
        end
    end

    client->>api: GET /api/admin/audit-events
    api->>auth: 检查当前身份的数据库角色
    alt member
        auth-->>api: 缺少管理员权限
        api-->>client: 403
    else admin
        auth->>db: 分页读取审计元数据
        db-->>api: 不含密码、令牌和对话正文
        api-->>client: 200
    end

    Note over api,db: 连接或连接池超时返回503；未预期程序错误返回安全500
```

## 四张表及数据关系

![模块1数据模型](module-01-data-model.png)

[SVG预览](module-01-data-model.svg) · [独立Mermaid源码](module-01-data-model.mmd)

`resource_id`只是审计记录指向某个目标的通用标识，不建立外键；否则审计事件的生命周期会被具体业务表耦合。`actor_id`允许为空，用于没有已认证用户的拒绝事件。密码摘要和令牌摘要不是原文。

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : holds
    USERS ||--o{ CONVERSATIONS : owns
    USERS o|--o{ AUDIT_EVENTS : acts
    USERS {
        uuid id PK
        string username UK "lowercase check"
        string password_hash "Argon2 digest"
        string role "member or admin check"
        boolean is_active
        datetime created_at
    }
    AUTH_SESSIONS {
        uuid id PK
        uuid user_id FK
        string token_hash UK "raw token is never stored"
        datetime created_at
        datetime expires_at
        datetime revoked_at
    }
    CONVERSATIONS {
        uuid id PK
        uuid owner_id FK
        string title "1..120, not blank check"
        datetime created_at
    }
    AUDIT_EVENTS {
        uuid id PK
        uuid actor_id FK "nullable for anonymous events"
        string action
        string outcome
        uuid resource_id "generic target identifier, no FK"
        string request_id
        datetime created_at
    }
```
