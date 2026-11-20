import type { AssemblyAllocationInput, AssemblyReceipt, AssemblyScan, AssemblyTask, AssemblyTaskItem } from "@mes/shared-types"
import type { ProductionChange, ProductionConfigProposal, ProductionDevice, ProductionOrder, ProductionOrderCreate, ProductionOrderUpdate, ProductionTask, ProductionUnit } from '@mes/shared-types'
import type { RouteAssetResult, RouteCopy, RouteCreate, RouteIssue, RouteSummary, RouteUpdate, RouteValidation, RouteView } from '@mes/shared-types'
import type { BomMapping, BomNode, BomNodeDetail, BomProduct, BomVersion, WorkbookPreview } from "@mes/shared-types"
import type { AuditEvent, CreateUser, Profile, Role, Team, User, UserSettings } from '@mes/shared-types'

const messages: Record<string, string> = {
  UNAUTHENTICATED: '请登录后再试。',
  RATE_LIMITED: '登录尝试过于频繁，请稍后再试。',
  INVALID_CREDENTIALS: '用户名或密码不正确。',
  FORBIDDEN: '当前账号没有执行此操作的权限。',
  PASSWORD_CHANGE_REQUIRED: '请先修改初始密码。',
  INVALID_CURRENT_PASSWORD: '当前密码不正确。',
  PASSWORD_UNCHANGED: '新密码须与当前密码不同。',
  USERNAME_EXISTS: '该用户名已存在。',
  TEAM_EXISTS: '该班组已存在。',
  TEAM_NOT_FOUND: '所选班组不存在，请刷新后重试。',
  USER_NOT_FOUND: '人员不存在，请刷新后重试。',
  LAST_ADMINISTRATOR: '系统至少保留一位启用的管理员。',
  BOM_MODEL_EXISTS: '该型号编码已存在。',
  BOM_MODEL_NOT_FOUND: '型号不存在，请刷新后重试。',
  BOM_VERSION_EXISTS: '该型号下版本号已存在。',
  BOM_VERSION_NOT_FOUND: 'BOM 版本不存在或当前账号无权访问。',
  BOM_VERSION_IMMUTABLE: '已发布版本已冻结。',
  BOM_VALIDATION_FAILED: '有阻止发布的校验错误，请检查导入报告。',
  BOM_STORAGE_UNAVAILABLE: '对象存储暂时不可用，请稍后重试。',
  ROUTE_NOT_FOUND: '工艺版本不存在或当前账号无权访问。',
  ROUTE_IMMUTABLE: '已发布版本已冻结，请复制为新草稿。',
  ROUTE_STALE_REVISION: '该版本已被更新，请重新读取后再编辑。',
  ROUTE_BOM_INVALID: '请选择该型号下已发布的 BOM 版本。',
  ROUTE_VERSION_EXISTS: '该型号的路线编号和版本组合已存在。',
  ROUTE_ASSET_INVALID: '附件格式不支持或文件已损坏。',
  ROUTE_ASSET_TOO_LARGE: '附件大小不可超过 10 MiB。',
  ROUTE_ASSET_NOT_FOUND: '找不到该附件。',
  ORDER_NOT_FOUND: '没有找到该工单。',
  ORDER_CODE_EXISTS: '工单编号已存在。',
  ORDER_BOM_INVALID: '请选择该型号下已发布的 BOM。',
  ORDER_ROUTE_INVALID: '请选择与该 BOM 匹配的已发布工艺版本。',
  ORDER_INVALID_STATE: '当前状态不允许该操作。',
  ORDER_STALE_REVISION: '工单已更新，请重新打开后操作。',
  ORDER_CLOSE_REASON_REQUIRED: '关闭时需说明原因。',
  ORDER_PENDING_CHANGES: '请先处理尚未审批的设备变更。',
  ORDER_SNAPSHOT_INVALID: '发布的 BOM 或工艺存在无效配置，无法生成快照。',
  ORDER_SNAPSHOT_TOO_LARGE: '本工单预计生成的明细过多，请减少台数或拆分工单。',
  UNIT_NOT_FOUND: '找不到设备或当前账号未获授权。',
  TASK_NOT_FOUND: '该设备下没有对应任务。',
  TASK_ASSIGNEE_INVALID: '请选择具有对应执行角色的启用人员。',
  CONFIG_REQUIRES_PAUSE: '批准数量变更前须先暂停工单。',
  CONFIG_QUANTITY_UNCHANGED: '拟变更数量与当前数量相同。',
  CONFIG_BELOW_ALLOCATION: '生效需求量不能小于已冻结的安装分配量。',
  CONFIG_PENDING_EXISTS: '该设备位置已有待审批变更。',
  CONFIG_STALE_QUANTITY: '该位置的生效数量已更新，请重新核对。',
  ASSEMBLY_INSPECTION_FORBIDDEN: '请由另一位质检员验收，或刷新任务状态。',
  ASSEMBLY_TASK_FORBIDDEN: '该任务未分配给当前人员或执行角色已变更。',
  ASSEMBLY_ORDER_NOT_ACTIVE: '工单当前未处于已下达状态。',
  ASSEMBLY_TASK_STATE: '工序状态已变化，请刷新。',
  ASSEMBLY_DEPENDENCY: '请先完成所有前置工序。',
  ASSEMBLY_OVER_QUANTITY: '本次数量超过工序或设备剩余需求。',
  ASSEMBLY_PART_NOT_ALLOCATED: '此工序没有该位置的安装分配。',
  ASSEMBLY_UNALLOCATED: '设备新增需求尚未分配工序，请联系管理员。',
  ASSEMBLY_QUANTITY_INCOMPLETE: '请完成本工序的安装数量。',
  ASSEMBLY_PHOTOS_REQUIRED: '已保存的照片数量不足。',
  ASSEMBLY_PHOTO_INVALID: '请选择有效的 JPEG、PNG 或 WebP 照片。',
  ASSEMBLY_PHOTO_LIMIT: '每次最多 8 张，每张最大 4 MiB，每道工序最多 64 张。',
  ASSEMBLY_PHOTO_DUPLICATE: '检测到重复照片，请重新拍摄。',
  ASSEMBLY_STORAGE_UNAVAILABLE: '照片存储暂不可用，请先核对提交结果。',
  ASSEMBLY_KEY_CONFLICT: '该提交编号已用于不同内容，请核对提交记录。',
  ASSEMBLY_ALLOCATION_INVALID: '分配量必须为正且不能超过尚未分配的新增需求。',
  ASSEMBLY_NO_OPEN_TASK: '该设备没有可接收新增需求的未完成工序。',
  ASSEMBLY_COMMAND_INVALID: '请核对安装数量、照片或质检意见。',
  VALIDATION_ERROR: '请检查必填项、格式和长度。',
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, detail?: string, public issues: RouteIssue[] = []) {
    super(detail || messages[code] || '操作未完成，请稍后重试。')
  }
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    const multipart = body instanceof FormData
    response = await fetch(`/api/v1${path}`, {
      method,
      headers: multipart ? { 'X-MES-Request': '1' } : { 'Content-Type': 'application/json', 'X-MES-Request': '1' },
      body: multipart ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('无法连接服务器，请检查网络后重试。')
  }
  if (!response.ok) {
    const result = await response.json().catch(() => ({}))
    throw new ApiError(response.status, result.detail?.code ?? 'UNKNOWN', result.detail?.message, result.detail?.issues)
  }
  return response.status === 204 ? undefined as T : response.json()
}

