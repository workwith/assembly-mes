export const orderLabels = { draft: '草稿', issued: '已下达', paused: '已暂停', closed: '已关闭' } as const
export const orderColors = { draft: 'info', issued: 'success', paused: 'warning', closed: 'info' } as const
export const assemblyLabels = { not_started: '未开始', in_progress: '装配中', completed: '已完成' } as const
export const experimentLabels = { not_run: '未执行', in_progress: '实验中', passed: '合格', failed: '不合格' } as const
export const releaseLabels = { pending: '待放行', released: '已放行', blocked: '禁止放行' } as const
export const taskLabels = { pending: '待执行', in_progress: '执行中', awaiting_inspection: '待质检', completed: '已完成' } as const
export const purposeLabels = { install: '安装', reference: '参考', inspect: '质检' } as const
export const changeLabels = { pending: '待审批', approved: '已批准', rejected: '已驳回' } as const
