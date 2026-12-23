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
const busy = ref(false)
const exporting = ref(false)
const error = ref('')
const scoped = computed(() => rows.value.filter(r => !r.option && (!device.value || r.device === device.value)))
const groups = computed(() => groupPicks(scoped.value.filter(r =>
  (!shortOnly.value || Number(r.shortage)) && [r.name, r.code, r.spec, r.config, r.position].join(' ')
    .toLowerCase().includes(search.value.trim().toLowerCase()))))

async function exportBom() {
  if (!groups.value.length || exporting.value) return
  exporting.value = true
  error.value = ''
  try {
    const orderName = orders.value.find(item => item.id === order.value)?.name || order.value
    const filename = ['领料BOM', orderName, device.value].filter(Boolean).join('_')
      .replace(/[\\/:*?"<>|]/g, '_')
    const data = groups.value.map(({ part, required }) => {
      // Excel 仅保留 15 位有效数字，超长数量以文本保存。
      const digits = required.replace('.', '').replace(/^0+|0+$/g, '')
      const quantity = digits.length > 15 ? required : Number(required)
      return [part.name, part.code, part.spec || part.config, quantity]
    })
    const { default: writeExcelFile } = await import('write-excel-file/browser')
    await writeExcelFile([
      ['名称', '图号', '规格', '数量'].map(value => ({ value, fontWeight: 'bold' as const })),
      ...data,
    ], {
      sheet: '领料BOM',
      columns: [32, 32, 40, 18].map(width => ({ width })),
    }).toFile(filename + '.xlsx')
  } catch (e) {
    error.value = '领料 BOM 导出失败：' + errorMessage(e)
  } finally {
    exporting.value = false
  }
}

async function load() {
  busy.value = true
  error.value = ''
  rows.value = []
  try {
    orders.value = (await picking.options()).orders
    order.value ??= orders.value[0]?.id
    if (order.value) rows.value = await picking.lines(order.value)
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
onMounted(load)
</script>

<template>
  <PageHeading title="领料管理" description="按工单汇总，展开查看设备、安装位置与双方登记记录。领料不扣库存。">
    <el-button type="primary" :loading="exporting" :disabled="busy || !groups.length"
      title="按当前筛选导出，数量为应领合计" @click="exportBom">导出领料 BOM</el-button>
    <el-button :loading="busy" @click="load">刷新</el-button>
  </PageHeading>
  <el-alert v-if="error" type="error" :title="error" />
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
  <p>领齐位置 {{ scoped.filter(r => Number(r.remaining) <= 0).length }} / {{ scoped.length }}
    · 缺料位置 {{ scoped.filter(r => Number(r.shortage)).length }}</p>
  <el-table :aria-busy="busy" :data="groups" empty-text="暂无匹配的领料需求" row-key="part.group">
    <el-table-column type="expand">
      <template #default="{ row }">
        <section v-for="line in row.lines" :key="line.id" class="pick-detail">
          <b>{{ line.device }} · 位置 {{ line.position }}</b>　应领 {{ line.required }}　已领 {{ line.picked }}
          {{ Number(line.remaining) < 0 ? ' · 需求已调减，请核对超领' : '' }}
          <p v-for="e in line.history" :key="e.id">
            {{ new Date(e.time).toLocaleString() }} · {{ e.actor }} 登记 / 同行 {{ e.partner }} ·
            {{ e.kind === 'pick' ? '领取' : '缺料' }} {{ e.quantity }} {{ line.unit }}　{{ e.note }}
            <el-image v-if="e.photo" :src="e.photo" :preview-src-list="[e.photo]" preview-teleported />
          </p>
        </section>
      </template>
    </el-table-column>
    <el-table-column label="零件 / 图号" min-width="210">
      <template #default="{ row: { part } }">
        <el-image v-if="part.image" lazy :src="part.image" :preview-src-list="[part.image]" preview-teleported />
        {{ part.whole ? '整套 · ' : '' }}{{ part.name }} · {{ part.code || '无图号' }}
      </template>
    </el-table-column>
    <el-table-column label="规格 / 材质" min-width="165">
      <template #default="{ row: { part } }">{{ part.spec || part.config }} {{ part.grade }}</template>
    </el-table-column>
    <el-table-column prop="required" label="应领" />
    <el-table-column prop="picked" label="已领" />
    <el-table-column prop="shortage" label="缺料" />
    <el-table-column prop="part.unit" label="单位" />
  </el-table>
</template>

<style scoped>
.pick-tools {display:flex; flex-wrap:wrap; gap:12px; margin:18px 0}
.pick-tools > * {max-width:260px}
.pick-detail {padding:12px 38px; background:#f5f8fc; border-bottom:1px solid #e1e8ef}
.el-image {width:46px; height:46px; vertical-align:middle; cursor:zoom-in}
</style>
