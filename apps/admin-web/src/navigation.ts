import {
  Box, Collection, DataAnalysis, Folder, Grid, Operation, Setting, ShoppingCart, Van, Stamp,
} from '@element-plus/icons-vue'
import type { Component } from 'vue'

const admin = 'personnel.manage'
const stock = 'warehouse.manage'
const production = 'production.manage'

function page(id: string, label: string, permission = admin) {
  return { id, label, permission, planned: false }
}
function planned(id: string, label: string) {
  return { ...page(id, label), planned: true }
}
function group(label: string, icon: Component, ...pages: ReturnType<typeof page>[]) {
  return pages.map(item => ({ ...item, group: label, icon }))
}

export function navigation(permissions: string[]) {
  const material = page('materials', '物料中心', stock)
  const managesEngineering = permissions.includes('bom.manage')
  return [
    ...group('', Grid, page('workbench', '工作台')),
    ...group('项目管理', Folder, planned('projects', '项目列表'), planned('progress', '项目进度'),
      page('issues', '问题排期', production)),
    ...group('研发管理', Collection, ...managesEngineering ? [material] : [],
      page('bom', 'BOM 管理', 'bom.manage'), planned('compare', 'BOM 版本对比'),
      planned('drawings', '图纸管理'), planned('models', '三维数模库')),
    ...group('采购管理', ShoppingCart, planned('requests', '采购申请'), planned('purchase', '采购订单'),
      planned('sourcing', '采购进度'), planned('outsourcing', '外协加工'), planned('suppliers', '供应商管理')),
    ...group('库房管理', Box, ...managesEngineering ? [] : [material], planned('overview', '库存总览'),
      page('receiving', '到货管理', stock), page('in', '入库管理', stock), page('out', '出库管理', stock),
      page('picking', '领料管理', stock), page('inventory', '库存管理', stock), planned('count', '库存盘点'),
      page('locations', '库位管理', stock), page('history', '出入库流水', stock)),
    ...group('生产管理', Operation, page('routing', '工艺路线', 'routing.manage'),
      page('production', '生产工单', production), planned('readiness', '物料齐套分析'), planned('schedule', '生产排期'),
      page('devices', '设备实例', production), page('trace', '装配追溯', production), planned('reports', '装配报告')),
    ...group('质量管理', Stamp, planned('exceptions', '装配异常'), planned('rework', '返工管理'), planned('testing', '实验检测')),
    ...group('交付与售后', Van, planned('finished', '成品管理'), planned('shipping', '发货管理'),
      planned('archives', '设备档案'), planned('service', '售后维修')),
    ...group('数据分析', DataAnalysis, planned('output', '生产统计'), planned('balance', '库存分析'),
      planned('spend', '采购分析'), planned('cost', '成本分析')),
    ...group('系统管理', Setting, page('personnel', '人员管理'), planned('roles', '角色权限'),
      planned('dictionary', '数据字典'), page('audit', '操作日志', 'audit.read'), planned('settings', '系统设置')),
  ].filter(item => permissions.includes(item.permission))
}
