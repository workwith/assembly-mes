<script setup lang="ts">
import { ArrowLeft, Check, CopyDocument, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { ApiError, bom, errorMessage, routing } from '@mes/api-client'
import type {
  BomNode, BomProduct, BomVersion, RouteAsset, RouteIssue, RouteOperation, RouteSummary, RouteValidation, RouteView,
} from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import { displayTime } from './AuditEventLabels'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'
import RouteOperationEditor from './RouteOperationEditor.vue'
import RoutePartPicker from './RoutePartPicker.vue'
import './routing.css'

const routes = ref<RouteSummary[]>([])
const models = ref<BomProduct[]>([])
const route = ref<RouteView | null>(null)
const nodes = ref<BomNode[]>([])
const bomLabel = ref('')
const activeKey = ref('')
const query = ref('')
const statusFilter = ref('')
const modelFilter = ref('')
const loading = ref(false)
const error = ref('')
const banner = ref('')
const report = ref<RouteValidation | null>(null)
const validationOpen = ref(false)
const publishOpen = ref(false)
const createOpen = ref(false)
const copyOpen = ref(false)
const deleteOpen = ref(false)
const leaveOpen = ref(false)
const pickerMode = ref<'material' | 'media' | null>(null)
const removeOpen = ref(false)
const addOpen = ref(false)
const newOperationName = ref('')
const product = ref<number>()
const bomId = ref<number>()
const draftBoms = ref<BomVersion[]>([])
const routeCode = ref('')
const routeVersion = ref('')
const routeName = ref('')
const copyVersion = ref('')
const copyCode = ref('')
const baseline = ref('')

const readOnly = computed(() => route.value?.status === 'published')
const pickerOpen = computed({
  get: () => pickerMode.value != null,
  set: (value: boolean) => { if (!value) pickerMode.value = null },
})
const operations = computed(() => [...(route.value?.operations ?? [])].sort((left, right) =>
  left.sequence - right.sequence || left.code.localeCompare(right.code),
))
const active = computed(() => route.value?.operations.find(item => item.key === activeKey.value))
const payload = computed(() => route.value ? {
  name: route.value.name, description: route.value.description, operations: route.value.operations,
} : null)
const dirty = computed(() => route.value?.status === 'draft' && JSON.stringify(payload.value) !== baseline.value)
const modelById = computed(() => new Map(models.value.map(item => [item.id, item])))
const filtered = computed(() => routes.value.filter(item => {
  const text = query.value.trim().toLowerCase()
  const model = modelById.value.get(item.product_model_id)
  return (!statusFilter.value || item.status === statusFilter.value)
    && (!modelFilter.value || item.product_model_id === Number(modelFilter.value))
    && [item.code, item.version_code, item.name, model?.name ?? '', model?.code ?? '']
      .some(field => field.toLowerCase().includes(text))
}))

function merge(item: RouteSummary) {
  routes.value = routes.value.some(row => row.id === item.id)
    ? routes.value.map(row => row.id === item.id ? item : row)
    : [item, ...routes.value]
}

function apply(result: RouteView) {
  for (const operation of result.operations) {
    operation.materials ??= []
    operation.depends_on ??= []
    operation.media ??= []
  }
  route.value = result
  if (!result.operations.some(item => item.key === activeKey.value)) {
    activeKey.value = operations.value[0]?.key ?? ''
  }
  baseline.value = JSON.stringify(payload.value)
  merge(result)
}

async function run(action: () => Promise<void>) {
  if (loading.value) return
  error.value = ''
  banner.value = ''
  loading.value = true
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
    if (cause instanceof ApiError && cause.issues.length) {
      report.value = { errors: cause.issues, warnings: [] }
      publishOpen.value = false
      validationOpen.value = true
    }
  } finally {
    loading.value = false
  }
}

function loadList() {
  return run(async () => {
    [routes.value, models.value] = await Promise.all([routing.list(), bom.models()])
  })
}
onMounted(loadList)

async function openRoute(id: number) {
  const result = await routing.get(id)
  const [items, versions] = await Promise.all([bom.nodes(result.bom_version_id), bom.versions(result.product_model_id)])
  nodes.value = items
  bomLabel.value = versions.find(item => item.id === result.bom_version_id)?.version_code ?? String(result.bom_version_id)
  report.value = null
  apply(result)
}

function goList() {
  if (dirty.value) leaveOpen.value = true
  else closeRoute()
}

function closeRoute() {
  route.value = null
  activeKey.value = ''
  leaveOpen.value = false
  error.value = ''
  banner.value = ''
}

