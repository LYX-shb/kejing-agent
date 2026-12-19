# 使用课径：本机运行与功能验收

更新于 2026-12-20。v0.6.0 同时支持真实模型和本机原文模式。默认不发起外部模型请求，公网运行环境仍未选定。

## 启动

在项目根目录使用 PowerShell：

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 start
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 migrate
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 web-build
# 可选：生成明确标注的合成演示方案和本机演示账号，生产环境禁用
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 demo
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 run
~~~

初次安装 Python 环境用 dev.ps1 setup；前端构建需要 Node 24 和 pnpm 11.25.0。依赖锁文件随仓库提交。浏览器打开[课径](http://127.0.0.1:8000/)，API 与界面同源。独立导入 Worker 在另一终端执行 dev.ps1 worker，上传只返回任务，未启动 Worker 时任务会等待。

本机合成演示账号保存在 .local/demo-accounts.json，自行打开文件查看，密码不放入文档、聊天或 Git。刷新页面后需要重新登录；令牌只在页面内存中。正式本地账号通过 python -m app.modules.identity.provision 用户名 --role admin 在交互终端创建。

## 安全启用模型与复跑验收

仅在后端进程中通过仓库外的凭据管理工具注入 LLM_BASE_URL、LLM_MODEL、LLM_API_KEY。地址使用支持工具调用的 HTTPS 接口根路径，客户端追加 /chat/completions。不要在项目 .env、前端变量、命令参数、工作流、截图或报告中保存真实凭据。中转账号与登录密码不参与 API 调用。

用已注入配置的进程启动 python -m app。访问 /api/chat/status 只检查配置是否存在，真实连通性还要验证调用。启动后问“程序设计基础这门课多少学分？请给出课程号和原文依据。”，再选两个演示专业比较 000101。打开处理过程，查课应看到原文检索，比较应看到完整清单和逐行核对。模型版的提问、公开方案片段与适用历史可能发往模型服务。请使用合成资料，勿粘贴个人信息。选中待审方案时本机处理。

~~~powershell
# 只运行 9 道守卫题和 1 道故障注入，不访问外部模型
.venv/Scripts/python.exe -X utf8 scripts/evaluate_agent.py
# 仅在后端已配置且允许计费时执行。会发送 10 道合成题
.venv/Scripts/python.exe -X utf8 scripts/evaluate_agent.py --live
~~~

真实调用的逐题结果写入被忽略的 .local/delivery/agent-evaluation.json。可选 --inspect 用于本机核对合成题回答，不将原文重定向到日志。评测脚本复用应用配置校验，需要有效的 DATABASE_URL 配置，但场景来自内存。复现实验使用 deepseek-v4.1-flash，LLM_TIMEOUT_SECONDS 为 25，AGENT_TIMEOUT_SECONDS 为 65，AGENT_TOKEN_BUDGET 为 16000。脚本失败以非零状态退出。CI 只跑无外部调用的检查。

## 一条无密钥演示路线

1. 访客选择“演示软件工程”，问“程序设计基础多少学分”，打开回答下的原文引用。页面标明原文证据模式，没有伪装模型润色回答。
2. 再选“演示数据科学”，进入专业比较。共同课程号为 3 个；000101 在两方案中分别为 3、2 学分。切换共同课程、差异项和课程搜索，统计使用完整表。
3. 只保留“演示软件工程”一个方案，登录 member，进入我的修读，输入两行 000101,通过,3 及一行 999999,通过,1。去重后计入 3 学分，未知课程留待核实。保存结果后带入对话。
4. 退出后个人历史清空；另一账号不能通过替换 URL 读取上一个账号的会话或修读快照。
5. 登录 admin，可打开“预览待审核资料”。原学校 8 份真实方案保持待审，仅管理员可预览。个人页面不会自动用这些待审规则认定毕业。
6. 管理页按上传、任务状态、原文核对、规则核对、明确审批、启用或回退逐步操作。审批和发布需要理由；不点击审批即不会改变正式资料状态。合成种子不用于证明 PDF 解析质量。

### 在本机核对同名课

管理员打开预览，选 2024 级计算机科学与技术和信息与计算科学，问“操作系统有什么区别？”。点击两处引用核对课程号，再展开完整比较，输入“操作系统”过滤。换一个方案后重新点旧回答中的比较，看到的是当时保存的结果。仅持有公开仓库时，请使用上面的演示路线。

## 真实资料的当前边界

真实资料为华南农业大学数学与信息学院（软件学院）2024 级，8 份 PDF、54 页、768 条课程记录。原件与完整清单在 .local/培养方案/2024/，不随公开仓库上传。审核配套、互认及未建模条件需继续核实；当前只交付有范围的进度辅助核验，整体结果保留未知，不作学校毕业认定。

无密钥模式对支持的课程、学分和修读问题优先查表核对。其余问题使用中文二字词 BM25，保留页、分段、字符位置及原文哈希。未实现语义 embedding、向量融合和 reranker，不能用此结果宣称已具备语义检索质量。接入模型时只改服务端配置，用户不需要在网页填写模型密钥。

## 复跑检查

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 test
powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 integration
pnpm --dir frontend format:check
pnpm --dir frontend build
# Windows 已安装 Edge 的情况；CI 使用 Playwright 下载的 Chromium
$env:PLAYWRIGHT_EXECUTABLE_PATH='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
pnpm --dir frontend test:e2e
.venv/Scripts/python.exe scripts/verify_delivery.py --requests 120 --concurrency 4
.venv/Scripts/python.exe scripts/evaluate_review_data.py
.venv/Scripts/python.exe scripts/verify_backup.py
~~~

浏览器测试使用合成账号和合成已发布方案；无请求追踪/HAR，避免登录请求进入产物。浏览器截图、日志、备份和测量原始结果均在被忽略目录。正式资料查找探测脚本只适用于本机已有 8 份资料的环境，不要求公开仓库包含原件，也不改变审批。

仅限本机有上述 8 份待审资料、演示账号和本地服务时，可追加以下两项。第一项只读。第二项会在演示账号下保存对话与模拟修读记录，不会审批或发布资料。

~~~powershell
.venv/Scripts/python.exe -X utf8 scripts/check_plan_answers.py
$env:KEJING_LOCAL_REVIEW='1'
try { pnpm --dir frontend test:e2e } finally { Remove-Item Env:KEJING_LOCAL_REVIEW }
~~~

[本轮证据](../learning/05-plan-facts.md)记录真实方案与合成成绩的验证边界。[首次交付报告](../learning/07-delivery.md)区分应用测试、数据库集成、浏览器流程、精确检索探测和真实模型质量。容器操作见[部署](deployment.md)。
