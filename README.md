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
docker compose -p assembly-mes exec api python -m app.bootstrap --username mes-admin
```

按终端提示设置首位管理员的初始密码，首次登录后修改。后台路径是 `/`，手机工作台路径是 `/mobile/`。

## 更新已部署的系统

进入原部署目录，保留现有 `.env` 和 Compose 数据卷。涉及数据库迁移时，先配套备份 PostgreSQL 和 MinIO。

```sh
git pull --ff-only
docker compose -p assembly-mes config -q
docker compose -p assembly-mes build api migrate web
docker compose -p assembly-mes up -d --no-build --wait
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