function deleteDraft() {
  return run(async () => {
    const item = route.value
    if (!item || item.status !== 'draft') return
    await routing.deleteDraft(item.id, item.revision)
    routes.value = routes.value.filter(row => row.id !== item.id)
    deleteOpen.value = false
    closeRoute()
    banner.value = '工艺草稿已删除'
  })
}

async function selectProduct() {
  draftBoms.value = []
  bomId.value = undefined
  if (!product.value) return
  draftBoms.value = (await bom.versions(product.value)).filter(item => item.status === 'published')
  bomId.value = draftBoms.value[0]?.id
}

function create() {
  routeCode.value = ''
  routeVersion.value = 'V1'
  routeName.value = ''
  product.value = models.value[0]?.id
  createOpen.value = true
  return run(selectProduct)
}

function createDraft() {
  return run(async () => {
    if (product.value == null || bomId.value == null) return
    const result = await routing.create({ product_model_id: product.value, bom_version_id: bomId.value,
      code: routeCode.value, version_code: routeVersion.value, name: routeName.value, description: '' })
    merge(result)
    createOpen.value = false
    await openRoute(result.id)
    banner.value = '草稿已创建'
  })
}

function showCopy() {
  if (!route.value) return
  copyCode.value = route.value.code
  copyVersion.value = ''
  copyOpen.value = true
}

function copyDraft() {
  return run(async () => {
    if (!route.value) return
    const result = await routing.copy(route.value.id, { code: copyCode.value, version_code: copyVersion.value })
    merge(result)
    copyOpen.value = false
    await openRoute(result.id)
    banner.value = '已复制为新草稿'
  })
}

function revise() {
  return run(async () => {
    if (!route.value) return
    apply(await routing.revise(route.value.id))
    report.value = null
    banner.value = '修订草稿已打开'
  })
}

function nameOperation() {
  newOperationName.value = ''
  addOpen.value = true
}

function newKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

function addOperation() {
  const current = route.value
  const name = newOperationName.value.trim()
  if (!current || !name || readOnly.value || current.operations.length >= 200) return
  const sequence = Math.min(100000, (operations.value.at(-1)?.sequence ?? 0) + 10)
  let codeNumber = sequence
  while (current.operations.some(item => item.code.toUpperCase() === `OP-${String(codeNumber).padStart(3, '0')}`)) codeNumber += 1
  const item: RouteOperation = {
    key: newKey(), code: `OP-${String(codeNumber).padStart(3, '0')}`, name, description: '',
    workstation: '', role_code: 'assembler', instruction: '', sequence,
    quantity_confirmation: false, photo_required: false, min_photos: 0, inspection_required: false,
    materials: [], depends_on: [], media: [],
  }
  current.operations.push(item)
  activeKey.value = item.key
  addOpen.value = false
}

function removeOperation() {
  const current = route.value
  if (!current || !active.value) return
  const key = active.value.key
  current.operations = current.operations.filter(item => item.key !== key)
  for (const item of current.operations) item.depends_on = item.depends_on?.filter(existing => existing !== key)
  activeKey.value = operations.value[0]?.key ?? ''
  removeOpen.value = false
}

function linkNodes(selected: BomNode[]) {
  const materials = active.value?.materials
  if (!materials || !route.value) return
  const linked = new Set(materials.map(item => item.bom_item_id))
  const additions = selected.filter(node => !linked.has(node.id))
  if (materials.length + additions.length > 500) {
    error.value = '一道工序最多关联 500 个位置，请减少本次选择。'
    return
  }
  const previouslyAllocated = new Set(route.value.operations
    .flatMap(op => (op.materials ?? []).filter(item => item.purpose === 'install').map(item => item.bom_item_id)))
  materials.push(...additions.map(node => ({
    bom_item_id: node.id, purpose: 'install' as const,
    quantity: previouslyAllocated.has(node.id) ? null : node.unit_quantity,
    critical: false,
    photo_required: false,
    instruction: '',
  })))
  pickerMode.value = null
  error.value = ''
  if (additions.some(node => previouslyAllocated.has(node.id))) {
    banner.value = '请为其他工序已分配的零件填写本工序安装量。'
  }
}

function linkAsset(asset: RouteAsset) {
  if (!route.value || !active.value?.media) return
  if (!route.value.assets.some(item => item.source === asset.source && item.id === asset.id)) route.value.assets.push(asset)
  if (!active.value.media.some(item => item.source === asset.source && item.id === asset.id)) {
    active.value.media.push({ source: asset.source, id: asset.id })
  }
  pickerMode.value = null
}

