# 部署准备与恢复

当前目标是可复现容器文件；用户尚未指定运行平台。仓库托管不等于服务已上线，本轮不创建云资源或公网入口。

## 容器

Dockerfile 用 Node 构建 React，再将静态文件放进 Python 运行镜像。API 与 Worker 使用同一镜像、非 root 用户，共享原文卷；数据库单独存储。Compose 只把 API 暴露在本机 127.0.0.1:8000，数据库不映射主机端口。

在部署机器的私有 .env 中配置 POSTGRES_PASSWORD 与 CONTAINER_DATABASE_URL（主机名 db、端口 5432、数据库 academic_agent），URL 密码使用 URL 编码；不要上传此文件。然后：

~~~bash
docker compose up --build -d
docker compose ps
docker compose logs --tail 50 api worker
docker compose exec api /srv/app/.venv/bin/python -m app.modules.identity.provision your_admin --role admin
~~~

本机未安装 Docker，实际镜像构建与容器启动由 GitHub Actions 检验；是否成功以对应提交的 CI 为准。CI 使用隔离的合成数据库，检查健康接口、静态资源、查询与比较，并验证 production 模式关闭 API 文档。不把 CI 合成库当成正式用户数据。

默认 Compose 为本地演示配置。正式公网发布还需选定域名、TLS 入口、密钥管理、数据库账号与备份目标，并实测目标平台；单进程并发额度与内存指标不跨实例共享。目前没有执行公网部署。

## 选接模型

只在 API 容器/服务端配置 LLM_BASE_URL、LLM_MODEL、LLM_API_KEY；全部留空即原文证据模式。API 与 LangGraph 的参数和工具边界已用替身测试，不代表真实提供商兼容性或模型回答质量通过。

接入后应跑[模型验收题](../evaluation/model-acceptance.json)，实际记录工具选择、证据相关性、答案支持程度、延迟、用量和费用；同一题比较固定流程与 Agent。费用依提供商实际计费记录，不能把超时请求的未返回用量算成零成本。

## 备份范围

备份数据库及被数据库引用的不可变原文文件，二者缺一不可。模型密钥与环境配置单独由部署环境管理。备份可能包含账号密码哈希及个人记录，存放在私有位置，不加入公开仓库。

Windows 开发环境使用 scripts/verify_backup.py：验证当前集群路径，导出 PostgreSQL 一致性快照，复制并校验原文，恢复到本次随机创建的独立库，对每张表的行内容哈希及原文哈希核对，最后仅删除该独立库。保留本地备份，不覆盖现役库。脚本不适用于其他集群。

部署环境可用同版本 pg_dump/pg_restore，凭据从私有 PGPASSFILE 或密钥挂载提供：

~~~bash
pg_dump --format=custom --no-owner --no-acl --file=database.dump --dbname=academic_agent
# 先创建新的恢复库，核对名称后再执行；不指向现役库
pg_restore --exit-on-error --no-owner --no-acl --dbname=academic_agent_restore database.dump
~~~

恢复前停写或使用导出快照；原文目录不可变，按数据库引用哈希备份。恢复后迁移版本必须匹配运行镜像，再核对表内容、原文与健康接口。目标环境的保留周期、加密和异地恢复演练仍待确定。

## 回退

业务资料回退通过已审核历史版本及 generation 并发检查，保留操作理由。应用镜像按 Git 提交固定版本回退；数据库迁移不是通用自动回退，恢复演练证明数据可还原，不意味着任意新旧程序可以混用。新迁移上线前需明确兼容窗口。禁止用 docker compose down -v 作为日常停止命令，卷中保存数据库和原文。
