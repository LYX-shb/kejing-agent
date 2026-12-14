# 模块 6：受限 Agent 与成对对话

2026-12-14，真实 LangGraph 图及模型 API 适配代码已实现；图运行使用脚本替身验证，未接真实模型。用户明确先完成无密钥部分，页面据此显示原文证据模式。

## “按需调用工具”落到哪里

模型发出一个工具名称和 JSON 参数，服务端检查后执行现成业务函数，再把结果交回图。工具不是另一个大模型。这里只允许三个只读工具：search_curriculum 查固定原文、compare_programs 比较完整课程、check_study_progress 读取当前用户已校验的核验快照。

模型不能选 user_id，不能调用数据库任意 SQL，也不能发布资料。工具参数封闭、版本必须在本次固定集合；多余参数、非法范围、重复请求和未知工具均产生错误观察，不越权执行。

链路：POST /api/chat → prepare 检查会话/个人快照归属、固定来源 → 保留 running 记录并提交 → LangGraph decide/tools 循环或无密钥固定流程 → 校验引用 → completed 结果、成对问答和审计同事务保存。访客不保存个人对话。

## 五处核心

| 位置 | 行为与取舍 |
| --- | --- |
| [service.py:49](../../app/modules/assistant/service.py#L49)，prepare | 从服务端身份载入个人快照，复制已检查版本；专业名对应多个版本时不擅自选届别。 |
| [service.py:88](../../app/modules/assistant/service.py#L88)，answer | 幂等执行先保留再运行，模型等待期间释放数据库事务。问答作为一轮结果保存，失败不留下半轮。 |
| [tools.py:16](../../app/modules/assistant/tools.py#L16)，ToolContext | 固定工具表、参数模型、范围检查和调用指纹，不靠提示词维持权限。 |
| [graph.py:72](../../app/modules/assistant/graph.py#L72)，run_agent | 真正的 StateGraph 决策/工具节点，步数、次数、整体时限、引用及格式检查；超限明确回退。 |
| [provider.py:35](../../app/modules/assistant/provider.py#L35)，ModelProvider | 服务端 HTTPS 模型适配，限制响应体，不跟重定向，只返回安全错误类别，不把提供商响应原文写日志。 |

默认每进程同时 2 个聊天处理名额、最多 4 次模型步骤、6 次工具、45 秒整体时限，配置有边界。忙时 429 并给重试信息，名额 finally 归还。限制为单进程，本轮没有分布式配额或公平队列。

JSON 中的 citation_ids 必须来自本次证据集合，响应只展示最终选中的证据。ID 合法不代表语义必然支持回答，后者仍需真实模型质量评测。文本毕业保证类表述还有保守检查，不能当作完整语义安全判别器。

## 已验证的失败

替身驱动实际 LangGraph，验证工具反馈、编造引用回退、循环步数终止、重复工具拒绝、未知工具/越界参数拒绝。MockTransport 验证 HTTP 超时、错误状态、重定向、过大/非法响应。中途模型故障保留已测到的用量，并标记 usage_complete=false，不宣称失败调用免费。

真实数据库验证同键并发只执行一次、结果重放、外人不可读、占满后恢复、完成失败不保存半轮、过期 running 读取时转 failed。中断执行不会自动续跑模型；同一个失败键重放原失败，新尝试需新键。浏览器验证完整一轮和退出清理。

真实模型调用、工具选择准确率、自然语言相关性、引用语义支持、真实延迟与费用均未验收。LangGraph 的 checkpoint 不承担持久化，本项目使用自己的 PostgreSQL ChatRun；没有声称跨进程恢复图中间状态。

## 面试追问

- 基础：RAG 和这里的 Agent 如何区分？检索是一个工具；配置模型后由图根据模型反馈选择工具并继续，无密钥阶段只运行确定性流程，明确区分两种模式。
- 设计：为什么模型期间不持有数据库连接？模型慢不能占住事务和连接；先复制固定上下文、提交执行预约，结束时另开写入事务。
- 故障：两个相同请求同时到达？数据库唯一约束只保留一条预约；另一请求读到 running 或原结果，不再执行工具/模型。进程崩溃靠状态和期限说明失败，不声称 exactly-once 外部模型计费。

待学习讨论：如果新增“自动提交选课”写工具，需要重新设计确认、幂等、权限与外部副作用边界。当前工具全部只读，不能直接把写功能注册进现有列表就算完成。

实现图见[流程、状态与数据关系](../diagrams/module-04-07-guide.md)。API 写法参考 [LangGraph Quickstart](https://docs.langchain.com/oss/python/langgraph/quickstart) 与 [DeepSeek Tool Calls](https://api-docs.deepseek.com/guides/tool_calls/)，兼容性以将来的真实调用为准。
