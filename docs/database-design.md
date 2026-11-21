# 数据库设计

下表中的箭头表示外键，未特别标明的主键均为独立 ID。M0 迁移实现身份、会话和审计。M1 实现型号、物料、BOM 版本、BOM 节点和附件。M2 实现工艺版本、工序、用料、依赖和工艺附件。M3 实现工单、设备、执行快照及设备级配置审批。M4 实现安装流水、现场照片、工序完成和新增需求分配。其余业务表随对应阶段迁移。

| 实体 | 关系与主要约束 |
| --- | --- |
| sys_user、sys_team | 用户名规范化后唯一；班组可空；保留停用用户 |
| sys_role、sys_permission | code 唯一；用户角色和角色权限连接表使用组合主键 |
| auth_session | → 用户；令牌摘要唯一；过期时间索引；改密及停用吊销 |
| audit_log | → 操作者；服务器时间，动作、目标、前后状态；目标和时间索引 |
| product_model、project | 型号和项目编码各自唯一 |
| material | 物料身份摘要唯一；独立于安装位置；节点保存名称、规格与单位快照 |
| bom_version | → 型号；型号与版本号唯一；保留工作表映射、报告、发布操作者和时间；源附件按版本唯一 |
| bom_item | → BOM 版本、同版本父行；版本内位置键唯一；保留原始工作表、行、字段、编码、规格、单位及正数本级数量；累计数量可验证 |
| process_route、process_operation | 路线 → 型号及兼容 BOM 版本；型号、路线编码、版本唯一；工序编码在路线版本内唯一 |
| operation_material、operation_dependency | 用料关联同 BOM 版本的节点，并区分安装分配、参考或质检；安装累计量不超过节点单台需求。依赖边限定同路线，唯一、禁止自环，发布前验证无环 |
| route_asset、operation_media | 工艺附件复用私有对象存储；工序媒体引用固定 BOM 节点图片或本路线上传附件，发布后冻结 |
| work_order、production_unit | 工单 → 型号、发布 BOM 和路线，冻结生成参数；项目分组留待后续阶段。设备 → 工单；工单编号、设备序列号和扫码 UUID 各自唯一 |
| scope_override | → 项目、工单或设备之一；受控审批、优先级设备 > 工单 > 项目；工单冻结适用版本 |
| unit_config_change | → 同设备的物料需求；记录原有效数量、申请数量、原因、申请人及审批结论；每位置至多一条待审批申请 |
| execution_task | → 设备及冻结工序；设备和工序唯一；历史分配人员、状态和当前执行轮次 |
| execution_dependency、execution_material | → 同设备任务、同设备物料需求；保存依赖、用料用途、安装分配及关键零件标记 |
| unit_material_requirement | → 设备及冻结位置，或批准补料来源；设备内位置键唯一；数量非负 |
| assembly_allocation | M4 追加记录与同设备任务、需求关联；保存批准差额的量、原因、操作员、时间 |
| assembly_record、assembly_photo | M4 正常装配流水、工序照片和历史质检记录。流水 → 同设备任务、需求、人员，任务与请求编号唯一；照片 → 流水、MinIO 对象键及内容摘要 |
| material_install_record（后续扩展） | → 设备需求、执行任务、操作人，可关联返工及批次；同设备关系由复合外键保证；正数变更量、方向及轮次；命令幂等键唯一 |
| batch_operation、batch_operation_unit | 批次由操作者及幂等键唯一标识；每批每设备唯一结果；保存请求指纹 |
| rework_order、rework_record | → 单台设备、受影响任务与需求；按审批、拆卸、重装及复验流转；记录依赖计算结果及操作流水 |
| inspection | → 设备、被验收执行轮次、质检员；保存结论与时间，复验追加 |
| attachment、bom_item_media | 对象键唯一，保存摘要、内容类型、上传者；媒体关联位置、顺序及原始单元格；生产记录使用目标专用外键连接表 |
| material_addition_request | → 设备、申请人、审批人；位置、原因、类型、正数量及是否增加需求 |
| testing | 实验定义及工序依赖；多次结果 → 设备、执行人、审核人，测量值与附件独立关联 |

发布在事务内校验并冻结版本及子项，工单和历史引用禁止级联删除。任务、返工与验收使用服务端状态转换。数值使用定点类型，时间使用带时区字段。执行查询索引覆盖设备、任务状态和流水轮次。拆卸产生补偿记录，旧照片及验收始终保留。

## 核心实体关系

```mermaid
erDiagram
    PRODUCT_MODEL ||--o{ BOM_VERSION : defines
    BOM_VERSION ||--o{ BOM_ITEM : contains
    BOM_ITEM o|--o{ BOM_ITEM : parent
    BOM_ITEM ||--o{ BOM_ITEM_MEDIA : illustrates
    ATTACHMENT ||--o{ BOM_ITEM_MEDIA : stores
    PRODUCT_MODEL ||--o{ PROCESS_ROUTE : defines
    PROCESS_ROUTE ||--o{ PROCESS_OPERATION : contains
    PROCESS_OPERATION ||--o{ OPERATION_MATERIAL : requires
    BOM_ITEM ||--o{ OPERATION_MATERIAL : references
    PROCESS_OPERATION ||--o{ OPERATION_DEPENDENCY : precedes
    PROCESS_OPERATION ||--o{ OPERATION_DEPENDENCY : follows
    PROJECT ||--o{ WORK_ORDER : groups
    BOM_VERSION ||--o{ WORK_ORDER : freezes
    PROCESS_ROUTE ||--o{ WORK_ORDER : freezes
    WORK_ORDER ||--o{ PRODUCTION_UNIT : produces
    PRODUCTION_UNIT ||--o{ EXECUTION_TASK : runs
    PRODUCTION_UNIT ||--o{ UNIT_MATERIAL_REQUIREMENT : needs
    UNIT_MATERIAL_REQUIREMENT ||--o{ MATERIAL_INSTALL_RECORD : tracks
    EXECUTION_TASK ||--o{ MATERIAL_INSTALL_RECORD : records
    BATCH_OPERATION ||--o{ BATCH_OPERATION_UNIT : groups
    PRODUCTION_UNIT ||--o{ BATCH_OPERATION_UNIT : participates
    PRODUCTION_UNIT ||--o{ REWORK_ORDER : requests
    REWORK_ORDER ||--o{ REWORK_RECORD : records
    PRODUCTION_UNIT ||--o{ MATERIAL_ADDITION_REQUEST : requests
    PRODUCTION_UNIT ||--o{ INSPECTION : receives
    PRODUCTION_UNIT ||--o{ TESTING_RESULT : reserves
```

## 状态转换

- BOM 和工艺版本按草稿、校验通过、发布流转。草稿修改后须重新校验。发布版本及其子项冻结，调整另建版本。
- M3 工单由草稿下达，已下达可暂停或关闭，已暂停可恢复或关闭；关闭后不可重开。下达冻结工序和设备需求快照。M4 按安装流水汇总有效装配量。工序由未开始进入进行中或已完成。装配员提交足量照片并确认完工后，工序直接完成。
- 补料从待审批进入批准或驳回，批准时记录是否生成或增加设备需求。再次提交须使用新申请或显式修订。
- 返工从待审批进入批准或驳回。批准后按类型记录误确认补偿，或实际拆卸、重装。受影响任务产生新执行轮次，复验通过后关闭。旧轮次、附件和验收保留。
- 装配验收和实验审核分别记录。最终合格要求装配验收通过，且工单配置要求的实验均有有效通过结果。重新验收或审核时追加记录。
