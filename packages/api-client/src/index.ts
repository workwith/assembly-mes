import type { CatalogEntry, CatalogInput, InventoryCommand, InventoryDocument } from '@mes/shared-types'
import type { PickLine, PickOptions } from '@mes/shared-types'
import type { WarehouseArrival, WarehouseArrivalInput, WarehouseArrivalPage, WarehouseCategory, WarehouseStock, WarehouseStockInput, WarehouseStockDetail, WarehouseStockPage } from '@mes/shared-types'
import type { AssemblyAllocationInput, AssemblyReceipt, AssemblyScan, AssemblyTask, AssemblyTaskItem, WorkOrderRevisionPreview } from "@mes/shared-types"
import type { ProductionOverview, ProductionOrderOption, WorkOrderIssue, WorkOrderIssueCreate, WorkOrderIssueUpdate, ProductionChange, ProductionConfigProposal, ProductionDevice, ProductionOrder, ProductionOrderCreate, ProductionOrderUpdate, ProductionUnit } from '@mes/shared-types'
import type { RouteAssetResult, RouteCopy, RouteCreate, RouteIssue, RouteSummary, RouteUpdate, RouteValidation, RouteView } from '@mes/shared-types'
import type { BomMapping, BomNode, BomNodeDetail, BomProduct, BomVersion, WorkbookPreview } from "@mes/shared-types"
import type { AuditEvent, CreateUser, Profile, Role, Team, User, UserSettings } from '@mes/shared-types'

