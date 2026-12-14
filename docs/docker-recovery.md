# Docker 单机构部署与恢复演练

在仓库根目录用 Docker Compose v2 执行。默认仅监听本机 8180，应用使用独立账号、生产发布限制和本地模拟问诊。没有已发布病例时目录为空。镜像不含 Nexent、语音模型或运行数据。每个机构使用不同项目名、端口和卷。

~~~powershell
docker compose -p training config --quiet
docker compose -p training up -d --build --wait
Invoke-RestMethod http://127.0.0.1:8180/health
docker compose -p training exec clinical python scripts/manage_accounts.py create teacher01 --role teacher
docker compose -p training exec clinical python scripts/configure_department_catalog.py --show
~~~

数据卷 /srv/data 由 clinical（10001）写入。科室启停是完整替换，先核对现有配置。升级前停止全部写入者，保留原镜像版本和数据卷。以下命令用新的本机目录保存快照和恢复副本，快照含账号与教学记录，限制访问。

~~~powershell
$archive = (New-Item -ItemType Directory -Path "local-only/container-$(Get-Date -Format yyyyMMddHHmmss)").FullName
docker compose -p training stop clinical
docker compose -p training run --rm --no-deps -v "${archive}:/archive" clinical python scripts/backup_restore.py backup --data-dir /srv/data --destination /archive/snapshot --confirm-services-stopped
docker compose -p training run --rm --no-deps -v "${archive}:/archive" clinical python scripts/backup_restore.py restore --source /archive/snapshot --target-data-dir /archive/restored --confirm-services-stopped
docker compose -p training run --rm --no-deps -v "${archive}:/archive" -e APP_DATA_DIR=/archive/restored -p 127.0.0.1:8181:8000 clinical
~~~

各步成功再继续。另开窗口在 8181 核对科室、账号、旧训练版本和封存分数。结束恢复演练后用 Ctrl+C 关闭副本，再用 docker compose -p training start clinical 恢复原服务。升级失败时用升级前镜像和升级前快照独立恢复，先核对升级后的新增数据再切换。

## 2026-12-14 复验

Compose 配置通过。Docker Hub 拒绝连接，标准 Python 3.11 镜像和锁定依赖构建待联网复验。替代实验使用本机 nexent/nexent:v2.8.4 自带依赖，关闭外网。首次数字 UID 缺用户记录，科室保存失败，补建用户后通过。生产模式访问首页和健康检查均 200，草稿布置返回 422。隔离开发模式下只启用 03.01，仅 CASE-004 可见。独立师生账号、改密、布置、问诊和同请求交卷两次通过，封存 0/16。重启后重新登录，完整评分相同。停机备份并恢复四个文件至新卷，另一容器重新登录，评分再次逐字段相同。已移除临时容器、演练卷及替代镜像。未测试 Windows 主机挂载路径的权限。
## 2026-12-15 锁定依赖构建与恢复

Docker Hub 直接拉取仍超时。Google 镜像和 Amazon ECR Public 的 Python 3.11 slim Bookworm 清单给出了相同的 Linux amd64 摘要。可按本批次固定摘要复建。

~~~powershell
docker compose -p clinicaltrial build --build-arg PYTHON_IMAGE=mirror.gcr.io/library/python@sha256:0f6686ddd2ccdb042d2b5b15f1cc6f015b2fdf5dc159fcccd9d4ad9d70904898
docker run --rm --network none clinicaltrial-clinical python -m pip check
.venv/Scripts/python.exe scripts/rehearse_container.py clinicaltrial-clinical
~~~

构建采用 requirements.lock 和 --require-hashes。镜像 bee1c56f4ff3 的 pip check 未发现依赖冲突。脚本以无外网的临时容器验证 UID 10001、主页、健康检查和生产模式草稿拒绝。开发模式启用呼吸科，创建师生和任务，问出气短和休息缓解后封存 1 分。重复交卷返回同一事件。重启、离线备份和恢复到第二个卷后分别重新登录，完整评分逐字段相等。脚本退出时移除其创建的容器和卷。此脚本针对当前全草稿的内置病例集，病例正式发布后需同步调整预期。实测范围为同机 Linux 容器和 Docker 卷。
