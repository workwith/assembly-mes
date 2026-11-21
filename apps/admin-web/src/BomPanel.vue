<script setup lang="ts">
import {
  ArrowLeft, ArrowRight, Collection, Download, Files, Picture, Plus, Search, Upload, ZoomIn,
} from '@element-plus/icons-vue'
import { bom, errorMessage } from '@mes/api-client'
import type { BomNode, BomNodeDetail, BomProduct, BomVersion } from '@mes/shared-types'
import type { ElTree } from 'element-plus'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { displayTime } from './AuditEventLabels'
import BomImport from './BomImport.vue'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

interface TreeNode extends BomNode { children: TreeNode[] }
const models = ref<BomProduct[]>([])
const modelId = ref<number>()
const versions = ref<BomVersion[]>([])
const versionId = ref<number>()
const version = computed(() => versions.value.find(item => item.id === versionId.value))
const nodes = ref<BomNode[]>([])
const detail = ref<BomNodeDetail | null>(null)
const detailBusy = ref(false)
const selectedId = ref<number>()
const mode = ref<'model' | 'import' | null>(null)
const loading = ref(false)
const started = ref(false)
const status = ref('')
const error = ref('')
const modelCode = ref('')
const modelName = ref('')
const search = ref('')
const versionSearch = ref('')
const versionsOpen = ref(false)
const reportOpen = ref(false)
const issueFilter = ref<'all' | 'error' | 'warning'>('all')
const confirmation = ref<'publish' | 'discard' | null>(null)
const treeRef = ref<InstanceType<typeof ElTree>>()
const expanded = ref(false)
const treeKey = ref(0)
const imageIndex = ref(0)
const viewerOpen = ref(false)
let detailRequest = 0

const importOpen = computed({
  get: () => mode.value === 'import',
  set: (visible: boolean) => { if (!visible) mode.value = null },
})
const modelOpen = computed({
  get: () => mode.value === 'model',
  set: (visible: boolean) => { if (!visible) mode.value = null },
})
const confirmationOpen = computed({
  get: () => confirmation.value != null,
  set: (visible: boolean) => { if (!visible) confirmation.value = null },
})
const images = computed(() => detail.value?.media.filter(item => item.kind === 'image') ?? [])
const attachments = computed(() => detail.value?.media.filter(item => item.kind !== 'image') ?? [])
const currentImage = computed(() => images.value[imageIndex.value])
const visibleVersions = computed(() => versions.value.filter(item =>
  item.version_code.toLowerCase().includes(versionSearch.value.trim().toLowerCase()),
))
const issues = computed(() => (version.value?.report.issues ?? []).filter(
  issue => issueFilter.value === 'all' || issue.severity === issueFilter.value,
))
const tree = computed(() => {
  const byId = new Map(nodes.value.map(node => [node.id, { ...node, children: [] } as TreeNode]))
  const roots: TreeNode[] = []
  for (const node of byId.values()) {
    const parent = node.parent_id == null ? undefined : byId.get(node.parent_id)
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  return roots
})
const quantities = computed(() => detail.value ? [
  { label: '本级数量', value: detail.value.quantity },
  { label: '累计数量', value: detail.value.cumulative_quantity },
  { label: '单台需求', value: detail.value.unit_quantity },
] : [])

function filter(query: string, item: TreeNode) {
  const text = query.trim().toLowerCase()
  return !text || [item.name, item.code, item.specification, item.position_key]
    .some(value => value?.toLowerCase().includes(text))
}
watch(search, value => treeRef.value?.filter(value))

async function run(action: () => Promise<void>) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  status.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    loading.value = false
    started.value = true
  }
}

