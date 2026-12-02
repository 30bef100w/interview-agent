# 深问 DeepAsk

AI 模拟面试与能力提升平台。上传简历，选择岗位和目标企业，完成项目深挖、知识问答、算法作答与面试复盘。

[访问网站](https://www.deeplyask.online/)

## 拉取并运行

`main` 包含完整前端、后端、MG / SG 运行快照和默认算法题库，不需要切换其他分支或另找代码与题库文件。

已安装 Docker Desktop 或 Docker Engine + Compose v2 时，在 macOS / Linux / WSL 执行：

```bash
git clone https://github.com/30bef100w/interview-agent.git
cd interview-agent
./deploy/start-local.sh
```

访问 `http://127.0.0.1:8080`，注册账号，在「模型设置」配置自己的 API Key 后即可上传简历、开始面试。首次运行需要下载依赖并构建镜像；脚本会生成本机专用的 `.env.local`，并启动前端、后端、PostgreSQL 和 Redis。已有的 `.env` 与生产部署不受影响。端口可用 `DEEPASK_LOCAL_PORT=8081 ./deploy/start-local.sh` 调整。

这个入口仅绑定本机地址，算法题在开发容器中执行，供本机练习。对外提供服务请使用下文生产部署，并配置独立隔离判题环境。

## 应用结构

```text
backend/
  app/          FastAPI 接口、面试引擎、模型接入、数据库与判题服务
  data/         岗位、企业、模型提供商和业务场景的基础配置
  graph/        应用使用的已验证 MG / SG 图快照
  bundled/      默认算法题面、示例、参考解和随机用例生成器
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

不用 Docker 时，需要 Python 3.11+、Node.js 20.9+。Python 算法可直接运行；Java / C++ / Go 判题需要本机对应的编译器。

后端：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8001
```

可以在 `backend/.env` 配置共享模型 Key，也可以启动后在网页「模型设置」填写个人 Key。Windows 使用 `.venv\Scripts\activate` 激活虚拟环境。

前端在另一个终端启动：

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

访问 `http://localhost:3000`。本地配置让 HTTP 和 WebSocket 都连接 `http://127.0.0.1:8001`。修改后端端口时，同步修改 `frontend/.env.local` 中的地址。Docker 部署通过 Nginx 同源转发，无须复制前端本地配置。

## 生产部署

```bash
cp deploy/env.example .env
# 配置模型 Key、JWT_SECRET、数据库密码及 PUBLIC_ORIGIN
docker compose --profile bundled-db up -d --build
```

生产通过 Nginx 提供统一入口。健康检查为 `/api/health` 和 `/api/ready`。HTTPS 配置在 `deploy/docker-compose.https.yml` 与 `deploy/nginx.https.conf`，证书需在服务器准备。

已部署的 Git 工作副本可运行 `./deploy/update.sh` 更新。该脚本先构建并校验图快照，再重启服务。用户数据库、上传简历、日志与 TG 状态保存在运行目录或数据卷中，不随代码提交。

生产算法题通过独立隔离容器执行。执行镜像从 `backend/sandbox/Dockerfile` 构建；专用 rootless Docker 环境的初始化脚本在 `deploy/ops/setup-rootless-judge.sh`。按部署环境设置 `CODE_RUNNER_BACKEND`、`CODE_RUNNER_IMAGE` 和 Docker 连接后再启用判题。

仓库包含 23,013 道可用题的 MG / SG 快照。未安装独立原始题库时，岗位检索与八股兜底直接复用该快照；默认算法库提供 6 道可判题的题目及 Python / Java / C++ / Go 模板。自有 `backend/data/knowledge_base/questions_dedup.jsonl`、`hot100.json` 和 `coding_problems.json` 可覆盖默认题库。

数据库、上传简历和 TG 数据在首次使用时建立并持久化，不依赖作者本机的运行记录。语音模型首次使用时下载，也可预放在 `backend/data/whisper-small/`。`.env*`、运行状态、测试、离线产物及个人数据不提交。

## 构建检查

GitHub Actions 从干净 checkout 验证前后端构建、后端启动与数据库迁移、生产图快照、默认题库、算法判题和 Compose 完整联通。集成检查不调用收费模型接口。前端本地可运行 `npm run typecheck` 与 `npm run build`；图快照可在 `backend/` 执行 `python scripts/check_graph_release.py` 校验。

## License

MIT
