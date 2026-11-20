<script setup lang="ts">
import { Refresh, Search } from '@element-plus/icons-vue'
import { api, errorMessage } from '@mes/api-client'
import type { AuditEvent } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import { auditLabels, displayTime, targetLabels } from './AuditEventLabels'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

const events = ref<AuditEvent[]>([])
const busy = ref(false)
const error = ref('')
const more = ref(false)
const loaded = ref(false)
const search = ref('')
const selected = ref<AuditEvent>()
const drawerOpen = ref(false)
const filtered = computed(() => {
  const value = search.value.trim().toLowerCase()
  return events.value.filter(event => [
    auditLabels[event.action] ?? event.action, targetLabels[event.target_type] ?? event.target_type,
    String(event.actor_id ?? '系统'), String(event.target_id ?? ''),
  ].some(text => text.toLowerCase().includes(value)))
})

async function load(before?: number) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const page = await api.audit(before)
    events.value = before ? [...events.value, ...page] : page
    more.value = page.length === 50
    loaded.value = true
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function showDetail(event: AuditEvent) {
  selected.value = event
  drawerOpen.value = true
}
onMounted(() => load())
</script>

<template>
  <section>
    <PageHeading title="审计记录" description="查看账号、权限和 BOM 版本的关键操作。">
      <el-button :icon="Refresh" :loading="busy" @click="load()">刷新</el-button>
    </PageHeading>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
    <section class="panel" aria-label="操作记录列表">
      <div class="table-toolbar">
        <el-input v-model="search" class="toolbar-search" :prefix-icon="Search" aria-label="搜索审计记录"
          placeholder="搜索操作、目标或操作人 ID" clearable />
      </div>
      <PanelState v-if="!loaded || !filtered.length" :loading="busy && !loaded"
        :title="!loaded && error ? '无法读取审计记录' : events.length ? '没有匹配的记录' : '暂无审计记录'" />
      <el-table v-else :data="filtered" row-key="id" class="data-table">
        <el-table-column label="时间" min-width="170">
          <template #default="{ row }"><time :datetime="row.created_at">{{ displayTime(row.created_at) }}</time></template>
        </el-table-column>
        <el-table-column label="操作" min-width="145">
          <template #default="{ row }"><strong>{{ auditLabels[row.action] ?? row.action }}</strong></template>
        </el-table-column>
        <el-table-column label="操作人 ID" min-width="100">
          <template #default="{ row }">{{ row.actor_id ?? '系统' }}</template>
        </el-table-column>
        <el-table-column label="目标" min-width="120">
          <template #default="{ row }">{{ targetLabels[row.target_type] ?? row.target_type }} #{{ row.target_id }}</template>
        </el-table-column>
        <el-table-column label="详情" width="90">
          <template #default="{ row }"><el-button link type="primary" @click="showDetail(row)">查看</el-button></template>
        </el-table-column>
      </el-table>
      <footer v-if="loaded" class="table-footer">
        <span>显示 {{ filtered.length }} 条 · 已加载 {{ events.length }} 条</span>
        <el-button v-if="more" size="small" :loading="busy" @click="load(events.at(-1)?.id)">加载更多</el-button>
      </footer>
    </section>
    <el-drawer v-model="drawerOpen" title="审计详情" size="min(100%, 520px)" destroy-on-close>
      <template v-if="selected">
        <dl class="key-values">
          <dt>操作</dt><dd>{{ auditLabels[selected.action] ?? selected.action }}</dd>
          <dt>时间</dt><dd>{{ displayTime(selected.created_at) }}</dd>
          <dt>操作人 ID</dt><dd>{{ selected.actor_id ?? '系统' }}</dd>
          <dt>目标</dt><dd>{{ targetLabels[selected.target_type] ?? selected.target_type }} #{{ selected.target_id }}</dd>
        </dl>
        <h3>记录内容</h3>
        <pre class="audit-detail">{{ JSON.stringify(selected.detail, null, 2) }}</pre>
      </template>
    </el-drawer>
  </section>
</template>
