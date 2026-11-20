# Repository Guidelines

## 目录与模块

后端业务代码位于 `backend/app/modules/`，数据库迁移位于 `backend/alembic/`。管理后台和手机端分别位于 `apps/admin-web/` 与 `apps/mobile-web/`，共享 API 客户端和类型位于 `packages/`。部署配置放在 `deploy/`，跨端测试放在 `tests/`，经确认可入库的测试材料放在 `fixtures/`。需求和阶段验收见 `docs/`。

## 构建与测试

- `docker compose up -d --build` 启动应用和依赖。首次启动按 README 初始化管理员。
- `npm ci && npm run build` 安装前端依赖并构建两个客户端。
- `docker compose run --rm test` 在隔离的 PostgreSQL 测试库运行 pytest。
- `npm run test:e2e` 对运行中的应用执行 Playwright 测试。
- 每个数据库结构变更须配套 Alembic 迁移。测试覆盖角色越权、首次修改密码、账号停用和审计等关键路径。涉及数量、并发或事务的功能使用 PostgreSQL 验证。

## 命名与业务约束

Python 使用四空格、类型注解和 snake_case。TypeScript 使用两空格，Vue 组件使用 PascalCase，共享业务类型放在 `packages/shared-types/`。pytest 文件使用 `test_*.py`，Playwright 文件使用 `*.spec.ts`。REST API 使用 `/api/v1`。

分别管理 BOM、工艺和设备执行。发布版本不可变，工单冻结执行快照。设备独立编号，数量和历史按设备计算。人员身份取自服务端认证上下文。历史流水和审计采用追加记录。配置通过环境变量注入，密钥和真实生产资料留在仓库之外。

## 提交与评审

提交标题使用简洁的动词短语。PR 写明改动范围、验证方法和迁移影响，关联已有需求或问题。界面变更附截图。按开发计划提交当前里程碑范围内的改动。