const messages: Record<string, string> = {
  PICK_CONFLICT: '领料状态或数量已变化，请刷新清单核对。',
  PICK_PARTNER: '请选择另一位在岗的装配员或库房人员。',
  UNAUTHENTICATED: '请登录后再试。',
  AUDIT_INVALID_DATES: '结束日期不能早于开始日期。',
  WORK_ORDER_ISSUE_NOT_FOUND: '找不到该问题，请刷新。',
  WORK_ORDER_ISSUE_STALE: '该问题已更新，请关闭后重新打开。',
  RATE_LIMITED: '登录尝试过于频繁，请稍后再试。',
  INVALID_CREDENTIALS: '用户名或密码不正确。',
  FORBIDDEN: '当前账号没有执行此操作的权限。',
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
  ROUTE_REVISION_REQUIRES_PUBLISHED: '请选择已经发布的工艺版本。',
  ROUTE_APPLY_REQUIRES_PAUSE: '请先暂停生产工单。',
  ROUTE_APPLY_WRONG_VERSION: '请选择同一工艺路线的其他已发布版本。',
  ROUTE_APPLY_NO_CHANGES: '所选版本没有可应用到未开始工序的变动。',
  ROUTE_APPLY_STALE_PREVIEW: '工单在预览后已变化，请重新预览。',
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
  ORDER_DELETE_DRAFT_ONLY: '只能删除未下达的草稿工单。',
  ORDER_DELETE_HAS_ISSUES: '此工单有关联问题，请先将问题改关联到其他工单。',
  ORDER_STALE_REVISION: '工单已更新，请重新打开后操作。',
  ORDER_CLOSE_REASON_REQUIRED: '关闭时需说明原因。',
  ORDER_PENDING_CHANGES: '请先处理尚未审批的设备变更。',
  ORDER_SNAPSHOT_INVALID: '发布的 BOM 或工艺存在无效配置，无法生成快照。',
  ORDER_SNAPSHOT_TOO_LARGE: '本工单预计生成的明细过多，请减少台数或拆分工单。',
  UNIT_NOT_FOUND: '找不到设备，请核对序列号或二维码。',
  TASK_NOT_FOUND: '该设备下没有对应任务。',
  CONFIG_REQUIRES_PAUSE: '批准数量变更前须先暂停工单。',
  CONFIG_QUANTITY_UNCHANGED: '拟变更数量与当前数量相同。',
  CONFIG_BELOW_ALLOCATION: '生效需求量不能小于已冻结的安装分配量。',
  CONFIG_PENDING_EXISTS: '该设备位置已有待审批变更。',
  CONFIG_STALE_QUANTITY: '该位置的生效数量已更新，请重新核对。',
  ASSEMBLY_TASK_FORBIDDEN: '请使用启用的装配员账号执行工序。',
  ASSEMBLY_ORDER_NOT_ACTIVE: '工单当前未处于已下达状态。',
  ASSEMBLY_TASK_STATE: '工序状态已变化，请刷新。',
  ASSEMBLY_DEPENDENCY: '请先完成所有前置工序。',
  ASSEMBLY_OVER_QUANTITY: '本次数量超过工序或设备剩余需求。',
  ASSEMBLY_PART_NOT_ALLOCATED: '此工序没有该位置的安装分配。',
  ASSEMBLY_UNALLOCATED: '设备新增需求尚未分配工序，请联系管理员。',
  ASSEMBLY_QUANTITY_INCOMPLETE: '请完成本工序的安装数量。',
  ASSEMBLY_PHOTOS_REQUIRED: '已保存的照片数量不足。',
  ASSEMBLY_PART_PHOTOS_REQUIRED: '请补拍必拍零件的安装完成照片。',
  ASSEMBLY_PART_NOT_INSTALLED: '请先确认安装，再单独保存此零件的照片。',
  ASSEMBLY_PHOTO_INVALID: '请选择有效的 JPEG、PNG 或 WebP 照片。',
  ASSEMBLY_PHOTO_LIMIT: '每次最多 8 张，每张最大 4 MiB。每个安装位置及工序整体各最多 64 张。',
  ASSEMBLY_PHOTO_DUPLICATE: '检测到重复照片，请重新拍摄。',
  ASSEMBLY_PHOTO_CHANGED: '这张照片已被撤下或更换，请查看最新照片。',
  ASSEMBLY_STORAGE_UNAVAILABLE: '照片存储暂不可用，请先核对提交结果。',
  ASSEMBLY_KEY_CONFLICT: '该提交编号已用于不同内容，请核对提交记录。',
  ASSEMBLY_ALLOCATION_INVALID: '分配量必须为正且不能超过尚未分配的新增需求。',
  ASSEMBLY_NO_OPEN_TASK: '该设备没有可接收新增需求的未完成工序。',
  ASSEMBLY_COMMAND_INVALID: '请核对安装数量和照片。',
  MATERIAL_EXISTS: '编码或关联的 BOM 物料已建档，请搜索已有档案。',
  MATERIAL_SOURCE: '请核对已发布 BOM 的物料及单位。',
  LOCATION_MISMATCH: '请核对名称、规格和单位。有余额的原备件只能关联按件计量的档案。',
  LOCATION_REQUIRED: '请填写货架。',
  STOCK_MANAGED: '已关联物料的数量通过出入库单调整，请在物料中心管理库位。',
  STOCK_INSUFFICIENT: '可用库存不足，整单未过账，请核对数量。',
  STOCK_OVERFLOW: '入库后库存超出 12 位整数上限。',
  DUPLICATE_STOCK: '请合并同一物料在相同库位的数量。',
  WAREHOUSE_CATEGORY_EXISTS: '已有同名分类，请选择现有分类。',
  WAREHOUSE_CATEGORY_NOT_FOUND: '找不到该分类，请刷新后重试。',
  WAREHOUSE_SPARE_NOT_FOUND: '找不到该备件，请刷新后重试。',
  WAREHOUSE_SPARE_STALE: '该库存已被更新，请重新打开后再编辑。',
  WAREHOUSE_EMPTY: '请填写任意一项或上传备件照片。',
  WAREHOUSE_SPARE_EXISTS: '该库位已登记同名、同规格备件，请编辑已有记录。',
  WAREHOUSE_PHOTO_COUNT: "到货照片最多 6 张。",
  WAREHOUSE_REQUEST_CHANGED: "该编号已提交不同内容，请先核对原记录。",
  WAREHOUSE_PHOTO_LIMIT: '照片不能超过 4 MiB。',
  WAREHOUSE_PHOTO_INVALID: '请选择有效的 JPEG、PNG 或 WebP 照片。',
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
  audit: (before?: number, dates?: { from?: string, to?: string }) => {
    const query = new URLSearchParams()
    if (before) query.set('before', String(before))
    if (dates?.from) query.set('from_date', dates.from)
    if (dates?.to) query.set('to_date', dates.to)
    return request<AuditEvent[]>(`/audit-logs?${query}`)
  },
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : '操作未完成，请稍后重试。'
}

