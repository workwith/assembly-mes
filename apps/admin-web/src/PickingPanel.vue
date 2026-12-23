<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { errorMessage, groupPicks, picking } from '@mes/api-client'
import type { PickLine, PickOptions } from '@mes/shared-types'
import PageHeading from './PageHeading.vue'

const orders = ref<PickOptions['orders']>([])
const order = ref<number>()
const rows = ref<PickLine[]>([])
const device = ref('')
const search = ref('')
const shortOnly = ref(false)
const selectedGroup = ref('')
const latestFirst = ref(false)
const busy = ref(false)
const exporting = ref(false)
const error = ref('')
const scoped = computed(() => rows.value.filter(r => !r.option && (!device.value || r.device === device.value)))
const groups = computed(() => groupPicks(scoped.value.filter(r =>
  (!shortOnly.value || Number(r.shortage)) && [r.name, r.code, r.spec, r.config, r.position].join(' ')
    .toLowerCase().includes(search.value.trim().toLowerCase()))))

const tableRows = computed(() => {
  const result = groups.value.map(group => {
    const latest = group.lines.map(line => line.history.at(-1))
      .reduce((last, event) => (event?.id ?? 0) > (last?.id ?? 0) ? event : last)
    return { ...group, latest }
  })
  return latestFirst.value ? result.sort((a, b) => (b.latest?.id ?? 0) - (a.latest?.id ?? 0)) : result
})
const detail = computed(() => tableRows.value.find(row => row.part.group === selectedGroup.value))
const records = computed(() => detail.value?.lines.flatMap(line =>
  line.history.map(event => ({ line, event }))).sort((a, b) => b.event.id - a.event.id) ?? [])

function formatTime(time: string) {
  return new Date(time).toLocaleString('zh-CN', { hour12: false })
}