export const api = {
  me: () => request<Profile>('/auth/me'),
  login: (username: string, password: string) => request<Profile>('/auth/login', 'POST', { username, password }),
  logout: () => request<void>('/auth/logout', 'POST'),
  changePassword: (current_password: string, password: string) =>
    request<void>('/auth/change-password', 'POST', { current_password, password }),
  users: (after = 0) => request<User[]>(`/users?after=${after}`),
  createUser: (body: CreateUser) => request<User>('/users', 'POST', body),
  updateUser: (id: number, body: UserSettings) => request<User>(`/users/${id}`, 'PUT', body),
  resetPassword: (id: number, password: string) =>
    request<void>(`/users/${id}/reset-password`, 'POST', { password }),
  roles: () => request<Role[]>('/roles'),
  teams: () => request<Team[]>('/teams'),
  createTeam: (name: string) => request<Team>('/teams', 'POST', { name }),
  audit: (before?: number) => request<AuditEvent[]>(before ? `/audit-logs?before=${before}` : '/audit-logs'),
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : '操作未完成，请稍后重试。'
}

export const bom = {
  models: () => request<BomProduct[]>('/bom/models'),
  createModel: (code: string, name: string) => request<BomProduct>('/bom/models', 'POST', { code, name }),
  versions: (id: number) => request<BomVersion[]>(`/bom/models/${id}/versions`),
  nodes: (id: number) => request<BomNode[]>(`/bom/versions/${id}/nodes`),
  node: (version: number, id: number) => request<BomNodeDetail>(`/bom/versions/${version}/nodes/${id}`),
  publish: (id: number) => request<BomVersion>(`/bom/versions/${id}/publish`, 'POST'),
  discard: (id: number) => request<void>(`/bom/versions/${id}`, 'DELETE'),
  inspect: (file: File, headerRow: number, sheet?: string) => {
    const body = new FormData()
    body.set('file', file)
    body.set('header_row', String(headerRow))
    if (sheet) body.set('sheet', sheet)
    return request<WorkbookPreview>('/bom/workbooks/inspect', 'POST', body)
  },
  importVersion: (file: File, modelId: number, versionCode: string, mapping: BomMapping) => {
    const body = new FormData()
    body.set('file', file)
    body.set('model_id', String(modelId))
    body.set('version_code', versionCode)
    body.set('configuration', JSON.stringify(mapping))
    return request<BomVersion>('/bom/versions/import', 'POST', body)
  },
}