function upload(file: File) {
  return run(async () => {
    if (!route.value) return
    if (file.size > 10 * 1024 * 1024) throw new Error('附件大小不可超过 10 MiB。')
    const result = await routing.upload(route.value.id, file, route.value.revision)
    route.value.revision = result.revision
    linkAsset(result.asset)
  })
}

function save() {
  return run(async () => {
    if (!route.value || !payload.value) return
    for (const op of payload.value.operations) {
      if (!op.code.trim() || !op.name.trim() || !Number.isInteger(op.sequence) || op.sequence < 1 || op.sequence > 100000) {
        throw new Error('请为每道工序填写有效的编号、名称和排序。')
      }
      if (op.materials?.some(link => link.purpose === 'install' && !link.quantity)) {
        throw new Error(`工序 ${op.code} 还有安装位置未填写分配量。`)
      }
    }
    const result = await routing.update(route.value.id, { ...payload.value, revision: route.value.revision })
    apply(result)
    report.value = null
    banner.value = '草稿已保存'
  })
}

function check(forPublish = false) {
  return run(async () => {
    if (!route.value || dirty.value) return
    report.value = await routing.validate(route.value.id)
    if (forPublish && !report.value.errors.length) publishOpen.value = true
    else validationOpen.value = true
  })
}

function publish() {
  return run(async () => {
    if (!route.value) return
    apply(await routing.publish(route.value.id, route.value.revision))
    publishOpen.value = false
    banner.value = '工艺版本已发布'
  })
}

function issueTitle(issue: RouteIssue) {
  return issue.operation ? `${issue.operation} · ${issue.message}` : issue.message
}
</script>

