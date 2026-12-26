import type { components } from './schema'

type Schemas = components['schemas']
export type Profile = Schemas['Profile']
export type User = Schemas['UserView']
export type UserSettings = Schemas['UserSettings']
export type CreateUser = Schemas['CreateUser']
export type Team = Schemas['TeamView']
export type Role = Schemas['RoleView']
export type AuditEvent = Schemas['AuditView']
export type BomMapping = Omit<Schemas['Mapping'], 'craftsman'> & { craftsman?: boolean }
export type BomProduct = Schemas['ProductView']
export type BomVersion = Schemas['VersionView']
export type BomNode = Schemas['NodeView']
export type BomNodeDetail = Schemas['NodeDetail']
export type WorkbookPreview = Schemas['WorkbookPreview']
export type RouteSummary = Schemas['RouteSummary']
export type RouteView = Schemas['RouteView']
export type RouteCreate = Schemas['RouteCreate']
export type RouteCopy = Schemas['RouteCopy']
export type RouteUpdate = Schemas['RouteUpdate']
export type RouteAsset = Schemas['AssetView']
export type RouteAssetResult = Schemas['AssetResult']
export type RouteOperation = Schemas['Operation-Output']
export type OperationMaterial = Schemas['MaterialLink-Output']
export type OperationMedia = Schemas['MediaLink']
export type RouteValidation = Schemas['RouteValidation']
export type RouteIssue = Schemas['RouteIssue']
export type ProductionOrder = Schemas['OrderView']
export type ProductionOrderCreate = Schemas['OrderCreate']
export type ProductionOrderUpdate = Schemas['OrderUpdate']
export type ProductionUnit = Schemas['UnitView']
export type ProductionDevice = Schemas['AdminDeviceDetail']
export type ProductionTask = Schemas['TaskView']
export type ProductionRequirement = Schemas['RequirementView']
export type ProductionChange = Schemas['ChangeView']
export type ProductionConfigProposal = Schemas['ConfigProposal']

export type AssemblyTask = components['schemas']['AssemblyTaskView']
export type AssemblyTaskItem = components['schemas']['TaskListItem']
export type AssemblyScan = components['schemas']['ScanView']
export type AssemblyPart = components['schemas']['PartView']
export type AssemblyReceipt = components['schemas']['Receipt']
export type AssemblyAllocationInput = components['schemas']['AllocationInput']

export type WorkOrderRevisionPreview = components['schemas']['RouteRevisionPreview']

export type ProductionOverview = components['schemas']['ProductionOverview']
export type WorkOrderIssue = components['schemas']['IssueView']
export type WorkOrderIssueCreate = components['schemas']['IssueCreate']
export type WorkOrderIssueUpdate = components['schemas']['IssueUpdate']
export type ProductionOrderOption = components['schemas']['OrderOption']
export type WarehouseCategory = Schemas['CategoryView']
export type WarehouseStock = Schemas['StockView']
export type WarehouseStockDetail = Schemas['StockDetail']
export type WarehouseStockPage = Schemas['StockPage']
export type WarehouseStockInput = Pick<WarehouseStock, 'category_id' | 'name' | 'specification' | 'rack' | 'level' | 'slot'>
  & { quantity?: number | string, revision?: number, remove_photo?: boolean, adjustment_note?: string }
export type WarehouseArrival = Schemas['ArrivalView']
export type WarehouseArrivalPage = Schemas['ArrivalPage']
export type WarehouseArrivalInput = Omit<WarehouseArrival, 'id' | 'operator_id' | 'operator_name' | 'created_at' | 'photo_urls'>
  & { request_key: string }

export interface PickOptions {
  orders: { id: number; name: string; status: string }[]
  partners: { id: number; name: string }[]
}

export interface PickLine {
  id: number
  device: string
  position: string
  group: string
  code: string | null
  name: string | null
  spec: string | null
  grade: string | null
  config: string
  unit: string
  required: string
  picked: string
  remaining: string
  shortage: string
  option: boolean
  whole: boolean
  image: string | null
  history: { id: number; actor: string; partner: string; time: string; kind: 'pick' | 'short'
    quantity: string; note: string; photo: string | null }[]
}

export type CatalogInput = Required<Schemas['CatalogInput']>
export interface CatalogEntry extends CatalogInput {
  id: number
  total: string
  locations: WarehouseStock[]
}
export interface InventoryCommand {
  request_key: string
  kind: 'in' | 'out'
  reason: string
  reference: string
  note: string
  lines: { stock_id: number; revision: number; quantity: string }[]
}
export interface InventoryDocument {
  id: number
  number: string
  kind: 'in' | 'out' | 'opening' | 'adjust'
  reason: string
  reference: string
  note: string
  operator: string
  time: string
  lines: { stock_id: number; code: string; name: string; specification: string; location: string
    unit: string; delta: string; before: string; balance: string }[]
}
