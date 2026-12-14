# 使用课径：本机运行与功能验收

更新：2026-12-14。当前为 0.4.0 无密钥交付版本；真实模型接入及公网环境按用户决定留到后续。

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

## 一条演示路线

1. 访客选择“演示软件工程”，问“程序设计基础多少学分”，打开回答下的原文引用。页面标明原文证据模式，没有伪装模型润色回答。
2. 再选“演示数据科学”，进入专业比较。共同课程号为 3 个；000101 在两方案中分别为 3、2 学分。切换共同课程、差异项和课程搜索，统计使用完整表。
3. 登录 member，进入我的修读，输入两行 000101,通过,3 及一行 999999,通过,1。去重后计入 3 学分，未知课程留待核实。保存结果后带入对话。
4. 退出后个人历史清空；另一账号不能通过替换 URL 读取上一个账号的会话或修读快照。
5. 登录 admin，可打开“预览待审核资料”。原学校 8 份真实方案保持待审，仅管理员可预览。个人页面不会自动用这些待审规则认定毕业。
6. 管理页按上传、任务状态、原文核对、规则核对、明确审批、启用或回退逐步操作。审批和发布需要理由；不点击审批即不会改变正式资料状态。合成种子不用于证明 PDF 解析质量。

## 真实资料的当前边界

真实资料为华南农业大学数学与信息学院（软件学院）2024 级，8 份 PDF、54 页、768 条课程记录。原件与完整清单在 .local/培养方案/2024/，不随公开仓库上传。审核配套、互认及未建模条件需继续核实；当前只交付有范围的进度辅助核验，整体结果保留未知，不作学校毕业认定。

无密钥检索使用中文二字词 BM25，保留页、分段、字符位置及原文哈希。未实现语义 embedding、向量融合和 reranker，不能用此结果宣称已具备语义检索质量。接入模型时只改服务端配置，用户不需要在网页填写模型密钥。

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

[交付报告](../learning/07-delivery.md)区分应用测试、数据库集成、浏览器流程、精确检索探测和真实模型质量。容器操作见[部署](deployment.md)。
