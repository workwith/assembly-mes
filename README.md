# 连钻 ERP + MES

面向非标设备制造，贯通工程 BOM、工艺、生产工单、现场装配和库房收发。PC 管理后台与手机工作台共享同一套业务数据。前端使用 Vue 3、TypeScript、Element Plus 和 Vant，后端使用 FastAPI、PostgreSQL 与 MinIO。

[使用说明](#使用说明) · [首次部署](#首次部署) · [更新部署](#更新已部署的系统) · [停止与恢复](#停止与恢复)

## 使用说明

### 登录与导航

- PC 打开服务器首页。点击分组展开或收起子菜单，点击左上角折叠按钮只保留图标，再点图标展开。浏览器按账号记住菜单状态，打开页面时自动展开所属分组。顶部「查找页面」输入关键词，按回车进入首个结果。
- 管理员从「系统管理 → 人员管理」创建账号、设置密码和角色。只负责库房时仅勾选「库房人员」。装配员使用手机，库管可在 PC 和手机操作，兼任人员可在手机切换工作台。
- 手机与服务器网络互通后，扫描侧栏底部「移动工作台」二维码或打开服务器的 `/mobile/`。二维码用于访问登录页。无法连接时先核对服务器局域网地址、端口和防火墙。
- 标有「规划中」的菜单仅供预览，包括采购、质量、交付与售后、数据分析等。当前在人员管理分配角色。

### 从设计到装配

1. **研发管理 → BOM 管理**。从 SOLIDWORKS 大国工匠导出 Excel 级别表，保留层级、截图和重复位置。选型号导入，预览图号、数量、材质、配置和图片，处理校验错误后发布。详见[模板与领料规则](docs/picking.md)。
2. **生产管理 → 工艺路线**。选已发布 BOM，添加工序、前置依赖和装配指导。按安装位置分配用量，设置关键件、零件照片与工序整体照片要求，校验后发布。
3. **生产管理 → 生产工单**。选择匹配的型号、BOM 和工艺版本，填写 1–100 台并下达。每台独立生成序列号、任务和需求。已发布版本需复制修订。应用到在制工单前先暂停，预览未开始工序的变化，确认后恢复。
4. **手机 → 工单领料**。与库管核对工单、设备、位置和同行人，登记实领或缺料。整套发放须在该分支首次登记前选择「改领整套」。PC「库房管理 → 领料管理」可核对记录。领料登记不扣库存。
5. **手机 → 我的任务**。装配人员共享任务，按设备和工序选择零件，查看图片与指导，输入本次数量、备注，按规则拍照并确认安装。用料完成后按要求拍工序整体照片，直接完工。弱网显示待确认时，保留原草稿和提交编号，先查提交结果，避免重复安装。
6. **生产管理 → 设备实例 / 装配追溯**。先选工单，再查设备序列号，打开任务选择工序，核对进度、零件安装照片和备注。工作台可查看生产进度，在「项目管理 → 问题排期」关联工单、安排日期及更新状态。「系统管理 → 操作日志」可按日期查询。

### 库房收发

1. 管理员从「研发管理 → 物料中心」进入，库管从「库房管理 → 物料中心」进入。先查重，再关联已发布 BOM 物料或手动建档，核对图号、规格和单位。进入「库位管理」选择物料，登记货架、层号和位号。历史备件可直接关联，已有余额无需重新入库。
2. PC「库房管理」或手机「库房工作台」登记到货，按需上传照片。**到货登记不加库存**。实物上架时开入库单，发出时开出库单。选择库位、填写数量和关联单号，核对后确认过账。多行中任一行余额不足或已变动时整单不生效，重新选择变动行后再提交。
3. 「库存管理」查看备件、分类和照片。「出入库流水」查询经办人、单号及前后余额，打开单据打印或导出 Excel。网络中断时保留原页面和原编号，离开页面后先查流水。错单核实后开反向单并备注原单号。详见[库房说明](docs/warehouse.md)。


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

如果直接在服务器上修改了代码，跳过 `git pull`，直接执行下面的构建步骤。涉及数据库迁移时，先安排维护窗口，暂停业务写入。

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

后台和手机端共用 `web` 镜像。更新后在浏览器刷新页面，手机若仍显示旧界面，关闭工作台后重新打开 `/mobile/`。从到货管理版本升级需完整更新，依次执行 `0016_picking`、`0017_inventory`。原库存正余额自动结转为期初单。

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

PostgreSQL 业务数据与 MinIO 原文件、照片分别保存在主机 Docker 命名卷 `assembly-mes_postgres` 和 `assembly-mes_storage`。用 `docker volume inspect assembly-mes_postgres assembly-mes_storage` 查看挂载目录。重建应用容器会继续使用原卷。

请勿执行 `docker compose down -v`，它会删除 PostgreSQL 和 MinIO 的数据卷。
