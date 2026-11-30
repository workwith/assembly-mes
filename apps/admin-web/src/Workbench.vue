<script setup lang="ts">
import { Box, Collection, Document, Operation, Refresh, Right, User } from '@element-plus/icons-vue'
import { api, bom, production } from '@mes/api-client'
import type { ProductionOverview } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import IssueSchedule from './IssueSchedule.vue'
import PanelState from './PanelState.vue'
import './workbench.css'

const props = defineProps<{ canBom: boolean, canProduce: boolean }>()
const emit = defineEmits<{ navigate: ['personnel' | 'bom' | 'production'] }>()
const modelCount = ref<number | null>(null)
const teamCount = ref<number | null>(null)
const metrics = ref<ProductionOverview>()
const schedule = ref<InstanceType<typeof IssueSchedule>>()
const busy = ref(false)
const failed = ref(false)
const countFormat = new Intl.NumberFormat('zh-CN')
const percentFormat = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 })
const shortcuts = computed(() => [
  ...(props.canProduce ? [{ page: 'production' as const, title: '生产工单', description: '查看工单与设备任务', icon: Document }] : []),
  ...(props.canBom ? [{ page: 'bom' as const, title: 'BOM 管理', description: modelCount.value == null ? '装配结构与版本' : `${modelCount.value} 个产品型号`, icon: Collection }] : []),
  { page: 'personnel' as const, title: '人员管理', description: teamCount.value == null ? '账号、角色与班组' : `${teamCount.value} 个生产班组`, icon: User },
])
const charts = computed(() => {
  const data = metrics.value
  if (!data) return []
  return [
    { kind: 'orders', label: '工单状态', icon: Document, values: [
      { name: '草稿', value: data.draft_orders, color: 'pending' },
      { name: '已下达', value: data.issued_orders, color: 'active' },
      { name: '暂停', value: data.paused_orders, color: 'pause' },
      { name: '关闭', value: data.closed_orders, color: 'closed' },
    ] },
    { kind: 'devices', label: '设备装配', icon: Box, values: [
      { name: '未开始', value: data.pending_units, color: 'pending' },
      { name: '进行中', value: data.active_units, color: 'active' },
      { name: '已完成', value: data.completed_units, color: 'done' },
    ] },
    { kind: 'tasks', label: '工序进度', icon: Operation, values: [
      { name: '待开始', value: data.pending_tasks, color: 'pending' },
      { name: '进行中', value: data.active_tasks, color: 'active' },
      { name: '已完成', value: data.completed_tasks, color: 'done' },
    ] },
  ].map(chart => {
    const total = chart.values.reduce((sum, item) => sum + item.value, 0)
    const completed = chart.values.find(item => item.color === 'done')?.value ?? 0
    const rate = total ? completed / total : 0
    return { ...chart, total, rate, percentage: total ? percentFormat.format(rate) : '—' }
  })
})

const orderSegments = computed(() => {
  const chart = charts.value.find(chart => chart.kind === 'orders')
  if (!chart?.total) return 'var(--chart-track)'
  let start = 0
  return chart.values.filter(item => item.value > 0).map(item => {
    const end = start + 100 * item.value / chart.total
    const segment = `var(--chart-${item.color}) ${start}% ${end}%`
    start = end
    return segment
  }).join(', ')
})

async function load(refreshIssues = false) {
  if (busy.value) return
  busy.value = true
  failed.value = false
  const [models, teams, overview] = await Promise.allSettled([
    props.canBom ? bom.models() : Promise.resolve([]),
    api.teams(),
    props.canProduce ? production.overview() : Promise.resolve(undefined),
    refreshIssues ? schedule.value?.reload() : undefined,
  ])
  modelCount.value = models.status === 'fulfilled' ? models.value.length : null
  teamCount.value = teams.status === 'fulfilled' ? teams.value.length : null
  if (overview.status === 'fulfilled') metrics.value = overview.value
  failed.value = [models, teams, overview].some(result => result.status === 'rejected')
  busy.value = false
}
onMounted(() => load())
</script>

<template>
  <section class="workbench">
    <header class="workbench-section-heading">
      <h1>{{ canProduce ? '生产进度' : '常用功能' }}</h1>
      <div class="workbench-heading-actions">
        <span v-if="canProduce">全部工单</span>
        <el-button circle :icon="Refresh" :loading="busy" aria-label="刷新" title="刷新" @click="load(true)" />
      </div>
    </header>
    <el-alert v-if="failed" title="部分工作台数据加载失败" type="warning" show-icon :closable="false" />
    <section v-if="canProduce" class="workbench-section" aria-label="生产进度">
      <PanelState v-if="!metrics" class="panel" :loading="busy" :title="failed ? '无法读取生产进度' : '暂无生产进度数据'" />
      <div v-else class="production-overview">
        <article v-for="chart in charts" :key="chart.kind" class="panel metric-chart" :data-chart="chart.kind" :aria-label="chart.label">
          <header><span class="overview-icon" aria-hidden="true"><el-icon><component :is="chart.icon" /></el-icon></span>
            <h3>{{ chart.label }}</h3></header>
          <div class="metric-summary">
            <div v-if="chart.kind === 'orders'" class="chart-dial order-dial" :style="{ '--order-segments': orderSegments }">
              <div class="dial-content"><strong>{{ countFormat.format(chart.total) }}</strong><span>工单总数</span></div>
            </div>
            <template v-else-if="chart.kind === 'devices'">
              <div class="device-rate"><strong>{{ chart.percentage }}</strong><span>设备完成率</span></div>
              <p class="metric-caption">共 {{ countFormat.format(chart.total) }} 台设备</p>
            </template>
            <div v-else class="chart-dial task-dial" :style="{ '--task-sweep': `${chart.rate * 270}deg` }">
              <div class="dial-content"><strong>{{ chart.percentage }}</strong><span>工序完成率</span></div>
              <p class="metric-caption">共 {{ countFormat.format(chart.total) }} 道工序</p>
            </div>
          </div>
          <ul class="metric-legend">
            <li v-for="item in chart.values" :key="item.name" :class="item.color">
              <i aria-hidden="true" /><span>{{ item.name }}</span><b>{{ countFormat.format(item.value) }}</b>
              <span v-if="chart.kind === 'devices'" class="device-meter" aria-hidden="true">
                <span :style="{ '--bar-width': `${chart.total ? item.value / chart.total * 100 : 0}%` }" />
              </span>
            </li>
          </ul>
        </article>
      </div>
    </section>

    <IssueSchedule v-if="canProduce" ref="schedule" />

    <section aria-label="常用功能" class="shortcut-grid">
      <button v-for="item in shortcuts" :key="item.page" class="shortcut" @click="emit('navigate', item.page)">
        <span class="overview-icon"><el-icon><component :is="item.icon" /></el-icon></span>
        <span class="shortcut-copy"><strong>{{ item.title }}</strong><small>{{ item.description }}</small></span>
        <el-icon class="shortcut-arrow"><Right /></el-icon>
      </button>
    </section>
  </section>
</template>
