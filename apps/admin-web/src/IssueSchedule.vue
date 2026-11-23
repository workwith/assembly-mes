<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue'
import { ElConfigProvider, ElDatePicker } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { errorMessage, production } from '@mes/api-client'
import type { ProductionOrderOption, WorkOrderIssue, WorkOrderIssueUpdate } from '@mes/shared-types'
import { onMounted, ref } from 'vue'
import PanelState from './PanelState.vue'

const statuses = { pending: '待处理', in_progress: '处理中', resolved: '已解决' }
type Filter = '' | keyof typeof statuses | 'overdue'
const filter = ref<Filter>('')
const issues = ref<WorkOrderIssue[]>([])
const more = ref(false)
const loading = ref(false)
const problem = ref('')
const opened = ref(false)
const editing = ref<WorkOrderIssue>()
const options = ref<ProductionOrderOption[]>([])
const orderLoading = ref(false)
const saving = ref(false)
const formError = ref('')
const form = ref({ title: '', description: '', order_id: undefined as number | undefined,
  due_on: '', status: 'pending' as WorkOrderIssue['status'],
})
let loadId = 0
let optionsId = 0

async function reload(append = false) {
  const request = ++loadId
  loading.value = true
  problem.value = ''
  try {
    const next = await production.issues(append ? issues.value.length : 0, filter.value || undefined)
    if (request !== loadId) return
    issues.value = append ? [...issues.value, ...next] : next
    more.value = next.length === 30
  } catch (cause) {
    if (request === loadId) problem.value = errorMessage(cause)
  } finally {
    if (request === loadId) loading.value = false
  }
}

async function getOrders(query = '') {
  const request = ++optionsId
  orderLoading.value = true
  const previous = options.value.find(order => order.id === form.value.order_id)
  try {
    const found = await production.issueOrders(query.trim())
    if (request !== optionsId) return
    options.value = previous && !found.some(order => order.id === previous.id) ? [previous, ...found] : found
  } catch (cause) {
    if (request === optionsId) formError.value = errorMessage(cause)
  } finally {
    if (request === optionsId) orderLoading.value = false
  }
}

function open(issue?: WorkOrderIssue) {
  editing.value = issue
  form.value = { title: issue?.title ?? '', description: issue?.description ?? '', order_id: issue?.order_id,
    due_on: issue?.due_on ?? '', status: issue?.status ?? 'pending',
  }
  options.value = issue ? [{ id: issue.order_id, code: issue.order_code, name: issue.order_name }] : []
  formError.value = ''
  opened.value = true
  void getOrders()
}

async function save() {
  if (saving.value) return
  const { status, order_id, ...fields } = form.value
  if (!order_id || !fields.due_on || !fields.title.trim()) {
    formError.value = '请填写问题标题、关联工单和计划日期。'
    return
  }
  saving.value = true
  formError.value = ''
  try {
    const body: Omit<WorkOrderIssueUpdate, 'revision' | 'status'> = { ...fields, order_id }
    if (editing.value) await production.updateIssue(editing.value.id, { ...body, status, revision: editing.value.revision })
    else await production.createIssue(body)
    opened.value = false
    await reload()
  } catch (cause) {
    formError.value = errorMessage(cause)
  } finally {
    saving.value = false
  }
}

onMounted(() => reload())
defineExpose({ reload })
</script>

<template>
  <section class="panel issue-schedule" aria-label="问题排期">
    <div class="panel-heading">
      <h2>问题排期</h2>
      <el-button type="primary" :icon="Plus" @click="open()">登记问题</el-button>
    </div>
    <div class="table-toolbar">
      <label class="inline-filter">处理状态
        <select v-model="filter" aria-label="筛选问题状态" @change="reload()">
          <option value="">全部</option><option value="overdue">逾期</option>
          <option v-for="(name, key) in statuses" :key="key" :value="key">{{ name }}</option>
        </select>
      </label>
    </div>
    <el-alert v-if="problem" :title="problem" type="error" :closable="false" role="alert" />
    <PanelState v-if="!issues.length" :loading="loading" :title="problem ? '无法读取问题排期' : '暂无匹配的问题'" />
    <el-table v-else v-loading="loading" :data="issues" row-key="id" class="data-table">
      <el-table-column prop="title" label="问题" min-width="165" />
      <el-table-column prop="order_code" label="工单" min-width="125" />
      <el-table-column label="计划日期" min-width="130">
        <template #default="{ row }"><time :datetime="row.due_on">{{ row.due_on }}</time>
          <el-tag v-if="row.overdue" class="overdue-tag" type="danger" size="small">逾期</el-tag></template>
      </el-table-column>
      <el-table-column label="状态" width="105">
        <template #default="{ row }"><el-tag :type="row.status === 'resolved' ? 'success' : row.status === 'in_progress' ? 'primary' : 'info'">{{ statuses[row.status as keyof typeof statuses] }}</el-tag></template>
      </el-table-column>
      <el-table-column label="操作" width="90">
        <template #default="{ row }"><el-button link type="primary" @click="open(row)">编辑</el-button></template>
      </el-table-column>
    </el-table>
    <footer v-if="more" class="table-footer"><span>已加载 {{ issues.length }} 项</span>
      <el-button :disabled="loading" @click="reload(true)">加载更多</el-button></footer>

    <el-dialog v-model="opened" :title="editing ? '编辑问题' : '登记问题'" class="compact-dialog"
      :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
      <form class="edit-form" @submit.prevent="save">
        <label>问题标题<el-input v-model="form.title" maxlength="200" required /></label>
        <label>关联工单<el-select v-model="form.order_id" filterable remote :remote-method="getOrders"
          :loading="orderLoading" aria-label="关联工单" placeholder="搜索工单编号或名称">
          <el-option v-for="option in options" :key="option.id" :label="option.code + ' · ' + option.name" :value="option.id" />
        </el-select></label>
        <label for="issue-plan-date">计划日期
          <ElConfigProvider :locale="zhCn">
            <ElDatePicker id="issue-plan-date" v-model="form.due_on" aria-label="计划日期" type="date"
              placeholder="点击选择日期" format="YYYY年MM月DD日" value-format="YYYY-MM-DD"
              :editable="false" :automatic-dropdown="true" :value-on-clear="''" popper-class="issue-date-calendar" />
          </ElConfigProvider>
        </label>
        <label v-if="editing">处理状态<select v-model="form.status">
          <option v-for="(name, key) in statuses" :key="key" :value="key">{{ name }}</option>
        </select></label>
        <label>问题说明<el-input v-model="form.description" type="textarea" maxlength="2000" :rows="3" /></label>
        <el-alert v-if="formError" :title="formError" type="error" :closable="false" role="alert" />
        <div class="form-footer"><el-button :disabled="saving" @click="opened = false">取消</el-button>
          <el-button native-type="submit" type="primary" :loading="saving">保存问题</el-button></div>
      </form>
    </el-dialog>
  </section>
</template>
