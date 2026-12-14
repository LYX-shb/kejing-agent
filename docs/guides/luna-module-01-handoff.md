# 给Luna的模块1固定执行指令

制定日期：2026年11月1日。工作目录：`D:\agent项目`。用户会自行转发本文件；本轮未向其他聊天发送消息或启动其他模型。

## 可直接发送的指令

在`D:\agent项目`继续已有模块1，严格按本文件逐项执行。设计与实现顺序已经确定，不需要你重新规划、询问技术栈或从零重写。先读取根AGENTS.md、docs/README.md、`.agents/skills/agent-module-delivery/SKILL.md`、docs/modules/01-identity-and-access.md及docs/learning/01-identity-and-access-review.md，理解当前工作树里已有的实现，然后执行下列L1至L5。每项完成留下实际命令与结果。模块2、RAG、前端与Agent均不进入本轮。

不要无条件保证成功。若既有代码与本清单明显冲突、关键验证失败且超出给定修改范围，保留脱敏错误与失败测试，报告“文件、触发输入、预期/实际、复现命令”，停止相关依赖任务交回审查；不要换架构、弱化断言、吞异常或编造运行结果。

## 固定方案，保持不变

1. 身份代码在`app/modules/identity/`，对话代码在`app/modules/conversations/`；测试仍在tests/api与tests/integration。现有router/service/repository/models/schemas职责不重排，不新增泛化框架或utils杂物文件。
2. 账号由本地交互命令创建，角色member/admin。使用已有Argon2哈希、随机Bearer令牌摘要、服务端过期撤销与逐请求角色查询；不改JWT、Cookie、不开放注册、不接学校登录。
3. owner_id由当前Principal注入；客户端额外字段拒绝。查询与更新同时限定资源ID和owner_id，未找到与他人资源均404。管理员只能按现有admin权限查看审计，不能默认绕过个人对话归属。
4. 业务写入与其审计一并提交；不在HTTP依赖结尾无条件commit。保持密码校验前释放读事务、校验后重新检查账号/哈希、密码校验满额429及finally释放名额。
5. `0002_identity`和Alembic版本表排除规则已验证，不编辑旧迁移、不删除版本表、不重新stamp掩盖不一致。本轮只增加指定测试、一个生命周期清理修整和文档/图交付。若新增字段/表才可能需要新迁移，本清单没有该要求。
6. 不安装Redis、LLM或额外认证/负载测试组件。保留当前Starlette/httpx弃用提示，升级迁移另开明确任务。不得输出真实.env、数据库凭据或令牌原文。

## L1：先复现基线

在项目根目录依次执行，任一步失败先定位当前工作树差异；不reset/clean掉已有文件：

```powershell
$env:PYTHONUTF8 = '1'
& 'C:/Users/Administrator/.local/bin/uv.exe' sync --locked
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 start
& .venv/Scripts/python.exe -m ruff check .
& .venv/Scripts/python.exe -m ruff format --check .
& .venv/Scripts/python.exe -m pytest -q -m 'not integration'
& .venv/Scripts/python.exe scripts/test_integration.py
& .venv/Scripts/python.exe -m alembic current
& .venv/Scripts/python.exe -m alembic check
```

可用uv如果已在PATH则用实际路径；不要安装另一个Python替代项目3.12环境。当前预期32项应用测试、27项真实集成测试通过、主开发库0002_identity head。TEST_DATABASE_URL缺失时普通pytest会skip集成，不能把skip当成功；使用指定脚本创建独立测试库。主开发库不运行降级、清空或测试账号批量写入。

## L2：增加四个明确的边界测试，并修整启动清理

只在现有相应测试文件增加，复用现有fixture，不复制一套数据库初始化。

### L2.1 禁用账号不能重新登录

文件：`tests/integration/test_identity.py`。用accounts夹具的a账号，在真实数据库将is_active改为False并提交，再用正确口令POST /api/auth/login。断言401、WWW-Authenticate为Bearer、响应不包含access_token；查auth_sessions，断言此账号没有新凭证。现有disabled测试检查的是已签发令牌认证，此处补“重新登录”。不改变认证方案。

### L2.2 用户不能借改名接口改变归属

同文件。a登录并创建对话，PATCH自己的对话时请求体带title与owner_id=b.id。断言422。随后查询数据库，标题和owner_id都保留原值；同时保留已有A不能读改B对话测试。只验证已有extra=forbid和归属逻辑，不添加转让接口。

### L2.3 密码校验异常后释放计算名额

同文件。先用monkeypatch把security.verify_password替换为抛RuntimeError的函数，对a尝试登录，断言安全500且没有令牌。然后在同一个应用/客户端中恢复原verify_password，使用同一账号正确口令再次登录，断言200，再GET /auth/me为200。额外检查password_limiter的borrowed_tokens回到0。不得通过重建应用清空状态来让测试通过。异常原文不得出现在响应/日志。

### L2.4 启动准备失败，也关闭已创建的Database

文件：`app/main.py`与`tests/api/test_identity.py`。当前lifespan先创建Database，再生成dummy口令哈希，最后才进入try/finally；修整为创建Database后立即进入try，try内依次设置app.state.database、password_limiter、生成dummy哈希、写started日志并yield，finally里始终await database.close()并写stopped日志。成功路径保持不变，不移动哈希计算到每个请求。

