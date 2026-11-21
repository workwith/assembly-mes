# 装配 MES

面向非标设备制造的通用装配管理系统。源码已实现至 M4，覆盖账号权限、审计、通用 BOM、装配工艺路线、生产工单、设备实例和手机端装配。业务需求、设计和分阶段验收见 [docs/](docs/)。

## 本地启动

需要 Docker Engine 和 Docker Compose。复制配置模板，将两个空密码字段分别替换为独立随机值。建议使用 `openssl rand -hex 32` 生成，数据库密码使用十六进制以便直接用于连接 URI。已有数据卷时，修改环境变量前先在数据库内轮换相应密码。

```sh
cp .env.example .env
chmod 600 .env
docker compose config -q
docker compose up -d --build
docker compose ps -a
```

`migrate` 成功退出后 API 启动。默认只在回环地址监听。管理后台在 `http://127.0.0.1:8080/`，移动工作台在 `/mobile/`，OpenAPI 在 `/api/v1/docs`。用 `curl -fsS http://127.0.0.1:8080/api/v1/health` 验证 API 与数据库连接。

手机需要从同一局域网访问时，可在 `.env` 中设置 `MES_LAN_BIND` 为服务器的局域网 IP，再运行 `docker compose up -d --no-deps web`。这样可以继续从本机地址使用管理后台，手机则使用服务器的局域网地址和 `/mobile/` 路径。

### 首位管理员

```sh
docker compose exec api python -m app.bootstrap --username mes-admin
```

在终端提示中输入并确认独立的初始密码。系统没有预设账号。初始化只允许执行一次，数据库通过迁移预置管理员和装配员角色及权限。登录后立即完成改密，再通过「人员管理」创建班组和人员，使用安全渠道交付临时密码。管理员可管理账号、工单并查看审计。启用的装配员可以接续任意已就绪的共享工序，拍照留痕后直接完成。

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

- 现场部署使用 HTTPS，将 `COOKIE_SECURE` 设为 `true`。按部署拓扑设置 Nginx 的可信代理和监听地址。手机 PWA 的安装与离线提示要求 HTTPS 或浏览器本机可信地址。
- API 写请求需要 `X-MES-Request: 1`。会话使用仅同站、HttpOnly Cookie。API 错误返回 `detail.code`。Nginx 对登录请求限速。
- PostgreSQL 与 MinIO 仅在 Compose 网络内访问。定期备份数据卷并验证恢复。存储默认镜像是固定摘要的 MinIO 社区构建，可用 `MINIO_IMAGE` 替换为组织批准的 MinIO 镜像。首次导入创建私有业务桶 `mes-bom`，可使用 `S3_*` 环境变量配置兼容对象存储。
- 真实 BOM 样本位于 `fixtures/`，排除在 Git 与镜像构建上下文之外，用于 M1 验收，具体映射与操作见 [BOM 导入指南](docs/bom-import.md)。


mes-admin
密码 mestest12345

M2 工艺路线的操作、数量口径、发布规则和测试说明见 [工艺路线指南](docs/process-routing.md)。

M3 工单的操作、受控配置、手机端只读 API 和验收方式见 [生产工单指南](docs/production-orders.md)。

M4 的任务查找、安装、工序完成与弱网操作见 [手机端现场装配指南](docs/mobile-assembly.md)。
