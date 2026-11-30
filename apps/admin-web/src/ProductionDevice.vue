<script setup lang="ts">
import { Search } from '@element-plus/icons-vue'
import { assembly, errorMessage, production } from '@mes/api-client'
import type { AssemblyTask, ProductionChange, ProductionDevice, ProductionRequirement } from '@mes/shared-types'
import { computed, ref, watch } from 'vue'
import PanelState from './PanelState.vue'
import {
  assemblyLabels, changeLabels, experimentLabels, orderLabels, purposeLabels, releaseLabels, taskLabels,
} from './ProductionLabels'

const props = defineProps<{ device: ProductionDevice, canApprove: boolean }>()
const emit = defineEmits<{ updated: [] }>()
const activeId = ref<number>()
const query = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const mode = ref<'propose' | 'approve' | 'reject' | 'allocate' | null>(null)
const allocationTask = ref('')
const eligibleTasks = computed(() => props.device.tasks.filter(task => task.status === 'pending' || task.status === 'in_progress'))
const quantity = ref('')
const note = ref('')
const requirement = ref<ProductionRequirement>()
const change = ref<ProductionChange>()
const active = computed(() => props.device.tasks.find(item => item.id === activeId.value))
const trace = ref<AssemblyTask>()
const traceError = ref('')
const traceLoading = ref(false)
const partPhotos = computed(() => {
  const groups = new Map<number, string[]>()
  for (const photo of trace.value?.photos ?? []) {
    if (photo.requirement_id === null) continue
    const list = groups.get(photo.requirement_id) ?? []
    list.push(photo.url)
    groups.set(photo.requirement_id, list)
  }
  return groups
})
const canEdit = computed(() => props.device.order_status === 'issued' || props.device.order_status === 'paused')
const reqById = computed(() => new Map(props.device.materials.map(item => [item.id, item])))
const taskById = computed(() => new Map(props.device.tasks.map(item => [item.id, item])))
const filtered = computed(() => {
  const text = query.value.trim().toLowerCase()
  return props.device.materials.filter(item =>
    [item.position_key, item.snapshot.name, item.snapshot.code ?? ''].some(value => value.toLowerCase().includes(text)),
  )
})
const modalOpen = computed({
  get: () => mode.value !== null,
  set: (open: boolean) => { if (!open) mode.value = null },
})
const title = computed(() => {
  if (mode.value === 'allocate') return '分配新增需求'
  if (mode.value === 'propose') return '申请设备配置变更'
  return mode.value === 'approve' ? '批准配置变更' : '驳回配置变更'
})
watch(() => props.device.id, () => {
  activeId.value = props.device.tasks[0]?.id
  query.value = ''
}, { immediate: true })
watch([() => props.device, activeId], async ([device, taskId], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  trace.value = undefined
  traceError.value = ''
  traceLoading.value = taskId !== undefined
  if (taskId === undefined) return
  try {
    const result = await assembly.task(device.id, taskId)
    if (current) trace.value = result
  } catch (cause) {
    if (current) traceError.value = errorMessage(cause)
  } finally {
    if (current) traceLoading.value = false
  }
}, { immediate: true })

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

function propose(item: ProductionRequirement) {
  mode.value = 'propose'
  requirement.value = item
  quantity.value = item.effective_quantity
  note.value = ''
  error.value = ''
}

function allocate(item: ProductionRequirement) {
  mode.value = 'allocate'
  requirement.value = item
  allocationTask.value = ''
  quantity.value = ''
  note.value = ''
  error.value = ''
}

function review(item: ProductionChange, decision: 'approve' | 'reject') {
  mode.value = decision
  change.value = item
  note.value = ''
  error.value = ''
}

