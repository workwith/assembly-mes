<script setup lang="ts">
import { ArrowLeft, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { bom, errorMessage, production, routing } from '@mes/api-client'
import type {
  BomProduct, BomVersion, ProductionDevice as Device, ProductionOrder, ProductionOrderCreate, ProductionUnit, WorkOrderRevisionPreview, RouteSummary,
} from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import { displayTime } from './AuditEventLabels'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'
import DevicePanel from './ProductionDevice.vue'
import { assemblyLabels, experimentLabels, orderColors, orderLabels, releaseLabels } from './ProductionLabels'
import { useAuth } from './auth'
import './production.css'

type Action = 'issue' | 'pause' | 'resume' | 'close'
const actionLabels: Record<Action, string> = { issue: '下达工单', pause: '暂停工单', resume: '恢复工单', close: '关闭工单' }
const props = defineProps<{ mode: string }>()
const browsing = computed(() => props.mode !== 'production')
const title = computed(() => props.mode === 'trace' ? '装配追溯' : props.mode === 'devices' ? '设备实例' : '生产工单')
const description = computed(() => props.mode === 'trace' ? '选择工单、设备和工序，查看零件安装记录、照片和备注。'
  : browsing.value ? '选择已生成设备的工单，按设备序列号查找任务和进度。' : '查看工单状态、设备进度和工艺版本。')
const auth = useAuth()
const orders = ref<ProductionOrder[]>([])
const current = ref<ProductionOrder>()
const units = ref<ProductionUnit[]>([])
const device = ref<Device>()
const models = ref<BomProduct[]>([])
const routes = ref<RouteSummary[]>([])
const versions = ref<BomVersion[]>([])
const busy = ref(false)
const error = ref('')
const notice = ref('')
const more = ref(false)
const query = ref('')
const status = ref('')
const unitQuery = ref('')
const editor = ref<'create' | 'edit' | null>(null)
const transition = ref<Action | null>(null)
const deleteOpen = ref(false)
const reason = ref('')
const routeRevisionOpen = ref(false)
const revisionTarget = ref<number>()
const revisionReason = ref('')
const revisionPreview = ref<WorkOrderRevisionPreview>()
const revisionTotals = computed(() => (revisionPreview.value?.devices ?? []).reduce((total, unit) => ({
  updated: total.updated + unit.updated.length, added: total.added + unit.added.length,
  retained: total.retained + unit.retained.length,
}), { updated: 0, added: 0, retained: 0 }))
const revisionCandidates = computed(() => routes.value.filter(item => current.value
  && item.status === 'published' && item.id !== current.value.active_route_id
  && item.product_model_id === current.value.product_model_id && item.bom_version_id === current.value.bom_version_id
  && item.code === current.value.route_code))
const form = ref<ProductionOrderCreate>({ code: '', name: '', note: '', planned_count: 1, product_model_id: 0, bom_version_id: 0, route_id: 0 })
const editorOpen = computed({
  get: () => editor.value !== null,
  set: (open: boolean) => { if (!open) editor.value = null },
})
const actionOpen = computed({
  get: () => transition.value !== null,
  set: (open: boolean) => { if (!open) transition.value = null },
})
const matching = computed(() => routes.value.filter(item =>
  item.status === 'published' && item.product_model_id === form.value.product_model_id && item.bom_version_id === form.value.bom_version_id,
))
const filtered = computed(() => {
  const text = query.value.trim().toLowerCase()
  return orders.value.filter(item => (!browsing.value || item.unit_count > 0) && (!status.value || item.status === status.value)
    && [item.code, item.name, item.product_name].some(value => value.toLowerCase().includes(text)))
})
const shownUnits = computed(() => units.value.filter(unit => unit.serial_no.toLowerCase().includes(unitQuery.value.trim().toLowerCase())))
const heading = computed(() => device.value ? '设备任务详情' : current.value ? '生产工单详情' : title.value)

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function queryOrders(after = 0) {
  const rows = await production.orders(after)
  orders.value = after ? [...orders.value, ...rows] : rows
  more.value = rows.length === 100
}
onMounted(() => run(() => queryOrders()))

async function loadVersions() {
  versions.value = form.value.product_model_id
    ? (await bom.versions(form.value.product_model_id)).filter(item => item.status === 'published')
    : []
}

function chooseRoute() {
  form.value.route_id = matching.value[0]?.id ?? 0
}

function chooseProduct() {
  return run(async () => {
    await loadVersions()
    form.value.bom_version_id = versions.value[0]?.id ?? 0
    chooseRoute()
  })
}

function openEditor(mode: 'create' | 'edit') {
  return run(async () => {
    [models.value, routes.value] = await Promise.all([bom.models(), routing.list()])
    const item = mode === 'edit' ? current.value : undefined
    form.value = item ? {
      code: item.code, name: item.name, note: item.note, planned_count: item.planned_count,
      product_model_id: item.product_model_id, bom_version_id: item.bom_version_id, route_id: item.route_id,
    } : { code: '', name: '', note: '', planned_count: 1, product_model_id: models.value[0]?.id ?? 0,
      bom_version_id: 0, route_id: 0 }
    await loadVersions()
    if (!item) {
      form.value.bom_version_id = versions.value[0]?.id ?? 0
      chooseRoute()
    }
    editor.value = mode
  })
}

function merge(item: ProductionOrder) {
  orders.value = orders.value.some(row => row.id === item.id)
    ? orders.value.map(row => row.id === item.id ? item : row)
    : [...orders.value, item]
  current.value = item
}

function save() {
  return run(async () => {
    const { code, ...fields } = form.value
    const result = editor.value === 'edit' && current.value
      ? await production.update(current.value.id, { ...fields, revision: current.value.revision })
      : await production.create({ ...fields, code })
    merge(result)
    units.value = []
    editor.value = null
    notice.value = '工单草稿已保存'
  })
}

function openOrder(id: number) {
  return run(async () => {
    const [item, list] = await Promise.all([production.order(id), production.units(id)])
    merge(item)
    units.value = list
    unitQuery.value = ''
  })
}

function openDevice(id: number) {
  return run(async () => { device.value = await production.device(id) })
}

function refreshDevice() {
  if (device.value) return openDevice(device.value.id)
}

function prepare(action: Action) {
  transition.value = action
  reason.value = ''
  error.value = ''
}

function applyAction() {
  return run(async () => {
    if (!current.value || !transition.value) return
    const action = transition.value
    const result = await production.transition(current.value.id, action, current.value.revision, reason.value.trim() || undefined)
    merge(result)
    transition.value = null
    notice.value = action === 'issue' ? `工单已下达，已生成 ${result.unit_count} 台设备` : actionLabels[action] + '成功'
    units.value = await production.units(result.id)
  })
}
function deleteDraft() {
  return run(async () => {
    const item = current.value
    if (!item || item.status !== 'draft') return
    await production.deleteDraft(item.id, item.revision)
    orders.value = orders.value.filter(row => row.id !== item.id)
    current.value = undefined
    units.value = []
    deleteOpen.value = false
    notice.value = '工单草稿已删除'
  })
}
function openRevision() {
  revisionTarget.value = undefined
  revisionReason.value = ''
  revisionPreview.value = undefined
  return run(async () => {
    routes.value = await routing.list()
    routeRevisionOpen.value = true
  })
}

function previewRevision() {
  const order = current.value
  const target = revisionTarget.value
  revisionPreview.value = undefined
  if (!order || !target) return
  return run(async () => { revisionPreview.value = await production.previewRouteRevision(order.id, target) })
}

function applyRevision() {
  const order = current.value
  const target = revisionTarget.value
  if (!order || !target || !revisionPreview.value || !revisionReason.value.trim()) return
  const token = revisionPreview.value.token
  return run(async () => {
    await production.applyRouteRevision(order.id, target, token, revisionReason.value.trim())
    routeRevisionOpen.value = false
    const [item, list] = await Promise.all([production.order(order.id), production.units(order.id)])
    merge(item)
    units.value = list
    notice.value = '工艺修订已应用，工单保持暂停'
  })
}
</script>

<template>
  <section class="production-page">
    <PageHeading :title="heading" :description="!device && !current ? description : undefined">
      <el-button v-if="device" :icon="ArrowLeft" @click="device = undefined">返回工单</el-button>
      <template v-else-if="current">
        <el-button :icon="ArrowLeft" @click="current = undefined; units = []">返回列表</el-button>
        <el-button :icon="Refresh" :loading="busy" @click="openOrder(current.id)">刷新</el-button>
        <template v-if="current.status === 'draft'">
          <el-button type="danger" plain :disabled="busy" @click="deleteOpen = true; error = ''">删除草稿</el-button>
          <el-button :disabled="busy" @click="openEditor('edit')">编辑工单</el-button>
          <el-button type="primary" :disabled="busy" @click="prepare('issue')">下达工单</el-button>
        </template>
        <el-button v-if="current.status === 'issued'" :disabled="busy" @click="prepare('pause')">暂停工单</el-button>
        <el-button v-if="current.status === 'paused' && auth.profile?.permissions.includes('production.approve')"
          :disabled="busy" @click="openRevision">应用工艺修订</el-button>
        <el-button v-if="current.status === 'paused'" type="primary" :disabled="busy" @click="prepare('resume')">恢复工单</el-button>
        <el-button v-if="current.status === 'issued' || current.status === 'paused'" :disabled="busy" @click="prepare('close')">关闭工单</el-button>
      </template>
      <template v-else>
        <el-button :icon="Refresh" :loading="busy" @click="run(() => queryOrders())">刷新</el-button>
        <el-button v-if="!browsing" type="primary" :icon="Plus" :disabled="busy" @click="openEditor('create')">新建工单</el-button>
      </template>
    </PageHeading>
    <el-alert v-if="error && !editor && !transition && !routeRevisionOpen && !deleteOpen" :title="error" type="error" show-icon :closable="false" role="alert" />
    <el-alert v-if="notice" :title="notice" type="success" show-icon :closable="false" role="status" />

    <DevicePanel v-if="device" :device="device" :can-approve="auth.profile?.permissions.includes('production.approve') ?? false" @updated="refreshDevice" />
    <template v-else-if="current">
      <section class="panel production-context" aria-label="工单信息">
        <div><span class="order-code">{{ current.code }}</span><h2>{{ current.name }}</h2>
          <p>{{ current.product_name }} · BOM {{ current.bom_code }} · 工艺 {{ current.route_code }} {{ current.route_version }}</p>
          <p v-if="current.active_route_id !== current.route_id">已应用修订 {{ current.active_route_version }}</p>
          <p v-if="current.note">{{ current.note }}</p><p v-if="current.close_reason">关闭原因 {{ current.close_reason }}</p>
        </div>
        <el-tag :type="orderColors[current.status]">{{ orderLabels[current.status] }}</el-tag>
      </section>
      <section class="panel production-summary" aria-label="工单总体进度">
        <div><span>已生成设备 / 计划</span><strong>{{ current.unit_count }} / {{ current.planned_count }}</strong></div>
        <div><span>已完成装配</span><strong>{{ current.completed_units }} 台</strong></div>
        <div><span>已完成工序 / 总数</span><strong>{{ current.progress.completed_tasks }} / {{ current.progress.total_tasks }}</strong></div>
        <div><span>总体进度</span><strong>{{ current.progress.percent }}%</strong>
          <progress class="order-progress" :value="current.progress.percent" max="100" aria-label="工单总体进度"></progress>
        </div>
      </section>
      <section class="panel production-section" aria-label="设备实例列表">
        <div class="panel-heading"><h2>设备实例列表</h2><span class="panel-count">{{ units.length }} 台</span></div>
        <PanelState v-if="!units.length" :loading="busy" title="暂无设备实例" description="工单下达后生成每台设备的任务与物料快照。" />
        <template v-else>
          <div class="table-toolbar"><el-input v-model="unitQuery" class="toolbar-search" :prefix-icon="Search" aria-label="搜索设备序列号"
            placeholder="搜索设备序列号" clearable /></div>
          <el-table :data="shownUnits" row-key="id" class="data-table" empty-text="没有匹配的设备">
            <el-table-column prop="serial_no" label="设备序列号" min-width="150" />
            <el-table-column label="工序进度" min-width="120"><template #default="{ row }">{{ row.progress.completed_tasks }} / {{ row.progress.total_tasks }} · {{ row.progress.percent }}%</template></el-table-column>
            <el-table-column label="装配" min-width="110"><template #default="{ row }">{{ assemblyLabels[row.assembly_status as keyof typeof assemblyLabels] }}</template></el-table-column>
            <el-table-column label="实验" min-width="110"><template #default="{ row }">{{ experimentLabels[row.experiment_status as keyof typeof experimentLabels] }}</template></el-table-column>
            <el-table-column label="放行" min-width="110"><template #default="{ row }">{{ releaseLabels[row.release_status as keyof typeof releaseLabels] }}</template></el-table-column>
            <el-table-column label="操作" width="105"><template #default="{ row }"><el-button link type="primary" :disabled="busy" @click="openDevice(row.id)">{{ mode === 'trace' ? '查看追溯' : '查看任务' }}</el-button></template></el-table-column>
          </el-table>
        </template>
      </section>
    </template>
    <section v-else class="panel order-list" aria-label="生产工单列表">
      <div class="table-toolbar">
        <el-input v-model="query" class="toolbar-search" :prefix-icon="Search" aria-label="搜索生产工单" placeholder="搜索工单、名称或型号" clearable />
        <label class="inline-filter">状态 <select v-model="status" aria-label="筛选工单状态">
          <option value="">全部状态</option>
          <option v-for="(label, key) in orderLabels" :key="key" :value="key">{{ label }}</option>
        </select></label>
        <span v-if="orders.length" class="order-list-count">显示 {{ filtered.length }} / 已加载 {{ orders.length }} 张</span>
      </div>
      <PanelState v-if="!filtered.length" :loading="busy" :title="orders.length ? '没有匹配工单' : '暂无生产工单'"
        :description="orders.length && more ? '当前筛选仅应用于已加载的工单。' : undefined" />
      <el-table v-else :data="filtered" row-key="id" class="data-table">
        <el-table-column label="工单" min-width="180"><template #default="{ row }"><strong>{{ row.name }}</strong><small class="production-block order-code">{{ row.code }}</small></template></el-table-column>
        <el-table-column prop="product_name" label="产品型号" min-width="130" />
        <el-table-column label="设备 / 计划" min-width="105"><template #default="{ row }">{{ row.unit_count }} / {{ row.planned_count }}</template></el-table-column>
        <el-table-column label="状态" min-width="100"><template #default="{ row }"><el-tag :type="orderColors[row.status as keyof typeof orderColors]">{{ orderLabels[row.status as keyof typeof orderLabels] }}</el-tag></template></el-table-column>
        <el-table-column label="总体进度" min-width="125"><template #default="{ row }">
          <div class="order-progress-cell"><progress class="order-progress" :value="row.progress.percent" max="100" aria-label="总体进度"></progress>
            <span>{{ row.progress.percent }}%</span></div>
        </template></el-table-column>
        <el-table-column label="创建时间" min-width="165"><template #default="{ row }">{{ displayTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="76" fixed="right"><template #default="{ row }"><el-button link type="primary" :disabled="busy" @click="openOrder(row.id)">{{ browsing ? '选设备' : '打开' }}</el-button></template></el-table-column>
      </el-table>
      <div v-if="more" class="table-footer"><el-button :loading="busy" @click="run(() => queryOrders(orders.at(-1)?.id))">加载更多</el-button></div>
    </section>

    <el-dialog v-model="deleteOpen" title="删除工单草稿" class="compact-dialog"
      :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy">
      <p>删除 {{ current?.code }} · {{ current?.name }}？此操作无法撤销。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" role="alert" />
      <template #footer><div class="form-footer">
        <el-button :disabled="busy" @click="deleteOpen = false">取消</el-button>
        <el-button type="danger" :loading="busy" @click="deleteDraft">确认删除</el-button>
      </div></template>
    </el-dialog>

    <el-dialog v-model="editorOpen" :title="editor === 'edit' ? '编辑生产工单' : '新建生产工单'" class="compact-dialog"
      :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy">
      <form class="edit-form" @submit.prevent="save">
        <label>工单编号<el-input v-model="form.code" maxlength="80" :disabled="editor === 'edit'" required /></label>
        <label>工单名称<el-input v-model="form.name" maxlength="200" required /></label>
        <label>计划台数<input v-model.number="form.planned_count" type="number" min="1" max="100" required></label>
        <label>产品型号<select v-model.number="form.product_model_id" aria-label="产品型号" :disabled="busy" @change="chooseProduct">
          <option v-if="!models.length" :value="0">暂无型号</option>
          <option v-for="item in models" :key="item.id" :value="item.id">{{ item.code }} · {{ item.name }}</option>
        </select></label>
        <label>已发布 BOM<select v-model.number="form.bom_version_id" aria-label="已发布 BOM" :disabled="busy" @change="chooseRoute">
          <option v-if="!versions.length" :value="0">暂无已发布 BOM</option>
          <option v-for="item in versions" :key="item.id" :value="item.id">{{ item.version_code }}</option>
        </select></label>
        <label>匹配工艺路线<select v-model.number="form.route_id" aria-label="匹配工艺路线" :disabled="busy">
          <option v-if="!matching.length" :value="0">暂无匹配的已发布工艺</option>
          <option v-for="item in matching" :key="item.id" :value="item.id">{{ item.code }} {{ item.version_code }} · {{ item.name }}</option>
        </select></label>
        <label>备注<el-input v-model="form.note" type="textarea" :rows="2" maxlength="4000" /></label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <div class="form-footer"><el-button :disabled="busy" @click="editorOpen = false">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="busy" :disabled="!form.route_id">保存工单</el-button></div>
      </form>
    </el-dialog>

    <el-dialog v-model="routeRevisionOpen" title="应用工艺修订" class="compact-dialog"
      :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy">
      <form class="edit-form" @submit.prevent="applyRevision">
        <p>选择已发布修订，预览 {{ current?.code }} 各台设备的工序变动。</p>
        <label>目标工艺版本<select v-model.number="revisionTarget" aria-label="目标工艺版本"
            :disabled="busy" @change="revisionPreview = undefined; error = ''">
          <option :value="undefined" disabled>选择已发布版本</option>
          <option v-for="item in revisionCandidates" :key="item.id" :value="item.id">{{ item.version_code }} · {{ item.name }}</option>
        </select></label>
        <p v-if="!revisionCandidates.length">当前路线暂无其他已发布版本。</p>
        <el-button :disabled="busy || !revisionTarget" @click="previewRevision">预览变动</el-button>
        <template v-if="revisionPreview">
          <p role="status">{{ revisionPreview.from_version }} → {{ revisionPreview.to_version }} ·
            新增 {{ revisionTotals.added }} · 修改 {{ revisionTotals.updated }} · 保留 {{ revisionTotals.retained }}</p>
          <div class="production-revision-details">
            <details v-for="unit in revisionPreview.devices" :key="unit.serial_no">
              <summary>{{ unit.serial_no }} · 新增 {{ unit.added.length }} · 修改 {{ unit.updated.length }} · 保留 {{ unit.retained.length }}</summary>
              <ul>
                <li v-for="op in unit.added" :key="'add:' + op.code">新增 {{ op.code }} · {{ op.name }}</li>
                <li v-for="op in unit.updated" :key="'update:' + op.code">修改 {{ op.code }} · {{ op.prior_name }}<span v-if="op.name !== op.prior_name"> → {{ op.name }}</span></li>
                <li v-for="op in unit.retained" :key="'keep:' + op.code">保留 {{ op.code }} · {{ op.name }}</li>
              </ul>
            </details>
          </div>
          <label>应用原因<el-input v-model="revisionReason" type="textarea" maxlength="2000" required /></label>
        </template>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <div class="form-footer"><el-button :disabled="busy" @click="routeRevisionOpen = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="busy"
            :disabled="!revisionPreview || !revisionReason.trim()">确认应用</el-button></div>
      </form>
    </el-dialog>

    <el-dialog v-model="actionOpen" :title="transition ? actionLabels[transition] : ''" class="compact-dialog"
      :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy">
      <form class="edit-form" @submit.prevent="applyAction">
        <p v-if="transition === 'issue'">将为 {{ current?.planned_count }} 台设备生成独立序列号、任务和物料快照。</p>
        <p v-else-if="transition === 'close'">关闭后停止工单安排，设备的装配、实验和放行状态继续独立记录。</p>
        <label v-if="transition !== 'issue'">{{ transition === 'close' ? '关闭原因' : '操作说明' }}
          <el-input v-model="reason" type="textarea" maxlength="2000" :required="transition === 'close'" />
        </label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <div class="form-footer"><el-button :disabled="busy" @click="actionOpen = false">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="busy">{{ transition === 'issue' ? '确认下达' : '确认操作' }}</el-button></div>
      </form>
    </el-dialog>
  </section>
</template>