async function exportBom() {
  if (!groups.value.length || exporting.value) return
  exporting.value = true
  error.value = ''
  try {
    const orderName = orders.value.find(item => item.id === order.value)?.name || order.value
    const filename = ['领料BOM', orderName, device.value].filter(Boolean).join('_')
      .replace(/[\\/:*?"<>|]/g, '_')
    const selected = groups.value
    const { downloadPickingBom } = await import('./pickingExcel')
    await downloadPickingBom(selected, filename)
  } catch (e) {
    error.value = '领料 BOM 导出失败：' + errorMessage(e)
  } finally {
    exporting.value = false
  }
}

async function load() {
  busy.value = true
  error.value = ''
  if (!selectedGroup.value) rows.value = []
  try {
    orders.value = (await picking.options()).orders
    order.value ??= orders.value[0]?.id
    if (order.value) rows.value = await picking.lines(order.value)
    if (!detail.value) selectedGroup.value = ''
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
onMounted(load)
</script>

<template>
  <PageHeading title="领料管理" description="按工单核对领料进度、现场照片和登记记录。领料不扣库存。">
    <el-button type="primary" :loading="exporting" :disabled="busy || !groups.length"
      title="按当前筛选导出，数量为应领合计" @click="exportBom">导出领料 BOM</el-button>
    <el-button :loading="busy" @click="load">刷新</el-button>
  </PageHeading>
  <el-alert v-if="error" type="error" :title="error" />
  <section class="panel">
    <div class="pick-tools">
      <el-select v-model="order" :disabled="busy" filterable placeholder="选择工单" @change="device = ''; load()">
        <el-option v-for="o in orders" :key="o.id" :value="o.id" :label="o.name" />
      </el-select>
      <el-select v-model="device" clearable filterable placeholder="全部设备">
        <el-option v-for="d in new Set(rows.map(r => r.device))" :key="d" :value="d" />
      </el-select>
      <el-input v-model="search" clearable placeholder="图号、零件、配置或位置" />
      <el-checkbox v-model="shortOnly">仅缺料</el-checkbox>
    </div>
    <div class="overview">
      <span>领齐位置 <b>{{ scoped.filter(r => Number(r.remaining) <= 0).length }} / {{ scoped.length }}</b></span>
      <span class="short">缺料位置 <b>{{ scoped.filter(r => Number(r.shortage)).length }}</b></span>
      <el-checkbox v-model="latestFirst">最新登记优先</el-checkbox>
    </div>
    <el-table class="data-table" :aria-busy="busy" :data="tableRows" empty-text="暂无匹配的领料需求" row-key="part.group">
      <el-table-column label="零件 / 图号" min-width="200">
        <template #default="{ row: { part } }">
          <div class="part">
            <el-image v-if="part.image" lazy fit="contain" :src="part.image" :preview-src-list="[part.image]" preview-teleported />
            <div><b>{{ part.whole ? '整套 · ' : '' }}{{ part.name }}</b><small>{{ part.code || '无图号' }}</small></div>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="规格 / 材质" min-width="130">
        <template #default="{ row: { part } }">{{ part.spec || part.config }} {{ part.grade }}</template>
      </el-table-column>
      <el-table-column prop="required" label="应领" />
      <el-table-column prop="picked" label="已领" />
      <el-table-column label="缺料">
        <template #default="{ row }"><b v-if="Number(row.shortage)" class="short">{{ row.shortage }}</b><span v-else>0</span></template>
      </el-table-column>
      <el-table-column prop="part.unit" label="单位" width="62" />
      <el-table-column label="最近登记" min-width="164">
        <template #default="{ row: { latest } }">
          <template v-if="latest">{{ latest.actor }} · {{ latest.kind === 'pick' ? '领取' : '缺料' }}
            <small>{{ formatTime(latest.time) }}</small>
          </template>
          <small v-else>暂无登记</small>
        </template>
      </el-table-column>
      <el-table-column label="操作" fixed="right" width="84" align="center">
        <template #default="{ row }">
          <el-button type="primary" plain size="small" @click="selectedGroup = row.part.group">查看</el-button>
        </template>
      </el-table-column>
    </el-table>
  </section>
  <el-drawer :model-value="!!detail" title="领料详情" size="min(560px, 100%)" destroy-on-close
    @close="selectedGroup = ''">
    <template v-if="detail">
      <div class="part">
        <el-image v-if="detail.part.image" fit="contain" :src="detail.part.image"
          :preview-src-list="[detail.part.image]" preview-teleported />
        <div><b>{{ detail.part.name }} · {{ detail.part.code || '无图号' }}</b>
          <small>{{ detail.part.spec || detail.part.config }} {{ detail.part.grade }}</small>
        </div>
        <el-button :loading="busy" @click="load">刷新</el-button>
      </div>
      <el-alert v-if="error" type="error" :title="error" />
      <div class="totals">
        <span>应领 <b>{{ detail.required }} {{ detail.part.unit }}</b></span>
        <span>已领 <b>{{ detail.picked }}</b></span>
        <span class="short">缺料 <b>{{ detail.shortage }}</b></span>
      </div>
      <h3>登记记录（{{ records.length }}）</h3>
      <small v-if="!records.length">暂无登记记录</small>
      <section v-for="{ line, event } in records" :key="event.id" class="record">
        <div>
          <b :class="event.kind === 'pick' ? 'picked' : 'short'">
            {{ event.kind === 'pick' ? '领取' : '缺料' }} {{ event.quantity }} {{ line.unit }}
          </b>
          <time>{{ formatTime(event.time) }}</time>
          <p>{{ line.device }} · 位置 {{ line.position }}</p>
          <p>登记人 {{ event.actor }}　同行人 {{ event.partner }}</p>
          <small v-if="event.note">{{ event.note }}</small>
        </div>
        <el-image v-if="event.photo" fit="cover" :src="event.photo" alt="登记照片"
          :preview-src-list="[event.photo]" preview-teleported />
      </section>
      <h3>设备位置（{{ detail.lines.length }}）</h3>
      <section v-for="line in detail.lines" :key="line.id" class="record">
        <div><b>{{ line.device }} · 位置 {{ line.position }}</b>
          <p>应领 {{ line.required }}　已领 {{ line.picked }}　缺料 {{ line.shortage }}</p>
          <strong v-if="Number(line.remaining) < 0" class="short">需求已调减，请核对超领</strong>
        </div>
      </section>
    </template>
  </el-drawer>
</template>

<style scoped>
.panel { padding: 16px; }
.pick-tools, .overview, .part, .totals, .record { display: flex; align-items: center; gap: 12px; }
.pick-tools, .overview, .totals { flex-wrap: wrap; }
.pick-tools > * { flex: 1 1 180px; }
.pick-tools .el-checkbox { flex: none; }
.overview { margin: 12px 0; color: var(--muted); gap: 20px; }
.overview .el-checkbox, .part .el-button { margin-left: auto; }
.part, .record { overflow-wrap: anywhere; }
.el-image { width: 46px; height: 46px; flex: none; cursor: zoom-in; border-radius: 6px; }
small, time { color: var(--muted); font-size: 13px; }
small { display: block; line-height: 1.6; white-space: pre-wrap; }
time { margin-left: 12px; }
.totals { background: var(--surface-subtle); justify-content: space-between; padding: 14px; border-radius: 8px; margin-top: 18px; }
.short { color: var(--warning); }
.picked { color: var(--success); }
h3 { margin: 22px 0 8px; font-size: 15px; }
.record { justify-content: space-between; padding: 13px 0; border-bottom: 1px solid var(--line); line-height: 1.8; }
.record .el-image { width: 76px; height: 76px; }
</style>
