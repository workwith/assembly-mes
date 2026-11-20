# M3 生产工单与设备实例

## 后台操作

1. 进入「生产工单」，选择产品型号、该型号已发布的 BOM 和绑定该 BOM 的已发布工艺版本。输入唯一工单编号、计划台数和名称。草稿允许编辑。
2. 下达工单后进入设备列表。每台设备获得独立序列号（例如 `WO-2026-001`）、扫码标识、任务、任务依赖和物料需求。重复提交下达返回原工单。保存和状态操作携带修订号，过期操作需刷新。
3. 打开设备任务详情，可查看工位、分配人员、装配规则、工序依赖、说明和附件。待执行任务可以分配给具备该工序角色的启用人员。
4. 修改设备配置时，在目标设备选择 BOM 位置，提交有效需求量及原因。暂停工单后，有审批权限的人员可批准或驳回。审批保留原始需求和审批流水，生效数量须覆盖已冻结的工序安装分配量。
5. 已下达工单可以暂停，暂停后可以恢复。已下达或暂停工单可填写原因关闭，待审批的配置申请须先处理。关闭是终态，装配、实验和放行状态独立保存。

单台原始需求按每个安装位置沿父链逐级相乘，同料号的多个位置各自计量。工序安装分配来自已发布工艺。参考或质检关联保留用途。工单进度按已完成工序数及生成的任务数计算。本阶段设备装配、实验和放行分别初始为未开始、未执行和待放行。

## REST API 与权限

| 用途 | 路径（基于 `/api/v1/production`） |
| --- | --- |
| 工单查询及维护 | `GET/POST /orders`，`GET/PUT /orders/{id}` |
| 工单流转 | `POST /orders/{id}/issue`、`pause`、`resume`、`close` |
| 设备与分配 | `GET /orders/{id}/units`、`GET /units/{id}`、`PUT /units/{id}/tasks/{task_id}/assignment` |
| 受控配置 | `POST /units/{id}/changes`、`POST /units/{id}/changes/{change_id}/review` |
| 手机只读 | `GET /mobile/my-tasks`、`GET /mobile/devices/{identifier}`，以及其 `/tasks`、`/materials`、`/materials/{requirement_id}/media` |

设备查询标识可使用序列号或二维码 UUID。默认管理员具有工单管理及审批权限，装配工和质检员可查看分配给自己的任务及其所在设备。图片和附件沿用登录态访问的私有文件接口，见 `/api/v1/openapi.json`。

## 迁移与验收

Alembic 修订 `0004_production` 接续 `0003_routing`，增加工单、设备、工序任务、任务依赖、设备物料需求、任务用料与设备配置变更表。下达事务锁定工单，并一次性写入每台设备的快照。数据库约束限制同设备引用和重复编号。

在隔离 Compose 项目迁移后，使用 `alembic current`、`alembic check` 检查结构。运行 `docker compose run --rm test`、`npm run build` 和 `npm run test:e2e`，Playwright 的地址及账号通过 `MES_E2E_URL`、`MES_E2E_ADMIN` 和 `MES_E2E_ADMIN_PASSWORD` 指向隔离实例。单工单最多 100 台，下达快照的预估记录数上限为 150,000。手机扫码页面、实际安装和验收仍属于后续阶段。