function submit() {
  return run(async () => {
    if (mode.value === 'propose' && requirement.value) {
      await production.propose(props.device.id, { requirement_id: requirement.value.id, quantity: quantity.value, reason: note.value })
      notice.value = '变更已提交，等待审批'
    } else if (mode.value === 'allocate' && requirement.value && allocationTask.value) {
      await assembly.allocate(props.device.id, { task_id: Number(allocationTask.value),
        requirement_id: requirement.value.id, quantity: quantity.value, reason: note.value })
      notice.value = '新增需求已分配给指定工序'
    } else if ((mode.value === 'approve' || mode.value === 'reject') && change.value) {
      const decision = mode.value
      await production.review(props.device.id, change.value.id, decision, note.value)
      notice.value = decision === 'approve' ? '变更已批准' : '变更已驳回'
    } else {
      return
    }
    mode.value = null
    emit('updated')
  })
}
</script>

<template>
  <el-alert v-if="error && !mode" :title="error" type="error" show-icon :closable="false" />
  <el-alert v-if="notice" :title="notice" type="success" role="status" show-icon :closable="false" />
  <section class="panel production-context" aria-label="设备实例">
    <div><h2>{{ device.serial_no }}</h2><p>工单 {{ device.order_code }} · {{ orderLabels[device.order_status] }}</p></div>
    <div class="actions production-states">
      <el-tag effect="plain">装配 {{ assemblyLabels[device.assembly_status] }}</el-tag>
      <el-tag type="info" effect="plain">实验 {{ experimentLabels[device.experiment_status] }}</el-tag>
      <el-tag type="warning" effect="plain">放行 {{ releaseLabels[device.release_status] }}</el-tag>
    </div>
  </section>
  <section class="panel production-summary" aria-label="设备进度">
    <div><span>已完成工序</span><strong>{{ device.progress.completed_tasks }} / {{ device.progress.total_tasks }}</strong></div>
    <div><span>设备进度</span><strong>{{ device.progress.percent }}%</strong></div>
    <div class="qr-value"><span>扫码标识</span><code>{{ device.qr_id }}</code></div>
  </section>
  <div class="production-device-grid">
    <section class="panel">
      <div class="panel-heading"><h2>设备任务</h2><span class="panel-count">{{ device.tasks.length }} 项</span></div>
      <div class="production-body">
        <ol class="production-task-list" aria-label="设备工序列表">
          <li v-for="item in device.tasks" :key="item.id">
            <button :aria-current="item.id === activeId ? 'true' : undefined" @click="activeId = item.id">
              <small>{{ item.snapshot.code }}</small><strong>{{ item.snapshot.name }}</strong><span>{{ taskLabels[item.status] }}</span>
            </button>
          </li>
        </ol>
      </div>
    </section>
    <section class="panel" aria-label="设备任务详情">
      <div class="panel-heading"><h2>工序快照</h2>
      </div>
      <PanelState v-if="!active" title="请选择设备任务" />
      <div v-else class="production-body production-task-detail">
        <h3>{{ active.snapshot.name }}</h3>
        <dl class="key-values">
          <dt>工序 / 工位</dt><dd>{{ active.snapshot.code }} · {{ active.snapshot.workstation || '—' }}</dd>
          <template v-if="active.assigned_user_name">
            <dt>原分配人员</dt><dd>{{ active.assigned_user_name }}</dd>
          </template>
          <dt>前置工序</dt><dd>{{ active.predecessor_ids.map(id => taskById.get(id)?.snapshot.code).join('、') || '无' }}</dd>
          <dt>装配规则</dt><dd>{{ active.snapshot.quantity_confirmation ? '数量确认' : '数量免确认' }} ·
            {{ `至少 ${Math.max(1, active.snapshot.min_photos)} 张照片` }}</dd>
          <dt>装配指导</dt><dd class="bom-instruction">{{ active.snapshot.instruction || '—' }}</dd>
        </dl>
        <ul v-if="active.materials.length" class="issue-list">
          <li v-for="item in active.materials" :key="item.requirement_id">
            {{ reqById.get(item.requirement_id)?.position_key }} · {{ reqById.get(item.requirement_id)?.snapshot.name || '未填写名称' }} ·
            {{ purposeLabels[item.purpose] }} {{ item.quantity ?? '' }}{{ item.critical ? ' · 关键零件' : '' }}
          </li>
        </ul>
        <div v-if="active.snapshot.media.length" class="production-media">
          <template v-for="item in active.snapshot.media" :key="`${item.source}-${item.id}`">
            <el-image v-if="item.kind === 'image'" :src="item.url" :alt="item.name" fit="contain"
              :preview-src-list="[item.url]" preview-teleported />
            <a v-else :href="item.url">{{ item.name }}</a>
          </template>
        </div>
        <section class="part-trace" aria-label="零件安装记录">
          <h3>零件安装记录</h3>
          <p v-if="traceLoading" role="status">正在读取安装记录…</p>
          <p v-else-if="traceError" class="error" role="alert">{{ traceError }}</p>
          <ul v-else class="issue-list">
            <template v-for="part in trace?.parts ?? []" :key="part.requirement.id">
              <li v-if="part.task">
                <div>{{ part.requirement.position_key }} · {{ part.requirement.snapshot.name || '未填写名称' }}</div>
                <small>已装 {{ part.task.installed }} / {{ part.task.required }} {{ part.requirement.snapshot.unit }} ·
                  {{ part.has_completion_photo ? '已拍照' : part.photo_required ? '装齐后必拍' : '拍照可选' }}</small>
                <p v-if="part.instruction" class="bom-instruction">装配指导 · {{ part.instruction }}</p>
                <div v-if="partPhotos.has(part.requirement.id)" class="production-media">
                  <el-image v-for="(url, index) in partPhotos.get(part.requirement.id)" :key="url"
                    :src="url" :alt="`位置 ${part.requirement.position_key} 安装照片 ${index + 1}`" fit="contain"
                    :preview-src-list="partPhotos.get(part.requirement.id)" :initial-index="index" preview-teleported />
                </div>
                <ul v-if="part.notes?.length" class="production-part-notes" aria-label="安装备注">
                  <li v-for="entry in part.notes" :key="entry.id">
                    <small>{{ entry.author }} · <time :datetime="entry.created_at">{{ new Date(entry.created_at).toLocaleString('zh-CN') }}</time></small>
                    <p>{{ entry.text }}</p>
                  </li>
                </ul>
              </li>
            </template>
          </ul>
        </section>
      </div>
    </section>
  </div>

  <section class="panel production-section" aria-label="设备物料需求">
    <div class="panel-heading"><h2>设备物料需求</h2><span class="panel-count">{{ device.materials.length }} 个安装位置</span></div>
    <div class="table-toolbar"><el-input v-model="query" class="toolbar-search" :prefix-icon="Search"
      aria-label="搜索设备物料" placeholder="搜索安装位置、料号或名称" clearable /></div>
    <el-table :data="filtered" row-key="id" class="data-table" max-height="410" empty-text="没有匹配的安装位置">
      <el-table-column prop="position_key" label="安装位置" min-width="115" />
      <el-table-column label="零件" min-width="170"><template #default="{ row }">{{ row.snapshot.name || '未填写名称' }}</template></el-table-column>
      <el-table-column prop="base_quantity" label="原始需求" min-width="94" />
      <el-table-column prop="effective_quantity" label="生效需求" min-width="94" />
      <el-table-column prop="allocated_quantity" label="冻结分配" min-width="94" />
      <el-table-column prop="configured_quantity" label="追加分配" min-width="94" />
      <el-table-column label="图片" width="95"><template #default="{ row }">
        <el-image v-if="row.snapshot.media.some((item: { kind: string }) => item.kind === 'image')"
          class="production-table-picture" :src="row.snapshot.media.find((item: { kind: string }) => item.kind === 'image').url"
          :alt="row.snapshot.name || '未填写名称'" fit="contain"
          :preview-src-list="row.snapshot.media.filter((item: { kind: string }) => item.kind === 'image').map((item: { url: string }) => item.url)"
          preview-teleported />
        <span v-else>—</span>
      </template></el-table-column>
      <el-table-column v-if="canEdit" label="配置" min-width="170"><template #default="{ row }">
        <el-button link type="primary" @click="propose(row)">申请变更</el-button>
        <el-button v-if="canApprove && device.order_status === 'paused' && eligibleTasks.length
          && (Number(row.effective_quantity) > Number(row.base_quantity) || !Number.isFinite(Number(row.effective_quantity)))"
          link type="primary" @click="allocate(row)">分配新增需求</el-button>
      </template></el-table-column>
    </el-table>
  </section>

  <section class="panel production-section" aria-label="设备配置变更">
    <div class="panel-heading"><h2>配置变更记录</h2><small>暂停工单后可批准变更</small></div>
    <PanelState v-if="!device.changes.length" title="暂无设备变更" />
    <el-table v-else :data="device.changes" row-key="id" class="data-table">
      <el-table-column label="安装位置" min-width="115"><template #default="{ row }">{{ reqById.get(row.requirement_id)?.position_key }}</template></el-table-column>
      <el-table-column label="原数量 → 申请数量" min-width="148"><template #default="{ row }">{{ row.before_quantity }} → {{ row.requested_quantity }}</template></el-table-column>
      <el-table-column label="原因 / 审批意见" min-width="175"><template #default="{ row }">{{ row.reason }}<small v-if="row.review_note" class="production-block">{{ row.review_note }}</small></template></el-table-column>
      <el-table-column label="状态" width="105"><template #default="{ row }">{{ changeLabels[row.status as keyof typeof changeLabels] }}</template></el-table-column>
      <el-table-column v-if="canApprove && canEdit" label="审批" min-width="130"><template #default="{ row }">
        <span v-if="row.status === 'pending'">
          <el-button link type="primary" :disabled="device.order_status !== 'paused'" @click="review(row, 'approve')">批准</el-button>
          <el-button link @click="review(row, 'reject')">驳回</el-button>
        </span>
      </template></el-table-column>
    </el-table>
  </section>

  <el-dialog v-model="modalOpen" :title="title" class="compact-dialog" :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy">
    <form class="edit-form" @submit.prevent="submit">
      <template v-if="mode === 'propose'">
        <p>只变更 {{ device.serial_no }} 的位置 {{ requirement?.position_key }}。</p>
        <label>拟生效数量<el-input v-model="quantity" inputmode="decimal" required /></label>
        <label>变更原因<el-input v-model="note" type="textarea" maxlength="2000" required /></label>
      </template>
      <template v-else-if="mode === 'allocate'">
        <p>{{ device.serial_no }} · {{ requirement?.position_key }}</p>
        <label>目标工序<select v-model="allocationTask" aria-label="目标工序" required>
          <option value="" disabled>选择未完成工序</option>
          <option v-for="task in eligibleTasks" :key="task.id" :value="String(task.id)">
            {{ task.snapshot.code }} · {{ task.snapshot.name }}
          </option>
        </select></label>
        <label>追加安装量<el-input v-model="quantity" inputmode="decimal" required /></label>
        <label>分配原因<el-input v-model="note" type="textarea" maxlength="2000" required /></label>
      </template>
      <template v-else>
        <p>申请数量 {{ change?.requested_quantity }}，原生效数量 {{ change?.before_quantity }}。</p>
        <label>审批意见<el-input v-model="note" type="textarea" maxlength="2000" required /></label>
      </template>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <div class="form-footer"><el-button :disabled="busy" @click="modalOpen = false">取消</el-button>
        <el-button native-type="submit" type="primary" :loading="busy">{{ mode === 'allocate' ? '保存分配' : mode === 'propose' ? '提交申请' : '确认审批' }}</el-button>
      </div>
    </form>
  </el-dialog>
</template>