<template>
  <section class="routing-page">
    <PageHeading title="工艺路线" description="按产品型号编排工序、装配规则、安装位置和前置关系。">
      <template v-if="route">
        <el-button :icon="ArrowLeft" :disabled="loading" @click="goList">返回列表</el-button>
        <el-button :icon="CopyDocument" :disabled="loading || dirty" @click="showCopy">复制版本</el-button>
        <el-button v-if="readOnly" type="primary" :disabled="loading" @click="revise">修订工艺</el-button>
        <template v-if="!readOnly">
          <el-button type="danger" plain :disabled="loading" @click="deleteOpen = true; error = ''">删除草稿</el-button>
          <el-button :disabled="loading || dirty" @click="check()">校验路线</el-button>
          <el-button type="primary" plain :icon="Check" :loading="loading && dirty" :disabled="!dirty" @click="save">保存草稿</el-button>
          <el-button type="primary" :disabled="loading || dirty" @click="check(true)">发布工艺版本</el-button>
        </template>
      </template>
      <template v-else>
        <el-button :icon="Refresh" :loading="loading" @click="loadList">刷新</el-button>
        <el-button type="primary" :icon="Plus" :disabled="loading || !models.length" @click="create">新建工艺路线</el-button>
      </template>
    </PageHeading>
    <el-alert v-if="error && !createOpen && !copyOpen && !validationOpen && !publishOpen && !deleteOpen"
      :title="error" type="error" show-icon :closable="false" role="alert" />
    <el-alert v-if="banner" :title="banner" type="success" show-icon :closable="false" role="status" />

    <section v-if="!route" class="panel" aria-label="工艺路线列表">
      <div class="table-toolbar">
        <el-input v-model="query" class="toolbar-search" :prefix-icon="Search" aria-label="搜索工艺路线"
          placeholder="搜索路线、版本或型号" clearable />
        <label class="inline-filter">型号 <select v-model="modelFilter" aria-label="筛选路线型号">
          <option value="">全部型号</option><option v-for="item in models" :key="item.id" :value="String(item.id)">{{ item.code }} · {{ item.name }}</option>
        </select></label>
        <label class="inline-filter">状态 <select v-model="statusFilter" aria-label="筛选路线状态">
          <option value="">全部状态</option><option value="draft">草稿</option><option value="published">已发布</option>
        </select></label>
      </div>
      <PanelState v-if="!filtered.length" :loading="loading"
        :title="routes.length ? '没有匹配的版本' : '暂无工艺路线'"
        description="选择已有已发布 BOM 的产品型号，创建工艺路线。" />
      <el-table v-else :data="filtered" row-key="id" class="data-table">
        <el-table-column label="路线" min-width="205">
          <template #default="{ row }"><strong>{{ row.name }}</strong><small class="route-block">{{ row.code }}</small></template>
        </el-table-column>
        <el-table-column label="产品型号" min-width="155">
          <template #default="{ row }">{{ modelById.get(row.product_model_id)?.name ?? row.product_model_id }}</template>
        </el-table-column>
        <el-table-column label="版本" prop="version_code" min-width="90" />
        <el-table-column label="状态" min-width="95">
          <template #default="{ row }"><el-tag :type="row.status === 'published' ? 'success' : 'warning'">{{ row.status === 'published' ? '已发布' : '草稿' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="时间" min-width="168">
          <template #default="{ row }">{{ displayTime(row.published_at ?? row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="86">
          <template #default="{ row }"><el-button link type="primary" :disabled="loading" @click="run(() => openRoute(row.id))">打开</el-button></template>
        </el-table-column>
      </el-table>
    </section>

    <template v-else>
      <section class="panel route-context" aria-label="当前工艺版本">
        <div><h2>{{ route.name }}</h2>
          <p>{{ route.code }} · {{ route.version_code }} · {{ modelById.get(route.product_model_id)?.code }} · BOM {{ bomLabel }}</p>
        </div>
        <div class="actions">
          <el-tag :type="readOnly ? 'success' : 'warning'">{{ readOnly ? '已发布' : '草稿' }}</el-tag>
          <small v-if="dirty">有未保存修改</small>
        </div>
      </section>
      <div class="route-workspace">
        <section class="panel route-steps" aria-label="工序列表">
          <div class="panel-heading"><h2>工序列表</h2><span class="panel-count">{{ operations.length }} 道</span></div>
          <div class="route-step-body">
            <el-button v-if="!readOnly" :icon="Plus" :disabled="loading || operations.length >= 200" class="wide" @click="nameOperation">添加工序</el-button>
            <ol class="route-step-list">
              <li v-for="item in operations" :key="item.key">
                <button :aria-current="item.key === activeKey ? 'true' : undefined" :disabled="loading" @click="activeKey = item.key">
                  <span class="route-step-order">{{ item.sequence }}</span>
                  <span><strong>{{ item.name }}</strong><small>{{ item.code }} · {{ item.depends_on?.length ?? 0 }} 项前置</small></span>
                </button>
              </li>
            </ol>
            <PanelState v-if="!operations.length" title="暂无工序" description="添加工序后可配置装配规则和依赖。" />
          </div>
        </section>
        <section class="panel route-detail" aria-label="工序编辑">
          <div class="panel-heading"><h2>{{ active ? '工序详情' : '路线设置' }}</h2></div>
          <div class="route-editor-body route-header-fields">
            <label>路线名称<el-input v-model="route.name" maxlength="200" :disabled="readOnly || loading" /></label>
            <label>路线描述<el-input v-model="route.description" maxlength="4000" :disabled="readOnly || loading" /></label>
          </div>
          <RouteOperationEditor v-if="active" :bom-version="route.bom_version_id" :operation="active" :operations="operations" :nodes="nodes"
            :assets="route.assets" :readonly="readOnly" :busy="loading"
            @choose="pickerMode = $event; error = ''" @upload="upload" @remove="removeOpen = true" />
        </section>
      </div>
    </template>

    <el-dialog v-model="createOpen" title="新建工艺路线" class="compact-dialog"
      :close-on-click-modal="!loading" :close-on-press-escape="!loading" :show-close="!loading">
      <form class="edit-form" @submit.prevent="createDraft">
        <label>产品型号<select v-model.number="product" aria-label="选择产品型号" required :disabled="loading" @change="run(selectProduct)">
          <option v-for="item in models" :key="item.id" :value="item.id">{{ item.code }} · {{ item.name }}</option>
        </select></label>
        <label>已发布 BOM<select v-model.number="bomId" aria-label="已发布 BOM" required :disabled="loading || !draftBoms.length">
          <option v-for="item in draftBoms" :key="item.id" :value="item.id">{{ item.version_code }}</option>
        </select></label>
        <p v-if="!loading && !draftBoms.length" class="route-helper">该型号暂无可关联的已发布 BOM。</p>
        <label>路线编号<el-input v-model="routeCode" maxlength="80" required /></label>
        <label>路线名称<el-input v-model="routeName" maxlength="200" required /></label>
        <label>版本号<el-input v-model="routeVersion" maxlength="80" required /></label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <div class="form-footer">
          <el-button :disabled="loading" @click="createOpen = false">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="loading" :disabled="!bomId">创建草稿</el-button>
        </div>
      </form>
    </el-dialog>

    <el-dialog v-model="copyOpen" title="复制工艺版本" class="compact-dialog" :close-on-click-modal="!loading"
      :close-on-press-escape="!loading" :show-close="!loading">
      <form class="edit-form" @submit.prevent="copyDraft">
        <p class="route-helper">复制当前版本的工序、关联和已使用附件，并继续绑定 BOM {{ bomLabel }}。</p>
        <label>路线编号<el-input v-model="copyCode" maxlength="80" required /></label>
        <label>新版本号<el-input v-model="copyVersion" maxlength="80" required /></label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <div class="form-footer"><el-button :disabled="loading" @click="copyOpen = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="loading">复制为草稿</el-button></div>
      </form>
    </el-dialog>

    <el-dialog v-model="deleteOpen" title="删除工艺草稿" class="compact-dialog"
      :close-on-click-modal="!loading" :close-on-press-escape="!loading" :show-close="!loading">
      <p>删除 {{ route?.code }} {{ route?.version_code }} · {{ route?.name }}？此操作无法撤销。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" role="alert" />
      <template #footer><div class="form-footer">
        <el-button :disabled="loading" @click="deleteOpen = false">取消</el-button>
        <el-button type="danger" :loading="loading" @click="deleteDraft">确认删除</el-button>
      </div></template>
    </el-dialog>

    <el-dialog v-model="pickerOpen" :title="pickerMode === 'media' ? '引用 BOM 截图' : '选择 BOM 安装位置'"
      class="import-dialog" destroy-on-close>
      <RoutePartPicker v-if="route && pickerMode" :nodes="nodes" :bom-version="route.bom_version_id" :mode="pickerMode"
        :linked-ids="active?.materials?.map(item => item.bom_item_id)" @material="linkNodes" @media="linkAsset" />
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    </el-dialog>

    <el-drawer v-model="validationOpen" title="工艺校验报告" size="min(100%, 560px)">
      <template v-if="report">
        <el-alert :title="`${report.errors.length} 项错误 · ${report.warnings.length} 项警告`"
          :type="report.errors.length ? 'error' : report.warnings.length ? 'warning' : 'success'" show-icon :closable="false" />
        <ul class="issue-list">
          <li v-for="(item, index) in report.errors" :key="'error-' + index"><el-tag type="danger">错误</el-tag><p>{{ issueTitle(item) }}</p></li>
          <li v-for="(item, index) in report.warnings" :key="'warning-' + index"><el-tag type="warning">警告</el-tag><p>{{ issueTitle(item) }}</p></li>
        </ul>
      </template>
    </el-drawer>

    <el-dialog v-model="publishOpen" title="确认发布工艺版本" class="compact-dialog"
      :close-on-click-modal="!loading" :close-on-press-escape="!loading" :show-close="!loading">
      <p>发布后，{{ route?.code }} {{ route?.version_code }} 的工序、数量分配、规则和依赖将被冻结。</p>
      <ul v-if="report?.warnings.length" class="issue-list"><li v-for="item in report.warnings" :key="item.message">{{ issueTitle(item) }}</li></ul>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <template #footer><div class="form-footer"><el-button :disabled="loading" @click="publishOpen = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="publish">确认发布</el-button></div></template>
    </el-dialog>

    <el-dialog v-model="addOpen" title="添加工序" class="compact-dialog">
      <form class="edit-form" @submit.prevent="addOperation">
        <label>新工序名称<el-input v-model="newOperationName" maxlength="200" placeholder="例如，安装左侧支架" required /></label>
        <div class="form-footer"><el-button @click="addOpen = false">取消</el-button>
          <el-button native-type="submit" type="primary" :disabled="!newOperationName.trim()">确认添加</el-button></div>
      </form>
    </el-dialog>
    <el-dialog v-model="removeOpen" title="移除工序" class="compact-dialog">
      <p>移除 {{ active?.code }} 会同时清理指向它的前置关系。保存草稿后生效。</p>
      <template #footer><div class="form-footer"><el-button @click="removeOpen = false">取消</el-button>
        <el-button type="danger" @click="removeOperation">确认移除</el-button></div></template>
    </el-dialog>
    <el-dialog v-model="leaveOpen" title="草稿有未保存修改" class="compact-dialog">
      <p>返回列表会放弃本次尚未保存的编辑。</p>
      <template #footer><div class="form-footer"><el-button @click="leaveOpen = false">继续编辑</el-button>
        <el-button @click="closeRoute">返回列表</el-button></div></template>
    </el-dialog>
  </section>
</template>