先加启动失败回归：使用monkeypatch让导入到app.main的hash_password抛RuntimeError，将Database.close替换为AsyncMock；进入TestClient生命周期时应抛该异常，但close必须已被await一次。保持现有正常关闭测试。错误阶段仅用于测试，无需把应用启动失败改成HTTP200或自动重试。

## L3：维护图，不重新决定架构

读取项目design-doc-mermaid skill与对应时序/ER指引。维护已有：

- `docs/diagrams/module-01-access-sequence.mmd`：在登录流程增加两个密码校验名额满时立即429分支；保持口令错误401、对话归属404、依赖503与代码异常500；管理审计注明member403/admin允许；过期或撤销凭证拒绝。
- `docs/diagrams/module-01-data-model.mmd`：对照现有四张表及PK/FK/唯一约束；resource_id是通用审计目标标识，不虚构外键或消息表。
- 更新模块0健康图和配图说明中的“当前期望版本”到0002_identity，并注明0001_baseline是历史起点；旧验证JSON保留原日期和结果。

每张更改图保留.mmd、生成.svg/.png，使用Mermaid解析和渲染，再查看PNG确认无裁切、重叠或乱码。图标题先写实际状态；渲染未完成就不能写“已验证预览”。更新`docs/diagrams/README.md`；模块1用`docs/diagrams/module-01-guide.md`统一嵌图与源码块。

当前机器已有本地渲染器可复用：

```text
Node：C:/Users/Administrator/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe
Playwright依赖：同runtime的dependencies/node/node_modules/playwright
Edge：C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe
Mermaid 12.2.0及示例脚本：C:/Users/Administrator/AppData/Local/Temp/agent-mermaid-render-20261027/
示例：render-module-00.cjs
```

复用时在忽略目录`.local/`或原临时目录保存适配脚本，设置正确的Mermaid资源绝对路径与图目录，不把node_modules放入仓库。现有示例中的items需要加入两张模块1图及需要重渲染的模块0图。先检查文件实际存在；缺运行资源时报告缺失，不伪称已渲染，不自行上传Figma或其他外部服务。

## L4：完成导读与定位，更新真实状态

1. 新建`docs/learning/01-identity-and-access.md`，写本模块实际能力与未实现项，沿“登录取得令牌 → 创建对话 → B访问A得到404 → 登出旧令牌401”讲一次链路。选最多五处实际函数，核对真实行号：identity/service.login、identity/dependencies.current_principal、conversations/repository.find_owned或rename_owned、conversations/service.create、identity/dependencies.require_admin。解释输入输出、为什么这样分工、失败与对应测试，正文用通俗中文。
2. 准备少量基础/设计/故障面试题与一个需求变化题。现有用户理解需循序渐进，不能直接堆一整套认证术语；不替用户宣称已掌握。
3. 本轮已有证据保存在`docs/learning/01-identity-and-access-verification.json`。读后在同文件追加Luna实际执行结果及日期、测试条件和边界；保留本轮父级审查与修复前失败事实，不覆盖成“都是Luna完成”。不新建verification-final等副本。
4. 将新增L1至L5结果简要追加到`docs/learning/01-identity-and-access-review.md`，保持“既有基线”和“交接后验证”分开。若已交付则把模块任务书的状态从待收尾改为本地完成，仍保留Docker/CI等未验证项。
5. 更新根README、docs/README.md、docs/design/system-design.md和project-roadmap.md：模块1实际能力、代码/任务书/导读入口。当前根README已说明核心实现待收尾，完成后按实际修正。开发环境说明增加已有建号命令：`python -m app.modules.identity.provision <username> --role member`，admin需显式--role admin；密码在交互终端输入，不是命令行参数。描述API登录/Authorize操作时不要提供真实密码或令牌。
6. 在用户问题记录更新学习位置和V03、V05的真实覆盖范围：对话归属和审计原子性已验证，消息、修读记录与资料发布端点仍未实现。不能把本模块审计权限测试替换成未来资料发布验证。

## L5：最终检查与交付

执行L1中的静态/格式/应用/集成检查，再运行：

```powershell
& 'C:/Users/Administrator/.local/bin/uv.exe' lock --check
& 'C:/Users/Administrator/.local/bin/uv.exe' pip check
& .venv/Scripts/python.exe scripts/smoke_foundation.py
```

smoke要求8000端口空闲，会短暂停止并恢复本项目开发数据库，先确认没有其他依赖该库的工作；不结束未知PID。若端口已被占用，记录原因并保留现有进程，不能冒充通过。脚本失败也应确认数据库恢复。

检查第一方文档本地链接和旧路径、图源码与嵌入块一致、核心行号有效；检查暂存区无真实.env、.local、.venv或实际凭据。使用Git保存既有授权范围内的改动；当前无作者与新仓库目标，只暂存并说明，不编造作者、不force push、不覆盖旧仓库、不创建虚假标签。

交付只报告本轮实际修改、运行命令/结果、未覆盖项、3至5个核心函数与导读链接。到模块1结束停止，不进入模块2、不创建新聊天、不调用其他Agent、不发布或部署。用户会将结果带回本聊天审查。
