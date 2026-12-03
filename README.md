<h1 align="center">深问 DeepAsk</h1>

<p align="center"><strong>读懂简历，追问到细节，让每场面试都有可复盘的收获。</strong></p>

<p align="center">
  <a href="https://www.deeplyask.online/">在线体验</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#产品效果">产品效果</a> ·
  <a href="#multi-agent面试如何运转">Multi-Agent</a> ·
  <a href="#graphrag三张图各司其职">GraphRAG</a>
</p>

<p align="center">
  <a href="https://github.com/30bef100w/interview-agent/actions/workflows/ci.yml"><img src="https://github.com/30bef100w/interview-agent/actions/workflows/ci.yml/badge.svg" alt="构建与启动检查"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Next.js-16-111827?logo=nextdotjs&logoColor=white" alt="Next.js 16">
</p>

深问是一个面向技术求职的 AI 模拟面试与能力提升平台。从简历中的项目和技术栈出发，结合目标岗位、企业与题库规划面试，再根据实际回答继续追问，最后生成逐题点评、参考答案与成长记录。

系统由 **Multi-Agent 面试引擎**组织流程，以 **GraphRAG** 提供原题和项目场景，以 **Trace Graph** 积累真实采用的追问模式。

![深问官网：简历驱动的技术面试练习](assets/readme/screenshots/homepage.jpg)

## 可以用它做什么

| 练习环节 | 深问提供的能力 |
| --- | --- |
| 选择练习方向 | 上传简历，选择岗位、企业、轮次，开展完整面试或专项练习。 |
| 项目深挖 | 结合项目画像召回原题、生成追问候选，围绕当前回答继续追问边界、取舍和故障处理。 |
| 知识问答 | 按领域与知识点抽取八股题，优先目标企业题，并结合历史记录处理重复问题。 |
| 手撕算法 | 提供 Python、Java、C++、Go 模板，支持函数与手撕模式、示例运行和随机对拍。 |
| 面试复盘 | 汇总维度评分、逐题作答、参考答案和改进建议，支持 Word / PDF 导出。 |
| 持续练习 | 查看历史与成长档案，根据薄弱项发起下一场练习；支持个人模型配置、用量查询和运营管理。 |

## 快速开始

`main` 同时包含前端、后端、已验证的图快照与默认算法题库。安装 Docker Desktop 或 Docker Engine + Compose v2 后，在 macOS / Linux / WSL 执行：

```bash
git clone https://github.com/30bef100w/interview-agent.git
cd interview-agent
./deploy/start-local.sh
```

