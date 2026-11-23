export const auditLabels: Record<string, string> = {
  'auth.login': '登录',
  'auth.logout': '退出登录',
  'auth.password_changed': '修改密码',
  'user.bootstrapped': '初始化管理员',
  'user.created': '新增人员',
  'user.updated': '更新人员',
  'user.password_reset': '重置密码',
  'team.created': '新建班组',
  'bom.model_created': '新建产品型号',
  'bom.imported': '导入 BOM 草稿',
  'bom.published': '发布 BOM',
  'bom.draft_discarded': '弃用 BOM 草稿',
  'routing.created': '新建工艺路线',
  'routing.updated': '保存工艺草稿',
  'routing.draft_deleted': '删除工艺草稿',
  'routing.copied': '复制工艺版本',
  'routing.published': '发布工艺版本',
  'routing.asset_uploaded': '上传工艺附件',
  'production.issue_created': '登记工单问题',
  'production.issue_updated': '更新问题排期',
  'production.order_created': '创建生产工单',
  'production.order_updated': '更新生产工单',
  'production.draft_deleted': '删除工单草稿',
  'production.order_issued': '下达生产工单',
  'production.order_paused': '暂停生产工单',
  'production.route_revision_applied': '应用工艺修订',
  'production.order_resumed': '恢复生产工单',
  'production.order_closed': '关闭生产工单',
  'production.task_assigned': '分配设备工序（历史）',
  'production.config_requested': '申请设备配置变更',
  'assembly.install': '确认零件安装',
  'assembly.evidence': '提交工序照片',
  'assembly.finish': '确认工序装配',
  'assembly.inspect': '工序质检通过（历史）',
  'assembly.role_converted': '旧质检角色迁移至装配员',
  'assembly.direct_completion_migrated': '待质检工序迁移',
  'assembly.allocate': '分配设备新增需求',
  'production.config_reviewed': '审批设备配置变更',
}

export const targetLabels: Record<string, string> = {
  user: '人员', team: '班组', product_model: '型号', bom_version: 'BOM 版本', process_route: '工艺版本', work_order: '生产工单', work_order_issue: '问题排期', execution_task: '设备工序', unit_config_change: '设备配置变更',
}

export function displayTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