export const bom = {
  models: () => request<BomProduct[]>('/bom/models'),
  createModel: (code: string, name: string) => request<BomProduct>('/bom/models', 'POST', { code, name }),
  versions: (id: number) => request<BomVersion[]>(`/bom/models/${id}/versions`),
  nodes: (id: number) => request<BomNode[]>(`/bom/versions/${id}/nodes`),
  nodeMedia: (version: number, id: number) => request<BomNodeDetail['media']>(`/bom/versions/${version}/nodes/${id}/media`),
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
  deleteDraft: (id: number, revision: number) => request<void>(`${routePath}/${id}?revision=${revision}`, 'DELETE'),
  revise: (id: number) => request<RouteView>(`${routePath}/${id}/revise`, 'POST'),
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
  overview: () => request<ProductionOverview>('/production/overview'),
  issueOrders: (query = '') =>
    request<ProductionOrderOption[]>(`/production/issues/order-options?query=${encodeURIComponent(query)}`),
  issues: (offset = 0, status?: WorkOrderIssue['status'] | 'overdue') =>
    request<WorkOrderIssue[]>(`/production/issues?offset=${offset}${status ? '&status=' + status : ''}`),
  createIssue: (body: WorkOrderIssueCreate) => request<WorkOrderIssue>('/production/issues', 'POST', body),
  updateIssue: (id: number, body: WorkOrderIssueUpdate) =>
    request<WorkOrderIssue>(`/production/issues/${id}`, 'PUT', body),
  orders: (after = 0) => request<ProductionOrder[]>(`${ordersPath}?after=${after}`),
  order: (id: number) => request<ProductionOrder>(`${ordersPath}/${id}`),
  create: (body: ProductionOrderCreate) => request<ProductionOrder>(ordersPath, 'POST', body),
  update: (id: number, body: ProductionOrderUpdate) => request<ProductionOrder>(`${ordersPath}/${id}`, 'PUT', body),
  deleteDraft: (id: number, revision: number) => request<void>(`${ordersPath}/${id}?revision=${revision}`, 'DELETE'),
  transition: (id: number, action: 'issue' | 'pause' | 'resume' | 'close', revision: number, reason?: string) =>
    request<ProductionOrder>(`${ordersPath}/${id}/${action}`, 'POST', { revision, reason }),
  previewRouteRevision: (id: number, route_id: number) =>
    request<WorkOrderRevisionPreview>(`${ordersPath}/${id}/route-revision/preview`, 'POST', { route_id }),
  applyRouteRevision: (id: number, route_id: number, token: string, reason: string) =>
    request<WorkOrderRevisionPreview>(`${ordersPath}/${id}/route-revision/apply`, 'POST', { route_id, token, reason }),
  units: (id: number) => request<ProductionUnit[]>(`${ordersPath}/${id}/units`),
  device: (id: number) => request<ProductionDevice>(`${unitsPath}/${id}`),
  propose: (id: number, body: ProductionConfigProposal) =>
    request<ProductionChange>(`${unitsPath}/${id}/changes`, 'POST', body),
  review: (unit: number, id: number, decision: 'approve' | 'reject', note: string) =>
    request<ProductionChange>(`${unitsPath}/${unit}/changes/${id}/review`, 'POST', { decision, note }),
}

const assemblyDevice = (unit: number) => `/assembly/devices/${unit}`
const assemblyTask = (unit: number, task: number) => `${assemblyDevice(unit)}/tasks/${task}`

export const assembly = {
  mine: (after = 0, serial = '') => request<AssemblyTaskItem[]>(`/assembly/my-tasks?after=${after}&serial=${encodeURIComponent(serial)}`),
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
        else reject(new ApiError(xhr.status, xhr.response?.detail?.code ?? 'UNKNOWN', xhr.response?.detail?.message))
      }
      xhr.onerror = xhr.ontimeout = () => reject(new Error('连接中断或超时，正在核对服务器提交结果。'))
      xhr.send(body)
    })
  },
}

export const warehouse = {
  spare: (id: number) => request<WarehouseStockDetail>(`/warehouse/spares/${id}`),
  arrivals: (query: URLSearchParams) => request<WarehouseArrivalPage>(`/warehouse/arrivals?${query}`),
  register: (body: WarehouseArrivalInput, photos: File[]) => {
    const form = new FormData()
    form.set("payload", JSON.stringify(body))
    photos.forEach(photo => form.append("photos", photo))
    return request<WarehouseArrival>("/warehouse/arrivals", "POST", form)
  },
  categories: () => request<WarehouseCategory[]>('/warehouse/categories'),
  createCategory: (name: string) => request<WarehouseCategory>('/warehouse/categories', 'POST', { name }),
  stock: (query: URLSearchParams) => request<WarehouseStockPage>(`/warehouse/spares?${query}`),
  save: (body: WarehouseStockInput, photo?: File, id?: number) => {
    const form = new FormData()
    form.set('payload', JSON.stringify(body))
    if (photo) form.set('photo', photo)
    return request<WarehouseStock>(id === undefined ? '/warehouse/spares' : `/warehouse/spares/${id}`,
      id === undefined ? 'POST' : 'PUT', form)
  },
}