async function selectNode(node: BomNode) {
  const currentVersion = versionId.value
  if (!currentVersion) return
  const requestId = ++detailRequest
  selectedId.value = node.id
  detail.value = null
  detailBusy.value = true
  imageIndex.value = 0
  error.value = ''
  try {
    const result = await bom.node(currentVersion, node.id)
    if (requestId === detailRequest) detail.value = result
  } catch (cause) {
    if (requestId === detailRequest) error.value = errorMessage(cause)
  } finally {
    if (requestId === detailRequest) detailBusy.value = false
  }
}

async function loadNodes() {
  detailRequest++
  detailBusy.value = false
  detail.value = null
  viewerOpen.value = false
  selectedId.value = undefined
  nodes.value = []
  if (versionId.value) nodes.value = await bom.nodes(versionId.value)
  await nextTick()
  treeRef.value?.filter(search.value)
  if (tree.value[0]) await selectNode(tree.value[0])
}

async function loadVersions(selectId?: number) {
  versions.value = modelId.value ? await bom.versions(modelId.value) : []
  versionId.value = selectId ?? versions.value[0]?.id
  await loadNodes()
}

onMounted(() => run(async () => {
  models.value = await bom.models()
  modelId.value = models.value[0]?.id
  await loadVersions()
}))

function chooseVersion(id: number) {
  versionsOpen.value = false
  if (versionId.value === id) return
  versionId.value = id
  return run(loadNodes)
}

function saveModel() {
  return run(async () => {
    const product = await bom.createModel(modelCode.value, modelName.value)
    models.value = [...models.value, product].sort((left, right) => left.code.localeCompare(right.code))
    modelId.value = product.id
    modelCode.value = ''
    modelName.value = ''
    mode.value = null
    status.value = '型号已创建'
    await loadVersions()
  })
}

function imported(result: BomVersion) {
  mode.value = null
  return run(async () => {
    await loadVersions(result.id)
    status.value = '草稿已保存'
    if (result.report.error_count) openReport()
  })
}

function openReport() {
  issueFilter.value = 'all'
  reportOpen.value = true
}

function confirmChange() {
  const current = version.value
  const action = confirmation.value
  if (!current || !action) return
  return run(async () => {
    if (action === 'publish') {
      const published = await bom.publish(current.id)
      versions.value = versions.value.map(item => item.id === published.id ? published : item)
      status.value = '版本已发布'
    } else {
      await bom.discard(current.id)
      versions.value = versions.value.filter(item => item.id !== current.id)
      versionId.value = versions.value[0]?.id
      confirmation.value = null
      status.value = '草稿已弃用'
      await loadNodes()
    }
    confirmation.value = null
  })
}

async function expand(value: boolean) {
  if (!value) search.value = ''
  expanded.value = value
  treeKey.value++
  await nextTick()
  treeRef.value?.filter(search.value)
}

function openVersions() {
  versionSearch.value = ''
  versionsOpen.value = true
}
</script>

