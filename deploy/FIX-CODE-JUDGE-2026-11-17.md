# 云端代码题运行与提交修复 · 2026-11-17

状态：已接入生产并通过实际 HTTPS 提交验证。

## 故障原因

11 月 16 日新后端在生产默认要求 Docker 隔离判题，但 API 容器缺少 Docker CLI，服务器也没有配置判题镜像和独立执行服务。可用语言列表为空，代码运行/提交接口因此返回 503。这是部署依赖未配置，不能通过允许用户代码直接在 API 容器内运行来处理。

## 已实施

- 创建专用低权限账号 `deepask-judge`（UID 1002），账号禁用交互登录，不加入 `docker` 或 `sudo` 组。
- 安装 uidmap、slirp4netns、fuse-overlayfs，使用 rootless Docker 与 systemd 用户服务；启用 linger 和自启动。
- 判题专用 socket：`/var/lib/deepask-judge/run/docker.sock`，没有对外监听 TCP 端口。
- 整个判题用户 slice 上限：1500 MiB 内存、1.5 CPU、768 tasks；实际检查 systemd 配置生效。
- 判题镜像：`deepask-code-runner:release-20261116`，导入到专用 rootless daemon。
- 镜像 ID：`sha256:6703ea21e5f003638e3336bbce603bd8ec4b4940c5c9dbb432d119b222f5423a`。
- 镜像复用已部署后端的编译工具链，仅将 worker 所需模块放到低权限用户可读的 `/opt/runner`；不使用生产环境变量和持久卷。
- 生产 Compose override 只给 backend 添加 Docker CLI 的只读挂载、专用 rootless socket 目录挂载，以及 `CODE_RUNNER_BACKEND=docker`、固定判题镜像名和 `DOCKER_HOST`。
- 每次判题启动独立容器：用户 10001、无网络、只读根文件系统、无新增权限/额外 capabilities、512 MiB 内存、1 CPU、64 pids，临时目录和输出均有限制。
- 没有挂载 root Docker socket，没有修改前端、业务后端镜像、HTTPS 配置或数据库结构；只重建 backend 以接入挂载和环境设置。

配置依赖安装时，发现旧 `apt-get install -y certbot` 进程已挂起约七天且无子进程。确认 `dpkg --audit` 为空后，正常终止该挂起进程并释放锁，没有删除锁文件或中断正在运行的 dpkg。

## 实际验证

1. Python、Java、C++、Go 各自的函数模式与手撕模式，合计 8 项实际编译/运行测试全部通过。
2. 错误答案检测和无限循环超时检测通过。
3. 隔离验证 10 项通过：非 root 用户、无生产环境凭据、无生产文件、无 Docker socket、根目录不可写、无外网访问、内存上限、pids 上限、文件描述符上限、文件大小上限。
4. 在临时账号与临时面试上访问真实 HTTPS `/api/interview/session/{id}/code/run`：正确解通过、错误解得到 wrong_answer。
5. 真实 `/code/submit` 提交 O(n) 的 two-sum 解：3 个示例通过、100 组隐藏对拍通过、性能测试通过、最终 accepted，真实平台模型代码评审成功。
6. 提交后数据库恰好保存一份答案和一份代码，cursor 与轮次各推进一次；携带相同 submission_id 再次提交返回相同结果，没有重复保存或再次推进。
7. 临时测试账号、简历、面试及依赖数据已删除；原有账号与会话不用于本轮写入测试。结束时业务数据为 8 用户、34 面试、7 简历，测试账号数为 0。
8. 当前真实活动算法题会话的题目有对应判题配置。生产接口 `/api/ready` 200，启动后应用日志计数 ERROR=0、traceback=0。

验证时曾将题库的暴力参考解作为提交内容，示例与随机对拍通过，但正确触发性能超时；后续使用 O(n) 解通过完整提交。参考解用于小规模随机对拍，不能假设其能通过大数据性能限制。没有为通过测试而放宽性能阈值。

本轮验证覆盖 four languages 的运行和 Python 的完整 HTTP 提交流程，不代表逐题验证了整个算法题库。systemd 自启动配置已核对，未重启整台生产服务器。

## 备份与维护

接入前备份：`/var/backups/deepask/judge-enable-20261117T020404Z`，包含接入前 Compose override、数据库 dump、容器与配置指纹。

原应用镜像仍为 `deepask-backend:local-20261113-1ba27fa`。旧数据库与完整后端切换备份继续保留。前端、Nginx、PostgreSQL、Redis 容器 ID 未变化。

新增可复用文件：

- `backend/sandbox/Dockerfile.release`：判题运行镜像。
- `deploy/ops/setup-rootless-judge.sh`：专用账号、systemd 与 rootless daemon 配置。
- `deploy/ops/enable-rootless-judge.sh`：备份后只接入 backend，失败自动恢复原 override。
- `deploy/ops/verify-rootless-judge.py`：真实编译/运行与隔离检查。
- `deploy/ops/verify-code-submit.py`：临时会话上的真实 HTTPS 运行、提交与幂等验证。

生产 override 现已包含判题挂载，不应再次执行只支持首次接入的 enable 脚本。维护时保留专用账号、systemd 服务、socket 目录与 rootless 镜像；不要将 `DOCKER_HOST` 改向宿主 root Docker。