打开 **[http://127.0.0.1:8080](http://127.0.0.1:8080)**，注册账号，在「模型设置」填写自己的 API Key，即可上传简历并开始面试。支持预置模型服务商及自定义 OpenAI Chat Completions 兼容接口。

还没有上传简历时，开练页会展示默认虚拟简历预览；确认后即可体验，正式练习建议上传本人简历。示例 PDF 和预置画像随仓库提供，每个账号独立保存。

首次运行会下载依赖、构建镜像，自动生成本机专用的 `.env.local`，启动前端、后端、PostgreSQL 与 Redis。已有的 `.env` 与生产部署不受影响。修改端口：

```bash
DEEPASK_LOCAL_PORT=8081 ./deploy/start-local.sh
```

本地入口仅绑定本机地址，算法代码在开发容器中执行，供本机练习。对外提供服务时，请按下文配置生产部署与独立隔离判题环境。

## 产品效果

以下来自线上演示会话的实际页面截图，展示项目追问、算法自测与报告流程；其中的作答、评分和统计属于演示账号，不作为用户效果或提分数据。

### 根据回答继续追问

当候选人已经说明 Lua 预扣库存、订单入队等方案后，追问会进一步落到「预扣成功但消息丢失」「缓存与数据库库存不一致」等具体故障窗口。

![项目追问：预扣库存成功但消息未入队时如何补偿](assets/readme/screenshots/interview-followup.jpg)

### 在面试中写代码、跑用例

算法题提供题面、编辑器、语言与输入输出模式选择。示例运行和提交判题由代码执行结果决定，模型负责点评。

![算法编辑器与示例自测通过结果](assets/readme/screenshots/coding.jpg)

### 从工作台开始，在报告中复盘

工作台汇总简历与练习入口；面试结束后，报告保留主问、追问和逐题点评，成长档案继续记录跨场次变化。

| 工作台 | 面试报告 |
| --- | --- |
| ![工作台：练习入口、简历与最近记录](assets/readme/screenshots/dashboard.jpg) | ![面试报告：能力雷达、逐题点评与导出](assets/readme/screenshots/report.jpg) |

图片均可点击查看原尺寸。

## Multi-Agent：面试如何运转

### 系统架构

前端提供工作台、面试、编程和复盘界面；FastAPI 负责鉴权、会话归属、答案提交和异步任务。面试引擎协调各角色，题库与三图提供内容，数据库与检查点保存进度。

![系统架构：前端、FastAPI、面试引擎、三图、模型和持久化](assets/readme/diagrams/04-system-architecture.png)

### 整场面试链路

面试有备题、作答、复盘三个阶段。状态机控制当前题号、轮次、追问上限和结束条件；模型在各自职责内生成内容。

| 角色 | 主要职责 |
| --- | --- |
| 开场、路由与规划 | 结合简历和练习目标，分配项目题、八股、算法、HR 等环节，形成题单。 |
| 面试官 / 出题官 | 沿题单推进主问，把备题材料组织成自然的面试提问。 |
| 追问官 | 同时参考原始召回题、本场拷打链候选和历史 TG 材料，根据当前回答决定是否追问。 |
| 评分官 | 根据实际问题和回答独立评分，产出反馈；文字作答时可与追问判断并行。 |
| 终评官 | 汇总整场问答和逐轮评分，生成可回看的面试报告。 |

![面试流程：备题、动态配题、多角色执行与复盘](assets/readme/diagrams/05-interview-workflow.png)

### 从简历到题单

项目解析分别识别业务场景与知识点；有场景时保留场景路，同时补充知识点路。没有匹配场景时，继续使用知识点检索。召回原题经过处理形成题单素材与本场追问候选，再按项目可问内容和面试模式组织各类题目。

![简历画像到面试题单：双路召回、追问候选与动态配额](assets/readme/diagrams/02-resume-to-question-plan.png)

## GraphRAG：三张图各司其职

三图通过场景和知识点锚点关联。MG 与 SG 组织面试内容，TG 记录可复用的追问模式和真实采用顺序。

![三图总览：Metadata Graph、Scene Graph 与 Trace Graph](assets/readme/diagrams/01-three-graphs-network.png)

| 图 | 组织什么 | 如何使用 |
| --- | --- | --- |
| **MG · Metadata Graph** | 知识层级、原题及其考点、前置知识关系。原题保留答案、企业和来源。 | 项目题从知识种子有界扩展；八股从领域叶子题池抽样。 |
| **SG · Scene Graph** | 业务场景、场景解释、相关知识点与直接关联原题。 | 从项目场景进入，保留场景相关内容，再与独立 MG 路合并。 |
| **TG · Trace Graph** | `intent / problem / when` 追问模式、知识点与场景挂载、真实顺序边。 | 从锚点召回历史追问节点，沿已有方向有界探索，供追问官按回答选择。 |

### MG / SG 的构建、存储与召回

离线阶段由 AI 逐题判断语义并标注，脚本根据明确关系物化图快照。场景标签复用已有解释与匹配边界，知识点关系区分「考察什么」与「需要什么前置知识」。

在线项目检索执行种子解析、SG / MG 双路 BFS、内容去重、企业优先、可选语义重排与配额选择。八股使用独立的领域叶子题池，按目标企业优先抽样。

![三图生命周期：构建、存储、共享锚点与召回](assets/readme/diagrams/03-three-graph-design.png)

当前运行快照包含 **23,013 道题、263 个知识点节点、56 个场景节点**，源记录覆盖 45,033 条。默认运行图仅包含 active 节点与关系，加载时校验发布清单和 SHA-256；完整初标数据不等同于全部已发布可检索题。

### TG：让自然触发的追问形成经验

本场拷打链是一组并列候选，每个节点描述「考什么、怎么问、何时触发」，生成时不预设递进顺序。

追问官实际采用某个候选后，回传来源节点与采用情况，后端记录命中。同场、同项目里真实发生的追问先后形成 `OBSERVED_NEXT` 有向边。**命中表示这条追问被自然采用，与候选人是否答对分开统计。**

![TG 设计：候选生成、自然触发、来源反馈、节点复用与正向召回](assets/readme/diagrams/06-tg-storage-detail.png)

<details>
<summary>图示与当前实现的对应范围</summary>

这六张图用于解释系统设计。当前版本在生成后通过轻量校验即可保留 TG 候选节点及挂载；只有真实采用才增加命中并建立顺序边。图 6 中「仅触发后入库」表示进一步收紧节点沉淀策略的目标。

历史 TG 材料已接入追问官；图 2 中「TG 同时供给拷打链生成」的部分尚待接入，目前编链使用项目画像和原始召回材料。追问模式的当前复用依据是三字段规范化，不宣称已实现完整的语义节点归并。

</details>

### 离线检索实验

历史开发实验基于 9,000 条记录构建的图，包含 24 个需求、2 个随机种子，并以隐藏方法来源的 LLM 评审比较返回题目。

| 方法 | 直接相关 P@10 | 至少辅助相关 P@10 |
| --- | ---: | ---: |
| 原始标签评分组件 | 36.0% | 74.2% |
| AI 细标签平铺 | 65.2% | 88.8% |
| MG / SG 图 + 规则排序 | 64.2% | 90.8% |
| MG / SG 图 + GPT-5.6 语义重排 | **90.2%** | **96.2%** |

直接相关表示题目明确覆盖本次需求；辅助相关表示可补充准备。实验支持「同一图短名单上的语义重排改善选题」这一结论；这些是固定数据上的模型评审结果，不能把全部收益归因于图结构，也不代表当前线上模型的效果或延迟。

[查看冻结版本的完整实验方法、延迟与局限](https://github.com/30bef100w/interview-agent/blob/05dd588c538f17c4f062e2d21f021c6ed96d0b98/docs/MG-KG四组检索与LLM重排评测-2026-11-06.md)。

## 技术栈与目录

| 层次 | 技术与实现 |
| --- | --- |
| 用户端与运营平台 | Next.js、React、TypeScript、Tailwind CSS、Monaco Editor |
| API 与面试引擎 | FastAPI、Python、状态机、异步备题、WebSocket / SSE |
| 内容与经验 | MG / SG 不可变运行快照、TG 在线存储、企业优先与去重 |
| 数据与恢复 | PostgreSQL / SQLite、SQLAlchemy、Redis 检查点与文件兜底 |
| 模型与语音 | OpenAI 兼容接口、个人 Key 配置、faster-whisper、edge-tts；语音按部署配置启用 |
| 部署与检查 | Docker Compose、Nginx、GitHub Actions、隔离判题镜像 |

```text
backend/
  app/          API、面试引擎、图检索、模型接入与判题
  graph/        已验证的 MG / SG 运行快照
  bundled/      默认算法题面、参考解与随机用例生成器
  data/         基础配置；运行时数据与自有题库放在此处
  sandbox/      生产隔离判题镜像
frontend/       用户端、运营平台、语音交互和在线编辑器
deploy/         本地启动、生产部署、Nginx 与维护脚本
assets/readme/  本页使用的六张设计图和产品截图
.github/        前后端构建与整套启动检查
```

前后端依赖与构建入口相互独立，统一保存在 `main`。默认算法库包含 **6 道可判题题目**及四种语言模板；可使用自有 `backend/data/knowledge_base/questions_dedup.jsonl`、`hot100.json` 与 `coding_problems.json` 覆盖默认数据。没有独立题库时，岗位检索与八股兜底直接复用已发布的图快照。

## 本地开发

不用 Docker 时，需要 Python 3.11+、Node.js 20.9+。Python 算法可直接运行；Java / C++ / Go 判题需要本机对应的编译器。

**后端**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8001
```

可以在 `backend/.env` 配置共享模型 Key，也可以启动后在网页「模型设置」填写个人 Key。Windows 使用 `.venv\Scripts\activate` 激活虚拟环境。

**前端：另开一个终端**

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

访问 [http://localhost:3000](http://localhost:3000)。本地配置让 HTTP 和 WebSocket 都连接 `http://127.0.0.1:8001`；改后端端口时，同步修改 `frontend/.env.local` 中的地址。

## 生产部署

```bash
cp deploy/env.example .env
# 配置模型 Key、JWT_SECRET、数据库密码及 PUBLIC_ORIGIN
docker compose --profile bundled-db up -d --build
```

Nginx 提供统一入口并转发 API 与 WebSocket；健康检查为 `/api/health` 和 `/api/ready`。HTTPS 配置见 [Compose 覆盖文件](deploy/docker-compose.https.yml)与 [Nginx HTTPS 配置](deploy/nginx.https.conf)，证书需在服务器准备。

生产算法题通过独立隔离容器执行。[执行镜像](backend/sandbox/Dockerfile)和 [rootless Docker 初始化脚本](deploy/ops/setup-rootless-judge.sh)随仓库提供。按环境设置 `CODE_RUNNER_BACKEND`、`CODE_RUNNER_IMAGE` 和 Docker 连接后启用判题。

已部署的 Git 工作副本可运行 `./deploy/update.sh` 更新，脚本在重启前构建并校验图快照。数据库、上传简历、TG 和日志保存在运行目录或数据卷中。语音模型首次使用时下载，也可预放在 `backend/data/whisper-small/`。

## 构建检查与协作

GitHub Actions 从干净 checkout 验证前后端构建、后端启动与数据库迁移、生产图快照、默认题库、算法判题和 Compose 完整联通；集成检查不调用收费模型接口。

```bash
# frontend/ 下
npm run typecheck
npm run build

# backend/ 下
python scripts/check_graph_release.py
```

标注数据与工具保留在 [annotation/remaining-36033 分支](https://github.com/30bef100w/interview-agent/tree/annotation/remaining-36033)。欢迎通过 [Issues](https://github.com/30bef100w/interview-agent/issues)反馈面试体验、检索效果和部署问题。

`.env*`、个人简历、API Key、运行状态和离线中间产物不提交到仓库。

## License

[MIT](LICENSE)
