<script setup lang="ts">
import { Box, Collection, Document, Operation, Refresh, Right, User } from '@element-plus/icons-vue'
import { api, bom, production } from '@mes/api-client'
import type { ProductionOverview } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import IssueSchedule from './IssueSchedule.vue'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'
import './workbench.css'

const props = defineProps<{ name: string, canBom: boolean, canProduce: boolean }>()
const emit = defineEmits<{ navigate: ['personnel' | 'bom' | 'production'] }>()
const modelCount = ref<number | null>(null)
const teamCount = ref<number | null>(null)
const metrics = ref<ProductionOverview>()
const schedule = ref<InstanceType<typeof IssueSchedule>>()
const busy = ref(false)
const failed = ref(false)
const shortcuts = computed(() => [
  ...(props.canProduce ? [{ page: 'production' as const, title: '生产工单', description: '查看工单与设备任务', icon: Document }] : []),
  ...(props.canBom ? [{ page: 'bom' as const, title: 'BOM 管理', description: modelCount.value == null ? '装配结构与版本' : `${modelCount.value} 个产品型号`, icon: Collection }] : []),
  { page: 'personnel' as const, title: '人员管理', description: teamCount.value == null ? '账号、角色与班组' : `${teamCount.value} 个生产班组`, icon: User },
])
const charts = computed(() => {
  const data = metrics.value
  if (!data) return []
  return [
    { label: '工单状态', icon: Document, values: [
      { name: '草稿', value: data.draft_orders, color: 'pending' },
      { name: '已下达', value: data.issued_orders, color: 'active' },
      { name: '暂停', value: data.paused_orders, color: 'pause' },
      { name: '关闭', value: data.closed_orders, color: 'closed' },
    ] },
    { label: '设备装配', icon: Box, values: [
      { name: '未开始', value: data.pending_units, color: 'pending' },
      { name: '进行中', value: data.active_units, color: 'active' },
      { name: '已完成', value: data.completed_units, color: 'done' },
    ] },
    { label: '工序进度', icon: Operation, values: [
      { name: '待开始', value: data.pending_tasks, color: 'pending' },
      { name: '进行中', value: data.active_tasks, color: 'active' },
      { name: '已完成', value: data.completed_tasks, color: 'done' },
    ] },
  ].map(chart => ({ ...chart, total: chart.values.reduce((sum, item) => sum + item.value, 0) }))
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
    <div class="workbench-intro">
      <PageHeading title="工作台" :description="`你好，${name}。在这里查看生产进度和问题排期。`">
        <el-button :icon="Refresh" :loading="busy" @click="load(true)">刷新</el-button>
      </PageHeading>
    </div>
    <el-alert v-if="failed" title="部分工作台数据加载失败" type="warning" show-icon :closable="false" />
    <section v-if="canProduce" class="workbench-section" aria-label="生产进度">
      <div class="workbench-section-heading"><h2>生产进度</h2><span>全部工单</span></div>
      <PanelState v-if="!metrics" class="panel" :loading="busy" :title="failed ? '无法读取生产进度' : '暂无生产进度数据'" />
      <div v-else class="panel production-overview">
        <article v-for="chart in charts" :key="chart.label" class="metric-chart" :aria-label="chart.label">
          <header><span class="overview-icon" aria-hidden="true"><el-icon><component :is="chart.icon" /></el-icon></span>
            <h3>{{ chart.label }}</h3></header>
          <strong class="metric-total">{{ chart.total }}</strong>
          <div class="metric-track" aria-hidden="true">
            <span v-for="item in chart.values.filter(option => option.value)" :key="item.name"
              :class="item.color" :style="{ flexGrow: item.value }" />
          </div>
          <ul class="metric-legend">
            <li v-for="item in chart.values" :key="item.name">
              <i :class="item.color" aria-hidden="true" /><span>{{ item.name }}</span><b>{{ item.value }}</b>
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
