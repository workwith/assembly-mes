# 装配 MES

## 首次部署

服务器需要 Git、SSH 客户端、OpenSSL、curl，以及 Docker Engine、Buildx 和 Compose 插件。PostgreSQL 和 MinIO 由 Compose 启动。安装 Docker 后用 `docker compose version` 检查。 [Docker 官方安装文档](https://docs.docker.com/engine/install/ubuntu/)

用有仓库读取权限的 GitHub SSH 密钥克隆代码。以下命令在仓库目录执行，Compose 项目名统一为 `assembly-mes`。如果当前用户需要提权运行 Docker，在 Docker 命令前加 `sudo`。

```sh
git clone git@github.com:workwith/assembly-mes.git
cd assembly-mes
install -m 600 .env.example .env
sed -i "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
sed -i "s/^MINIO_ROOT_PASSWORD=$/MINIO_ROOT_PASSWORD=$(openssl rand -hex 32)/" .env
```

服务器本机访问使用默认地址 `http://127.0.0.1:8080/`。手机从局域网访问时，在首次构建前把 `MES_LAN_BIND` 写入 `.env`，值为服务器的局域网 IP。使用域名 HTTPS 时，将 `COOKIE_SECURE` 设为 `true`，并将 HTTPS 反向代理指向 `127.0.0.1:8080`。

```sh
docker compose -p assembly-mes config -q
docker compose -p assembly-mes pull db storage
docker compose -p assembly-mes build api migrate web
docker compose -p assembly-mes up -d --no-build --wait
docker compose -p assembly-mes exec api python -m app.bootstrap
```

最后一条命令仅在首次初始化时执行，默认账号和密码均为 `admin`。如需自定义，初始化时加 `--username 用户名` 并按提示输入密码。首次登录和重置密码后可直接使用。默认密码公开，建议登录后主动修改。后台路径是 `/`，手机工作台路径是 `/mobile/`。

## 更新已部署的系统

在原服务器的项目目录执行。保留原 `.env`、Compose 项目名和数据卷。无需重新初始化管理员。单独执行 `restart` 不会将修改后的源码打包到容器。

### 1. 确认代码来源

```sh
cd ~/assembly-mes  # 如果安装在其他目录，改成实际路径
git status --short
# 只在需要从 GitHub 更新、且本地改动已妥善保存时执行下一行
git pull --ff-only
```

如果直接在服务器上修改了代码，跳过 `git pull`，直接执行下面的构建步骤。涉及数据库迁移时，先安排维护窗口，备份 PostgreSQL 和 MinIO。

### 2. 更新前后端及数据库

```sh
docker compose -p assembly-mes config -q &&
docker compose -p assembly-mes build api migrate web &&
docker compose -p assembly-mes up -d --no-build --wait
```

构建成功后才会更新容器，`migrate` 会自动执行 Alembic 迁移。随后按下方「查看状态与日志」检查版本和健康状态。若迁移失败，先查看日志，保留数据卷。

### 仅修改前端或 Nginx 时

```sh
docker compose -p assembly-mes build web &&
docker compose -p assembly-mes up -d --no-deps --no-build web
```

后台和手机端共用 `web` 镜像。更新后在浏览器刷新页面，手机若仍显示旧界面，关闭工作台后重新打开 `/mobile/`。本次库房功能包含迁移 `0015_warehouse_arrivals`，首次更新时需执行完整更新。

### 可选操作 · 重置已有管理员

更新后如需将指定管理员的账号和密码都重置为 `admin`，将下面的 `mes-admin` 替换为当前用户名，单独执行一次。此操作会注销该账号的所有会话，保留用户 ID 和历史记录。如果其他账号已占用 `admin`，命令会拒绝重置。日常更新及重启不会重置密码。

```sh
docker compose -p assembly-mes exec api python -m app.bootstrap --reset-admin mes-admin
```

## 查看状态与日志

```sh
docker compose -p assembly-mes ps -a
docker compose -p assembly-mes exec -T api alembic current
curl -fsS http://127.0.0.1:8080/api/v1/health
docker compose -p assembly-mes logs --tail=100 migrate api web
```

迁移容器应显示 `Exited (0)`，API 应显示 `healthy`，健康接口应返回 `{"status":"ok"}`。如果修改过 `MES_PORT`，检查时使用实际端口。

## 停止与恢复

```sh
# 停止服务并保留容器和数据
docker compose -p assembly-mes stop

# 从现有镜像恢复服务
docker compose -p assembly-mes up -d --no-build --wait
```

请勿执行 `docker compose down -v`，它会删除 PostgreSQL 和 MinIO 的数据卷。