<template>
  <section class="bom-page">
    <PageHeading title="BOM 管理" description="按产品型号管理装配结构、物料和技术图片。">
      <el-button :icon="Plus" :disabled="loading || mode === 'import'" @click="mode = 'model'">新建型号</el-button>
      <el-button type="primary" :icon="Upload" :disabled="loading || !modelId" @click="mode = 'import'">导入 Excel</el-button>
    </PageHeading>
    <el-alert v-if="error && !modelOpen && !confirmationOpen" :title="error" type="error" show-icon :closable="false" role="alert" />
    <el-alert v-if="status" :title="status" type="success" show-icon :closable="false" role="status" />

    <PanelState v-if="!models.length" :loading="loading && !started"
      :title="error ? '无法读取产品型号' : '暂无产品型号'" description="创建型号后即可导入 BOM 工作簿。" />
    <div v-else class="panel bom-context">
      <div class="bom-selectors">
        <label class="inline-filter"><span>产品型号</span>
          <select v-model.number="modelId" :disabled="loading || importOpen" @change="run(() => loadVersions())">
            <option v-for="model in models" :key="model.id" :value="model.id">{{ model.code }} · {{ model.name }}</option>
          </select>
        </label>
        <div v-if="version" class="current-version">
          <strong>版本 {{ version.version_code }}</strong>
          <el-tag :type="version.status === 'published' ? 'success' : 'warning'" effect="light">
            {{ version.status === 'published' ? '已发布' : '草稿' }}
          </el-tag>
        </div>
        <el-button :icon="Files" :disabled="loading || !versions.length" @click="openVersions">版本列表</el-button>
      </div>
      <div v-if="version" class="actions bom-context-actions">
        <el-button :icon="Download" tag="a" :href="`/api/v1/bom/versions/${version.id}/source`">下载原表</el-button>
        <el-button v-if="version.status === 'draft'" :disabled="loading" @click="confirmation = 'discard'">弃用草稿</el-button>
        <el-button v-if="version.status === 'draft'" type="primary" :disabled="loading || !!version.report.error_count"
          @click="confirmation = 'publish'">发布版本</el-button>
      </div>
    </div>
    <PanelState v-if="models.length && !version" :loading="loading" title="暂无 BOM 版本" description="导入 Excel 工作簿以创建草稿。" />

    <template v-if="version">
      <div class="panel bom-review">
        <div class="bom-review-copy">
          <span class="overview-icon"><el-icon><Collection /></el-icon></span>
          <div>
            <p>{{ version.report.node_count }} 个安装位置 · {{ version.report.material_count }} 种物料 ·
              {{ version.report.images_mapped }}/{{ version.report.image_references }} 个图片引用已关联</p>
            <small>{{ version.source_filename }} · {{ version.mapping.sheet }} · {{ version.report.unique_images }} 个图片文件</small>
          </div>
        </div>
        <el-button :type="version.report.error_count ? 'danger' : version.report.warning_count ? 'warning' : 'success'"
          plain @click="openReport">导入报告 · {{ version.report.error_count }} 项错误 · {{ version.report.warning_count }} 项警告</el-button>
      </div>

      <div class="bom-workspace">
        <section class="panel bom-tree" aria-label="BOM 结构树">
          <div class="panel-heading"><h2>BOM 树</h2><span class="panel-count">{{ nodes.length }} 个节点</span></div>
          <div class="tree-tools">
            <el-input v-model="search" :prefix-icon="Search" aria-label="搜索零件" clearable placeholder="搜索名称、编码或位置" />
            <div class="actions tree-actions">
              <el-button link type="primary" @click="expand(true)">全部展开</el-button>
              <el-button link @click="expand(false)">全部折叠</el-button>
            </div>
          </div>
          <PanelState v-if="loading && !nodes.length" loading title="正在加载结构" />
          <div v-else class="tree-body">
            <el-tree :key="treeKey" ref="treeRef" :data="tree" node-key="id" highlight-current
              :current-node-key="selectedId" :default-expand-all="expanded" :filter-node-method="filter"
              :expand-on-click-node="false" empty-text="暂无可预览的安装位置" @node-click="selectNode">
              <template #default="{ data }">
                <span class="tree-row"><el-icon><component :is="data.children.length ? Files : Collection" /></el-icon>
                  <span class="tree-label" :title="data.name || '未填写名称'">{{ data.name || '未填写名称' }}</span>
                  <small>× {{ data.quantity }}</small>
                </span>
              </template>
            </el-tree>
          </div>
        </section>
        <section class="panel part-panel" aria-label="零件属性">
          <div class="panel-heading"><h2>零件详情</h2></div>
          <PanelState v-if="detailBusy || !detail" :loading="detailBusy" title="请选择一个安装位置" />
          <div v-else class="part-body">
            <h3>{{ detail.name || '未填写名称' }}</h3>
            <p class="part-position">位置 {{ detail.position_key }} · 物料 ID {{ detail.material_id }}</p>
            <div class="quantity-grid">
              <div v-for="item in quantities" :key="item.label"><span>{{ item.label }}</span><strong>{{ item.value }} <small>{{ detail.unit }}</small></strong></div>
            </div>
            <dl class="key-values">
              <dt>物料编码</dt><dd>{{ detail.code || '—' }}</dd>
              <dt>规格</dt><dd>{{ detail.specification || '—' }}</dd>
              <dt>材质</dt><dd>{{ detail.material_grade || '—' }}</dd>
              <dt>单位</dt><dd>{{ detail.unit }}</dd>
              <dt>原表总量</dt><dd>{{ detail.source_total ?? '—' }}</dd>
              <dt>来源</dt><dd>{{ version.mapping.sheet }} 第 {{ detail.source_row }} 行</dd>
            </dl>
            <template v-if="detail.instruction"><h3 class="instruction-title">安装说明</h3><p class="bom-instruction">{{ detail.instruction }}</p></template>
          </div>
        </section>
        <section class="panel media-panel" aria-label="三维截图">
          <div class="panel-heading"><h2>三维截图</h2><span v-if="images.length" class="panel-count">{{ imageIndex + 1 }} / {{ images.length }}</span></div>
          <PanelState v-if="detailBusy || !currentImage" :loading="detailBusy" :title="detail ? '该零件暂无图片' : '选择零件后查看图片'" />
          <div v-else class="media-body">
            <button type="button" class="media-preview" aria-label="放大当前图片" @click="viewerOpen = true">
              <el-image :src="currentImage.url" :alt="`${detail?.name || '未填写名称'} 图片 ${imageIndex + 1}`" fit="contain">
                <template #error><span class="media-error"><el-icon><Picture /></el-icon>图片加载失败</span></template>
              </el-image>
              <span class="media-zoom" aria-hidden="true"><el-icon><ZoomIn /></el-icon></span>
            </button>
            <div class="media-caption">
              <small v-if="currentImage.source_cell">源单元格 {{ currentImage.source_cell }}</small>
              <div v-if="images.length > 1" class="actions media-controls">
                <el-button size="small" :icon="ArrowLeft" aria-label="上一张" :disabled="imageIndex === 0" @click="imageIndex--" />
                <el-button size="small" :icon="ArrowRight" aria-label="下一张" :disabled="imageIndex === images.length - 1" @click="imageIndex++" />
              </div>
            </div>
            <div v-if="images.length > 1" class="media-thumbs" aria-label="图片缩略图">
              <button v-for="(image, index) in images" :key="image.id" :aria-pressed="index === imageIndex"
                :aria-label="`查看图片 ${index + 1}`" @click="imageIndex = index">
                <el-image :src="image.url" alt="" fit="contain" />
              </button>
            </div>
          </div>
          <div v-if="attachments.length" class="attachment-list">
            <h3>其他附件</h3><a v-for="item in attachments" :key="item.id" :href="item.url">{{ item.title }}</a>
          </div>
        </section>
      </div>
    </template>

    <el-image-viewer v-if="viewerOpen" :url-list="images.map(item => item.url)" :initial-index="imageIndex"
      teleported @switch="imageIndex = $event" @close="viewerOpen = false" />

    <el-drawer v-model="versionsOpen" title="版本列表" size="min(100%, 470px)" destroy-on-close>
      <el-input v-model="versionSearch" :prefix-icon="Search" aria-label="搜索版本" placeholder="搜索版本号" clearable />
      <div class="version-list">
        <button v-for="item in visibleVersions" :key="item.id" :aria-current="item.id === versionId ? 'true' : undefined"
          :disabled="loading" @click="chooseVersion(item.id)">
          <span><strong>{{ item.version_code }}</strong><small>{{ displayTime(item.published_at ?? item.created_at) }} · {{ item.report.node_count }} 个节点</small></span>
          <el-tag :type="item.status === 'published' ? 'success' : 'warning'">{{ item.status === 'published' ? '已发布' : '草稿' }}</el-tag>
        </button>
        <PanelState v-if="!visibleVersions.length" title="没有匹配的版本" />
      </div>
    </el-drawer>

    <el-drawer v-model="reportOpen" title="导入报告" size="min(100%, 560px)" destroy-on-close>
      <template v-if="version">
        <p class="drawer-caption">版本 {{ version.version_code }} · {{ version.source_filename }}</p>
        <el-alert v-if="version.report.error_count" title="存在阻止发布的错误，请修正后重新导入。" type="error" show-icon :closable="false" />
        <p v-else-if="version.report.warning_count" class="drawer-caption">请核对警告中的原表值和计算值，再决定是否发布。</p>
        <div class="filter-tabs" aria-label="筛选导入问题">
          <button :aria-pressed="issueFilter === 'all'" @click="issueFilter = 'all'">全部</button>
          <button :aria-pressed="issueFilter === 'error'" @click="issueFilter = 'error'">错误 {{ version.report.error_count }}</button>
          <button :aria-pressed="issueFilter === 'warning'" @click="issueFilter = 'warning'">警告 {{ version.report.warning_count }}</button>
        </div>
        <ul v-if="issues.length" class="issue-list">
          <li v-for="(issue, index) in issues" :key="index">
            <div><el-tag :type="issue.severity === 'error' ? 'danger' : 'warning'">{{ issue.severity === 'error' ? '错误' : '警告' }}</el-tag>
              <small v-if="issue.sheet">{{ issue.sheet }}</small>
              <strong>{{ issue.cell ?? (issue.row ? `第 ${issue.row} 行` : '工作簿') }}</strong></div>
            <p>{{ issue.message }}</p>
          </li>
        </ul>
        <PanelState v-else :title="version.report.issues.length ? '此类别暂无记录' : '校验通过'" />
      </template>
    </el-drawer>

    <el-dialog v-model="modelOpen" title="新建型号" class="compact-dialog" :close-on-click-modal="!loading"
      :close-on-press-escape="!loading" :show-close="!loading" destroy-on-close>
      <form class="edit-form" @submit.prevent="saveModel">
        <label>型号编码<el-input v-model="modelCode" required maxlength="200" /></label>
        <label>型号名称<el-input v-model="modelName" required maxlength="200" /></label>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
        <div class="form-footer">
          <el-button :disabled="loading" @click="modelOpen = false">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="loading">保存型号</el-button>
        </div>
      </form>
    </el-dialog>

    <el-dialog v-model="importOpen" title="导入工作簿" class="import-dialog"
      :show-close="false" :close-on-click-modal="false" :close-on-press-escape="false" destroy-on-close>
      <BomImport v-if="modelId" :model-id="modelId" :previous-mapping="version?.mapping"
        @imported="imported" @close="mode = null" />
    </el-dialog>

    <el-dialog v-model="confirmationOpen" :title="confirmation === 'publish' ? '确认发布版本' : '确认弃用草稿'"
      class="compact-dialog" :close-on-click-modal="!loading" :close-on-press-escape="!loading" :show-close="!loading">
      <p v-if="confirmation === 'publish'">发布后，版本 {{ version?.version_code }} 的结构和附件关系将被冻结。</p>
      <p v-else>弃用后，草稿 {{ version?.version_code }} 及其导入数据会被删除。</p>
      <el-alert v-if="confirmation === 'publish' && version?.report.warning_count"
        :title="`校验报告有 ${version.report.warning_count} 项警告，请确认已核对。`" type="warning" show-icon :closable="false" />
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
      <template #footer>
        <div class="form-footer">
          <el-button :disabled="loading" @click="confirmationOpen = false">取消</el-button>
          <el-button :type="confirmation === 'publish' ? 'primary' : 'danger'" :loading="loading" @click="confirmChange">
            {{ confirmation === 'publish' ? '确认发布' : '确认弃用' }}
          </el-button>
        </div>
      </template>
    </el-dialog>
  </section>
</template>
