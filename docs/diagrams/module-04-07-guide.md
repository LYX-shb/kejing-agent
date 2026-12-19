# 模块 4～7 实现配图

2026-12-20 更新。真实模型使用固定合成资料验收，学校资料仍待审。Mermaid 已完成渲染。[模块 6 验收边界](../learning/06-controlled-agent.md)。

## 请求、幂等与写入边界

![业务调用流程](module-04-07-flow.png)

[源码](module-04-07-flow.mmd) · [SVG](module-04-07-flow.svg)

## 模型决策与工具限制

![受限图执行](module-06-live.png)

[当前源码](module-06-live.mmd) · [当前 SVG](module-06-live.svg)

历史编排图

[源码](module-06-graph-flow.mmd) · [SVG](module-06-graph-flow.svg)

## 持久执行状态

![执行状态](module-06-run-state.png)

[源码](module-06-run-state.mmd) · [SVG](module-06-run-state.svg)

访客不保存执行；图为登录用户预约记录。中断后由后续读取发现过期，不宣称后台自动续跑。模型出错可完成一个明确的证据回退结果，程序/持久化故障才是 failed。

## 新增数据关系

![个人快照与执行记录](module-04-07-data.png)

[源码](module-04-07-data.mmd) · [SVG](module-04-07-data.svg)

UK 为 owner_id 与 idempotency_key 的联合唯一约束，图中为节省宽度仅标在键列。CHAT_RUNS 对应 app/modules/assistant/models.py 的 ChatRun。request/response 内含固定版本和可选核验快照 ID；JSON 内引用不是数据库外键。每行同时校验 owner_id；管理员无跨用户读取旁路。
