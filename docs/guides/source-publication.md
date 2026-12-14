# 原文版本管理操作

模块3第一部分；仅admin，不需要模型Key，当前没有管理页面。API启动和管理员建号沿用[环境指南](development-environment.md)，资料上传与提取沿用[导入指南](document-import.md)。本轮所有版本仅为`source_text`，`course_rules_verified=false`，不能用于宣称毕业规则已核验。

所有请求携带`Authorization: Bearer <当前有效令牌>`，JSON请求使用`application/json`。示例占位符需替换为真实响应；不要把令牌提交到Git或放进聊天记录。

| 顺序 | 请求 | 输入与结果 |
| --- | --- | --- |
| 1 | `POST /api/admin/source-releases` | `{"import_job_id":"<成功任务UUID>"}`；201返回候选ID、scope_key、标签、摘要。重复同任务复用ID，标签冲突409。 |
| 2 | `GET /api/admin/source-releases/{id}/preview?limit=10&offset=0` | 查看原文及定位，limit最多20。结合原文件人工核对范围、缺漏与冲突。 |
| 3 | `POST /api/admin/source-releases/{id}/review` | 下方批准样例；拒绝使用decision=rejected和note。已决候选不能改判。 |
| 4 | `GET /api/admin/source-releases/scopes/{scope_key}` | 首次发布前release_id=null、generation=0。 |
| 5 | `POST /api/admin/source-releases/scopes/{scope_key}/publish` | 下方切换样例。成功返回新generation；409时重新读取并人工判断，不自动覆盖。 |
| 6 | `GET /api/admin/source-releases/scopes/{scope_key}/versions?limit=20&offset=0` | 同范围版本按创建时间和ID倒序，limit最多50，offset最多10000；包含审核者与时间。 |
| 7 | `POST /api/admin/source-releases/scopes/{scope_key}/rollback` | 同切换样例，目标只能是该范围曾生效且仍approved的版本；序号继续递增。 |

批准输入：

```json
{"decision":"approved","scope_confirmed":true,"text_confirmed":true,"conflicts_resolved":true,"note":"与原文件逐段核对范围和文字，确认本次资料无已知冲突"}
```

切换输入：

```json
{"release_id":"<目标版本UUID>","expected_generation":0,"reason":"首次启用已审核原文资料版本"}
```

字段均拒绝额外参数，审核布尔值必须是真正JSON布尔值，说明/原因去空白后5至1000字符。403为权限不足，404为目标不存在，409为当前状态/版本冲突，422为输入或确认不满足。程序/数据库故障走统一安全错误响应，可能500或依赖故障；不要将所有失败解释为密码无效。

范围必须使用上传时明确的学校、学院、专业、入学届别；不按上传时间猜届别，不自动把同名课、专业别名视为同一对象。同范围同标签不同资料拒绝覆盖，需明确新标签重新导入。

当前GET原文仅按版本ID固定读取，未来学生查询、课程规则与检索索引接入尚未完成。正式文件要求沿用[导入指南](document-import.md)中的清单；至少一份官方PDF/DOCX及来源、专业、届别和版本，最好同学院同届两个专业。此时无需个人成绩单。

当前批次已到位。管理员可在批准前查看[按版本生成的课程核对表](../learning/03-plan-review.md)。

管理员可通过 GET /api/admin/source-releases/{release_id}/plan-rules 查看固定版本的规则草稿，包含分层要求、课程身份、原文定位和待确认事项。详见[本轮导读](../learning/03-plan-rules.md)。该请求不触发审批或发布。

规则快照的独立保存、审核、启用及回退使用 /api/admin/rule-versions，见[当前操作与范围](../learning/03-rule-versions.md)。原文 approved 不代表结构规则或个人核验已通过。
