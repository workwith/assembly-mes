# 装配 MES

面向非标设备制造的通用装配管理系统。源码已实现至 M4，覆盖账号权限、审计、通用 BOM、装配工艺路线、生产工单、设备实例和手机端装配。业务需求、设计和分阶段验收见 [docs/](docs/)。

## 新服务器部署

以下命令以全新 Ubuntu 24.04 LTS 服务器和普通 sudo 用户为例。宿主机需要 Git、Docker Engine、Buildx、Docker Compose 插件、curl 和 OpenSSL。PostgreSQL、MinIO 和应用 Nginx 由 Compose 运行，Python、Node.js 和 npm 由镜像负责。服务器首次构建需要能访问 GitHub、容器镜像仓库及 npm、PyPI。

### 1. 安装 Docker 和部署工具

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssh-client openssl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsS https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
{
  echo 'Types: deb'
  echo 'URIs: https://download.docker.com/linux/ubuntu'
  echo "Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}"
  echo 'Components: stable'
  echo "Architectures: $(dpkg --print-architecture)"
  echo 'Signed-By: /etc/apt/keyrings/docker.asc'
} | sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker compose version
```

其他系统请按对应发行版安装 Docker Engine 和 Compose 插件。 [Docker 官方安装文档](https://docs.docker.com/engine/install/ubuntu/)

### 2. 下载代码并配置

使用有仓库读取权限的 GitHub SSH 密钥执行克隆。若部署用户还没有密钥，可运行 `ssh-keygen -t ed25519`，再用 `cat ~/.ssh/id_ed25519.pub` 获取公钥，请仓库管理员将其添加为只读部署密钥。所有 Compose 命令在仓库目录运行，并使用同一个项目名 `assembly-mes`。

```sh
git clone git@github.com:workwith/assembly-mes.git
cd assembly-mes
install -m 600 .env.example .env
sed -i "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
sed -i "s/^MINIO_ROOT_PASSWORD=$/MINIO_ROOT_PASSWORD=$(openssl rand -hex 32)/" .env
sudo docker compose -p assembly-mes config -q
```

生成密钥的命令仅用于首次部署。在已有部署中保留原来的 `.env` 和项目名。两个密码独立生成，数据库密码使用十六进制便于用于连接 URI。

| 访问方式 | `.env` 设置 | 访问地址 |
| --- | --- | --- |
| 服务器本机检查 | 保留模板默认值 | `http://127.0.0.1:8080/` |
| 可信局域网 HTTP | 保留 `MES_BIND=127.0.0.1` 和 `COOKIE_SECURE=false`，另外设置 `MES_LAN_BIND` 为服务器固定的局域网 IP | `http://服务器局域网IP:8080/` |
| 域名 HTTPS | 保留 `MES_BIND=127.0.0.1`，将 `COOKIE_SECURE` 设为 `true`，移除或注释 `MES_LAN_BIND` | `https://你的域名/` |

使用手机时，在相同地址后加 `/mobile/`。局域网模式可用 `ip -br addr` 查看服务器地址，并确认手机能访问该地址的 8080 端口。公网部署使用下面的 HTTPS 配置，防火墙或云安全组只开放必要的 SSH、80 和 443 端口。数据库和对象存储端口由 Compose 保留在内部网络。

管理后台侧栏的「移动工作台」会显示访问二维码。通过局域网 IP 或域名打开后台时，二维码使用当前访问地址。通过服务器本机地址打开后台时，二维码使用构建 Web 镜像时设置的 `MES_LAN_BIND`。修改该地址后，用第 3 步的命令重新构建并启动 Web 服务。

### 3. 构建、启动并检查

```sh
sudo docker compose -p assembly-mes pull db storage
sudo docker compose -p assembly-mes build api migrate web
sudo docker compose -p assembly-mes up -d --no-build
sudo docker compose -p assembly-mes ps -a
sudo docker compose -p assembly-mes logs --tail=100 migrate
curl -fsS http://127.0.0.1:8080/api/v1/health
sudo docker compose -p assembly-mes exec api alembic current
```

确认 `migrate` 为 `Exited (0)`，API 为 `healthy`，健康接口返回 `{"status":"ok"}`。首次构建较慢，单独执行构建命令可以看出停在拉镜像、下载依赖还是编译前端。中断后可以重新运行构建并复用已有缓存。若迁移失败，先查看 `migrate` 日志，保留现有数据卷。

### 4. 初始化首位管理员

```sh
sudo docker compose -p assembly-mes exec api python -m app.bootstrap --username mes-admin
```

在交互终端输入并确认自行设置的初始密码。系统没有预设密码，初始化只能执行一次。打开后台登录并完成首次改密，再从「人员管理」创建员工账号和班组。装配员可以接续已就绪的共享工序。

### 5. 配置域名 HTTPS

此示例要求域名已解析到服务器，且 80 和 443 端口可从外部访问。将示例域名替换为自己的域名，并按上表配置 `.env`。内网域名可以改用组织签发的证书。

