# 后端部署记录 · 2026-11-16

北京时间约 14:57 完成后端容器切换。用户授权完整候选后端上线，前端保持原状。

## 发布版本

- 服务器：腾讯云上海轻量服务器 Ubuntu-KERo，124.223.107.171。
- 生产目录：`/home/ubuntu/face-agent`。
- 候选后端：`1ba27fa66172712926a7c4fad0c9adb09499ba0b`，使用 11 月 13 日已上传、构建并通过隔离预检的发布包。
- 镜像：`deepask-backend:local-20261113-1ba27fa`。
- 镜像 ID：`sha256:74e55db7d489e903b5a9486c50c8d7bebda3483b66c8867b9d2bcbafe9e2d044`。
- 已在生产 `docker-compose.override.yml` 指定候选镜像、就绪健康检查、MG/KG 与 TG 开关，排除 draft 图数据。
- `docker compose up -d --no-deps --no-build backend` 只重建 backend。
- 只同步发布清单内的静态 JSON 和说明文件，保留生产上传文件、知识库运行数据和 TG 持久文件。

生产工作区 Git 和源码目录没有全量替换；实际服务运行上述固定镜像。不要通过旧源码执行 `docker compose build backend` 或 `deploy/update.sh`，前者会将旧源码构建为发布镜像，后者还会部署前端。

## 数据保护与备份

正式切换备份：`/var/backups/deepask/backend-cutover-20261116T065652Z`。

内含 PostgreSQL dump、backend_data 全卷快照、生产配置归档、旧 Compose override、静态文件逐项备份、切换前后账号权限/额度与业务数量、图运行检查结果。目录权限 700，敏感归档权限 600。

此前完整源码及镜像备份仍保留：

- `/var/backups/deepask/backend-local-20261113-1ba27fa`。
- `deepask-backend:before-local-20261113`。
- 本次另有 `deepask-backend:rollback-backend-cutover-20261116T065652Z`。

增量迁移后，用户 8、面试 31、简历 6，数量与切换前相同。原有用户的管理员标记和平台额度逐项比较一致。临时冒烟账号及其模型设置已删除。

前端、Nginx、PostgreSQL、Redis 容器 ID 与镜像 ID 未变化。生产 `.env`、基础 Compose 和 HTTPS/Nginx 配置 SHA256 对比一致。

## 验证结果

- 隔离数据库预检再次通过：15 张表，原有业务记录数量保持，必要新增字段存在。
- 生产新 backend 为 `running / healthy`。
- 外网 HTTPS `/api/health` 与 `/api/ready` 均 200，`www` 域名也通过。
- `/dashboard` HTTP 200；HTTP 入口 308 跳转 HTTPS。未执行浏览器视觉验收。
- 23 项真实 HTTPS API 冒烟检查通过：匿名鉴权 401、错误密码 401、正确登录、账号读取、普通用户访问管理接口 403、简历列表、面试记录、成长档案、岗位目录、跨用户会话访问 404、模型设置与用量读取、管理统计/分析/用户/面试/平台用量读取。
- 自定义 OpenAI 兼容配置：超过 64 字符的模型名可保存并恢复，Base URL 规范化、空 Key 自定义配置及额度归属正确，非法 URL 400 且原配置保留。以上使用临时测试账号，没有使用现有用户的 API Key，也没有对外调用自定义接口。
- 平台模型完成一次真实调用：配置模型 `deepseek-v4-flash`，服务返回模型 `deepseek-flash`，返回内容非空，用量 46 tokens。此检查不等同于完整面试创建/作答/报告验收。
- 图运行发布检查通过：23,332 节点、29,208 边、8 道通用题、`runtime_ready=true`、`include_drafts=false`。
- 原题召回、已有 TG 材料与新生成项目链的集成测试此前已通过；本次启用候选运行逻辑，保留历史 TG 文件，不导入本机实验 TG 数据。
- 启动后日志聚合检查：0 个 ERROR、0 个 traceback；飞书长连接已建立。未测试实际飞书用户消息。

## 已知限制

1. **2026-11-17 已解决**：16 日切换时隔离判题环境尚未配置，算法题运行/提交返回 503；现已部署独立 rootless 判题服务并完成真实 HTTPS 运行与提交验收，详见 [判题修复记录](FIX-CODE-JUDGE-2026-11-17.md)。未开放宿主 root Docker socket。
2. 模型目录仍为 version 4，更新时间 2026-08-27。本轮没有向 GLM、Kimi 等厂商逐一核实最新型号或实际可用性。
3. 前端未部署；后端支持新增自定义接口字段，不代表旧前端已具备这些输入控件。
4. 旧 JWT 没有新版密码版本字段时会失效，需要重新登录。
5. 未对真实用户进行新建面试、上传、完整问答、报告或判题的端到端验收。

## 回滚注意

切换脚本包含失败自动恢复旧 Compose override、逐项静态文件和旧 backend 的处理；本次执行结果为 `CUTOVER_SUCCEEDED`，未触发回滚。

后续手动回滚需要使用上述备份与旧镜像，并逐项恢复静态文件。迁移为补列/补表，回滚旧镜像不会撤销数据库结构；不要直接覆盖整个数据库或数据卷，以免丢失切换后产生的新业务数据。

本地维护脚本：`deploy/ops/cutover-backend-local-20261113.sh`、`deploy/ops/verify-backend-release.py`。临时部署 SSH 私钥只保存在本机 `~/.ssh/deepask_deploy_20261116`，未加入项目或发布包。