const routePath = '/routing/routes'
export const routing = {
  list: () => request<RouteSummary[]>(routePath),
  create: (body: RouteCreate) => request<RouteView>(routePath, 'POST', body),
  get: (id: number) => request<RouteView>(`${routePath}/${id}`),
  update: (id: number, body: RouteUpdate) => request<RouteView>(`${routePath}/${id}`, 'PUT', body),
  copy: (id: number, body: RouteCopy) => request<RouteView>(`${routePath}/${id}/copy`, 'POST', body),
  validate: (id: number) => request<RouteValidation>(`${routePath}/${id}/validation`),
  publish: (id: number, revision: number) => request<RouteView>(`${routePath}/${id}/publish`, 'POST', { revision }),
  upload: (id: number, file: File, revision: number) => {
    const body = new FormData()
    body.set('file', file)
    body.set('revision', String(revision))
    return request<RouteAssetResult>(`${routePath}/${id}/assets`, 'POST', body)
  },
}

const ordersPath = '/production/orders'
const unitsPath = '/production/units'
export const production = {
  orders: (after = 0) => request<ProductionOrder[]>(`${ordersPath}?after=${after}`),
  order: (id: number) => request<ProductionOrder>(`${ordersPath}/${id}`),
  create: (body: ProductionOrderCreate) => request<ProductionOrder>(ordersPath, 'POST', body),
  update: (id: number, body: ProductionOrderUpdate) => request<ProductionOrder>(`${ordersPath}/${id}`, 'PUT', body),
  transition: (id: number, action: 'issue' | 'pause' | 'resume' | 'close', revision: number, reason?: string) =>
    request<ProductionOrder>(`${ordersPath}/${id}/${action}`, 'POST', { revision, reason }),
  units: (id: number) => request<ProductionUnit[]>(`${ordersPath}/${id}/units`),
  device: (id: number) => request<ProductionDevice>(`${unitsPath}/${id}`),
  assign: (unit: number, task: number, user_id: number | null) =>
    request<ProductionTask>(`${unitsPath}/${unit}/tasks/${task}/assignment`, 'PUT', { user_id }),
  propose: (id: number, body: ProductionConfigProposal) =>
    request<ProductionChange>(`${unitsPath}/${id}/changes`, 'POST', body),
  review: (unit: number, id: number, decision: 'approve' | 'reject', note: string) =>
    request<ProductionChange>(`${unitsPath}/${unit}/changes/${id}/review`, 'POST', { decision, note }),
}

const assemblyDevice = (unit: number) => `/assembly/devices/${unit}`
const assemblyTask = (unit: number, task: number) => `${assemblyDevice(unit)}/tasks/${task}`

export const assembly = {
  mine: (after = 0) => request<AssemblyTaskItem[]>(`/assembly/my-tasks?after=${after}`),
  resolve: (identifier: string) => request<AssemblyScan>(`/assembly/devices/resolve?identifier=${encodeURIComponent(identifier)}`),
  task: (unit: number, task: number) => request<AssemblyTask>(assemblyTask(unit, task)),
  allocate: (unit: number, body: AssemblyAllocationInput) =>
    request<{ id: number }>(`${assemblyDevice(unit)}/allocations`, 'POST', body),
  receipt: (unit: number, task: number, key: string) =>
    request<AssemblyReceipt>(`${assemblyTask(unit, task)}/commands/${key}`),
  submit(unit: number, task: number, body: FormData, onProgress: (percent: number) => void) {
    return new Promise<AssemblyReceipt>((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `/api/v1${assemblyTask(unit, task)}/commands`)
      xhr.setRequestHeader('X-MES-Request', '1')
      xhr.responseType = 'json'
      xhr.timeout = 120_000
      xhr.upload.onprogress = event => {
        if (event.lengthComputable) onProgress(Math.round(event.loaded * 100 / event.total))
      }
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300 && xhr.response?.request_key) resolve(xhr.response)
        else reject(new ApiError(xhr.status, xhr.response?.detail?.code ?? 'UNKNOWN'))
      }
      xhr.onerror = xhr.ontimeout = () => reject(new Error('连接中断或超时，正在核对服务器提交结果。'))
      xhr.send(body)
    })
  },
}