export function stockName(row: WarehouseStock) {
  return row.name || `未命名备件 #${row.id}`
}

export function stockLocation(row: Pick<WarehouseStock, 'rack' | 'level' | 'slot'>) {
  return [row.rack && row.rack + ' 架', row.level && row.level + ' 层', row.slot && row.slot + ' 号']
    .filter(Boolean).join(' / ') || '未设置库位'
}

export function stockQuantity(input: string) {
  const text = input.trim() || '0'
  if (!/^\d{1,12}(\.\d{1,6})?$/.test(text)) throw new Error('数量须为非负数，最多 12 位整数和 6 位小数。')
  return text
}

export function arrivalQuantity(row: WarehouseArrival) {
  return row.quantity ? [row.quantity.includes('.') ? row.quantity.replace(/\.?0+$/, '') : row.quantity, row.unit].join(' ').trim() : '—'
}

const warehouseTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'medium',
})

export type WarehouseDetails = {
  title: string
  name: string
  photos: string[]
  fields: Record<string, string | number | null>
}

export async function warehouseDetails(row: WarehouseStock | WarehouseArrival): Promise<WarehouseDetails> {
  if ('photo_urls' in row) {
    return {
      title: '到货详情', name: row.name, photos: row.photo_urls,
      fields: {
        登记编号: row.id, 规格型号: row.specification, 到货数量: arrivalQuantity(row), 单位: row.unit,
        供应商: row.supplier, 快递单号: row.tracking_number, 登记人: row.operator_name,
        到货时间: warehouseTime.format(new Date(row.created_at)), 备注: row.note,
      },
    }
  }
  const stock = await warehouse.spare(row.id)
  return {
    title: '备件详情', name: stockName(stock), photos: stock.photo_url ? [stock.photo_url] : [],
    fields: {
      备件编号: stock.id, 分类: stock.category_name || '未分类', 规格型号: stock.specification,
      物料编码: stock.code, 库存数量: stock.quantity, 单位: stock.unit, 货架: stock.rack, 层号: stock.level, 位号: stock.slot,
      登记人: stock.operator_name, 登记时间: stock.created_at ? warehouseTime.format(new Date(stock.created_at)) : null,
      最后更新: warehouseTime.format(new Date(stock.updated_at)),
    },
  }
}

const pickPath = '/warehouse/picking'
export const picking = {
  options: () => request<PickOptions>(pickPath),
  lines: (order: number, unit?: number) =>
    request<PickLine[]>(pickPath + '/orders/' + order + (unit ? '?unit_id=' + unit : '')),
  register: (form: FormData) => request<{ id: number }>(pickPath + '/records', 'POST', form),
}

export function groupPicks(rows: PickLine[]) {
  const groups = new Map<string, PickLine[]>()
  for (const row of rows) {
    const group = groups.get(row.group) ?? []
    group.push(row)
    groups.set(row.group, group)
  }
  return Array.from(groups.values(), lines => {
    function sum(field: 'required' | 'picked' | 'shortage') {
      const scale = Math.max(...lines.map(x => x[field].split('.')[1]?.length ?? 0))
      const total = lines.reduce((n, x) => {
        const [whole, fraction = ''] = x[field].split('.')
        return n + BigInt(whole + fraction.padEnd(scale, '0'))
      }, 0n).toString().padStart(scale + 1, '0')
      return scale ? (total.slice(0, -scale) + '.' + total.slice(-scale)).replace(/\.?0+$/, '') : total
    }
    return { part: lines[0], lines, required: sum('required'), picked: sum('picked'), shortage: sum('shortage') }
  })
}

export const inventory = {
  catalog: (query: string, offset: number) => request<{items: CatalogEntry[]; more: boolean}>(
    '/warehouse/materials?' + new URLSearchParams({ query, offset: String(offset) })),
  source: (query: string) => request<{id:number; name:string; code:string|null; unit:string; specification:string|null}[]>(
    '/warehouse/materials/source?query=' + encodeURIComponent(query)),
  create: (body: CatalogInput) => request<{id: number; code: string}>('/warehouse/materials', 'POST', body),
  location: (id: number, body: { rack:string; level:string; slot:string; stock_id?:number; revision?:number }) =>
    request<WarehouseStock>('/warehouse/materials/' + id + '/locations', 'POST', body),
  post: (body: InventoryCommand) => request<InventoryDocument>('/warehouse/documents', 'POST', body),
  documents: (query: URLSearchParams) => request<{items: InventoryDocument[]; more:boolean}>('/warehouse/documents?' + query),
}
