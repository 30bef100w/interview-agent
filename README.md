# 深问 DeepAsk

AI 模拟面试与能力提升平台。上传简历，选择岗位和目标企业，完成项目深挖、知识问答、算法作答与面试复盘。

[访问网站](https://www.deeplyask.online/)

## 应用结构

```text
backend/
  app/          FastAPI 接口、面试引擎、模型接入、数据库与判题服务
  data/         岗位、企业、模型提供商和业务场景的基础配置
  graph/        应用使用的已验证 MG / SG 图快照
  sandbox/      隔离判题镜像
  scripts/      图快照校验与健康监测入口
  Dockerfile
  requirements.txt
frontend/
  app/          Next.js 用户端与运营平台页面
  components/   界面组件
  hooks/        交互、语音和 WebSocket 状态
  lib/          API、鉴权存储、流式通信和公共类型
  public/       线上页面引用的图片
  Dockerfile
  package.json
deploy/         Nginx、HTTPS、环境变量示例与日常维护脚本
.github/        前后端构建及图快照校验
docker-compose.yml
```

前后端有各自的依赖、启动命令和 Docker 构建入口。根目录 Compose 负责组合服务，Nginx 将 `/api` 与 WebSocket 请求转发到后端。

主分支保留应用和必要部署文件。标注协作的数据、流程及工具在 [annotation/remaining-36033 分支](https://github.com/30bef100w/interview-agent/tree/annotation/remaining-36033)；历史文档、评测和设计稿可从 Git 历史查看。

## 核心能力

- 简历驱动的题单规划，按岗位、企业与项目背景选择材料。
- 多角色协作完成主问、追问、逐轮评分和整场复盘。
- MG 按知识点组织原题，SG 提供业务场景入口，TG 积累实际采用的追问模式与顺序。
- 在线算法编辑器与隔离判题，支持文字、语音和面试记录恢复。
- 面试报告、成长档案、个人模型配置与运营平台。

## 本地开发

需要 Python 3.11+、Node.js 20.9+。

后端：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8001
```

在 `backend/.env` 配置模型 Key。Windows 使用 `.venv\Scripts\activate` 激活虚拟环境。

前端在另一个终端启动：

```bash
cd frontend
npm ci
npm run dev
```

访问 `http://localhost:3000`。前端默认通过同源 `/api` 请求，由 Next.js 转发到 `http://127.0.0.1:8001`；后端地址可通过 `BACKEND_PROXY_URL` 配置。

## 生产部署

```bash
cp deploy/env.example .env
# 配置模型 Key、JWT_SECRET、数据库密码及 PUBLIC_ORIGIN
docker compose --profile bundled-db up -d --build
```

生产通过 Nginx 提供统一入口。健康检查为 `/api/health` 和 `/api/ready`。HTTPS 配置在 `deploy/docker-compose.https.yml` 与 `deploy/nginx.https.conf`，证书需在服务器准备。

已部署的 Git 工作副本可运行 `./deploy/update.sh` 更新。该脚本先构建并校验图快照，再重启服务。用户数据库、上传简历、日志与 TG 状态保存在运行目录或数据卷中，不随代码提交。

生产算法题通过独立隔离容器执行。执行镜像从 `backend/sandbox/Dockerfile` 构建；专用 rootless Docker 环境的初始化脚本在 `deploy/ops/setup-rootless-judge.sh`。按部署环境设置 `CODE_RUNNER_BACKEND`、`CODE_RUNNER_IMAGE` 和 Docker 连接后再启用判题。

仓库包含运行使用的 MG / SG 图快照；完整源题库、算法题配置和本地语音模型按需放入 `backend/data/`。`.env`、运行状态、测试、离线产物及个人数据不提交。

## 构建检查

GitHub Actions 检查 Python 编译与应用导入、生产图快照、判题镜像和前端构建。前端本地可运行 `npm run typecheck` 与 `npm run build`；图快照可在 `backend/` 执行 `python scripts/check_graph_release.py` 校验。

## License

MIT