```sh
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo tee /etc/nginx/sites-available/assembly-mes >/dev/null <<'NGINX'
server {
    listen 80;
    server_name mes.example.com;
    client_max_body_size 52m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 190s;
    }
}
NGINX
sudo ln -s /etc/nginx/sites-available/assembly-mes /etc/nginx/sites-enabled/assembly-mes
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
sudo certbot --nginx --redirect -d mes.example.com
sudo certbot renew --dry-run
sudo docker compose -p assembly-mes up -d
curl -fsS https://mes.example.com/api/v1/health
```

通过 HTTPS 打开后台和手机工作台，验证登录、BOM 图片和照片上传。手机端 PWA 安装需要 HTTPS 或浏览器本机可信地址。

### 数据位置、备份与更新

项目名为 `assembly-mes` 时，PostgreSQL 使用 `assembly-mes_postgres`，MinIO 使用 `assembly-mes_storage`。Excel 原件、BOM 图片及装配照片保存在对象存储中，对应业务记录保存在 PostgreSQL 中。常规升级保留这两个卷，勿执行 `docker compose down -v`。

内置 MinIO 部署可用下面的命令在维护窗口做配套备份。执行前通知操作人员保存工作，完成后立即重启服务。若使用外部 S3，请在同一停写窗口通过该服务的备份工具备份业务桶。

```sh
(
  set -eu
  umask 077
  backup_dir="$HOME/mes-backups/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$backup_dir"
  trap 'sudo docker compose -p assembly-mes start storage api web' EXIT
  sudo docker compose -p assembly-mes stop web api storage
  sudo docker compose -p assembly-mes exec -T db pg_dump -U mes -d mes -Fc > "$backup_dir/postgres.dump"
  sudo docker compose -p assembly-mes exec -T db pg_restore --list < "$backup_dir/postgres.dump" > "$backup_dir/postgres.toc"
  sudo docker run --rm --network none --entrypoint tar \
    --mount type=volume,src=assembly-mes_storage,dst=/data,readonly \
    postgres:16-alpine -czf - -C /data . > "$backup_dir/minio.tar.gz"
  gzip -t "$backup_dir/minio.tar.gz"
  cp .env "$backup_dir/mes.env"
  (cd "$backup_dir" && sha256sum postgres.dump minio.tar.gz mes.env > SHA256SUMS && sha256sum -c SHA256SUMS)
  printf '备份目录：%s\n' "$backup_dir"
)
```

将备份加密复制到另一台机器，定期在隔离实例上恢复验证。备份未完成或校验失败时，先启动原服务并排查，再安排升级。升级前保留原镜像和提交版本。完成备份后从仓库目录更新，重复第 3 步并确认迁移版本。如果升级后已有新业务写入，先核对新旧模式兼容性和备份时点，再决定回滚方式。

```sh
git rev-parse HEAD
git pull --ff-only
sudo docker compose -p assembly-mes build api migrate web
sudo docker compose -p assembly-mes up -d --no-build
sudo docker compose -p assembly-mes ps -a
sudo docker compose -p assembly-mes logs --tail=100 migrate
sudo docker compose -p assembly-mes exec api alembic current
curl -fsS http://127.0.0.1:8080/api/v1/health
```

## 开发与测试

```sh
npm ci
npm run dev:admin
npm run dev:mobile
npm run build
npm run generate:api
docker compose run --build --rm test
```

两个前端开发命令请在独立终端执行，开发服务器分别使用 5173 和 5174 端口，向默认 8080 端口代理 API。 `generate:api` 从运行中 API 更新共享 OpenAPI 类型。pytest 在隔离网络的 `mes_test` 数据库验证迁移、权限、改密、吊销与审计。

在测试部署登录并改密后，设置 `MES_E2E_ADMIN` 与 `MES_E2E_ADMIN_PASSWORD` 环境变量，运行 `npx playwright install --with-deps chromium` 和 `npm run test:e2e`。如使用其他地址，设置 `MES_E2E_URL`。浏览器测试会在测试部署中创建装配人员和审计记录。

## 部署与接口

- API 写请求需要 `X-MES-Request: 1`。会话使用仅同站、HttpOnly Cookie。API 错误返回 `detail.code`。Nginx 对登录请求限速。
- PostgreSQL 与 MinIO 仅在 Compose 网络内访问。定期备份数据卷并验证恢复。存储默认镜像是固定摘要的 MinIO 社区构建，可用 `MINIO_IMAGE` 替换为组织批准的 MinIO 镜像。首次导入创建私有业务桶 `mes-bom`，可使用 `S3_*` 环境变量配置兼容对象存储。
- 真实 BOM 样本位于 `fixtures/`，排除在 Git 与镜像构建上下文之外，用于 M1 验收，具体映射与操作见 [BOM 导入指南](docs/bom-import.md)。


M2 工艺路线的操作、数量口径、发布规则和测试说明见 [工艺路线指南](docs/process-routing.md)。

M3 工单的操作、受控配置、手机端只读 API 和验收方式见 [生产工单指南](docs/production-orders.md)。

M4 的任务查找、安装、工序完成与弱网操作见 [手机端现场装配指南](docs/mobile-assembly.md)。
