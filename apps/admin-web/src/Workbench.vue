<script setup lang="ts">
import { Box, Clock, Collection, Right, User } from '@element-plus/icons-vue'
import { api, bom } from '@mes/api-client'
import type { AuditEvent } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import { auditLabels, displayTime, targetLabels } from './AuditEventLabels'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

const props = defineProps<{ name: string, canBom: boolean, canAudit: boolean }>()
const emit = defineEmits<{ navigate: ['personnel' | 'bom' | 'audit'] }>()
const modelCount = ref<number | null>(null)
const teamCount = ref<number | null>(null)
const events = ref<AuditEvent[]>([])
const activityFailed = ref(false)
const busy = ref(false)
const failed = ref(false)
const shortcuts = computed(() => [
  ...(props.canBom ? [{ page: 'bom' as const, title: 'BOM 管理', description: '导入工作簿，查看装配结构和版本', icon: Collection }] : []),
  { page: 'personnel' as const, title: '人员管理', description: '管理账号、角色与生产班组', icon: User },
  ...(props.canAudit ? [{ page: 'audit' as const, title: '审计记录', description: '按时间追踪重要操作', icon: Clock }] : []),
])

async function load() {
  busy.value = true
  failed.value = false
  activityFailed.value = false
  const [models, teams, activity] = await Promise.allSettled([
    props.canBom ? bom.models() : Promise.resolve([]),
    api.teams(),
    props.canAudit ? api.audit() : Promise.resolve([]),
  ])
  modelCount.value = models.status === 'fulfilled' ? models.value.length : null
  teamCount.value = teams.status === 'fulfilled' ? teams.value.length : null
  events.value = activity.status === 'fulfilled' ? activity.value.slice(0, 5) : []
  activityFailed.value = activity.status === 'rejected'
  failed.value = [models, teams, activity].some(result => result.status === 'rejected')
  busy.value = false
}
onMounted(load)
</script>

<template>
  <section class="workbench">
    <PageHeading title="工作台" :description="`你好，${name}。在此进入装配资料和系统管理。`">
      <el-button :loading="busy" @click="load">刷新</el-button>
    </PageHeading>
    <el-alert v-if="failed" title="部分工作台数据加载失败" type="warning" show-icon :closable="false" />
    <div class="overview-grid">
      <div v-if="canBom" class="panel overview-card">
        <span class="overview-icon"><el-icon><Box /></el-icon></span>
        <div><p>产品型号</p><strong>{{ busy ? '…' : modelCount ?? '—' }}</strong></div>
      </div>
      <div class="panel overview-card">
        <span class="overview-icon teal"><el-icon><User /></el-icon></span>
        <div><p>生产班组</p><strong>{{ busy ? '…' : teamCount ?? '—' }}</strong></div>
      </div>
    </div>
    <section aria-label="常用功能" class="shortcut-grid">
      <button v-for="item in shortcuts" :key="item.page" class="panel shortcut" @click="emit('navigate', item.page)">
        <span class="overview-icon"><el-icon><component :is="item.icon" /></el-icon></span>
        <span class="shortcut-copy"><strong>{{ item.title }}</strong><small>{{ item.description }}</small></span>
        <el-icon class="shortcut-arrow"><Right /></el-icon>
      </button>
    </section>
    <section v-if="canAudit" class="panel activity-panel" aria-label="最近操作">
      <div class="panel-heading"><h2>最近操作</h2><el-button link type="primary" @click="emit('navigate', 'audit')">查看审计记录</el-button></div>
      <PanelState v-if="busy || !events.length" :loading="busy" :title="activityFailed ? '无法读取审计记录' : '暂无操作记录'" />
      <ul v-else class="activity-list">
        <li v-for="item in events" :key="item.id">
          <span class="activity-dot" aria-hidden="true"></span>
          <div><strong>{{ auditLabels[item.action] ?? item.action }}</strong><small>{{ targetLabels[item.target_type] ?? item.target_type }} #{{ item.target_id }}</small></div>
          <time :datetime="item.created_at">{{ displayTime(item.created_at) }}</time>
        </li>
      </ul>
    </section>
  </section>
</template>
