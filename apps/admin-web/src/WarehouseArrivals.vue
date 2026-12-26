<script setup lang="ts">
import ArrivalForm from './ArrivalForm.vue'
import '../../../packages/inventory/inventory.css'
import { ElMessage } from 'element-plus'
import { Refresh, View } from '@element-plus/icons-vue'
import WarehouseDetail from './WarehouseDetail.vue'
import { ElConfigProvider, ElDatePicker } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { arrivalQuantity, errorMessage, warehouse } from '@mes/api-client'
import type { WarehouseArrival } from '@mes/shared-types'
import { onMounted, onUnmounted, ref } from 'vue'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

const detail = ref<InstanceType<typeof WarehouseDetail>>()

const registering = ref(false)
const query = ref('')
const dates = ref<string[] | null>(null)
const rows = ref<WarehouseArrival[]>([])
const total = ref(0)
const offset = ref(0)
const loading = ref(false)
const error = ref('')
const limit = 30
const timestamp = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short' })
let request = 0

async function load(start = 0) {
  const id = ++request
  loading.value = true
  error.value = ''
  const params = new URLSearchParams({ query: query.value.trim(), offset: String(start), limit: String(limit) })
  if (dates.value?.[0] && dates.value[1]) {
    params.set('from_date', dates.value[0])
    params.set('to_date', dates.value[1])
  }
  try {
    const result = await warehouse.arrivals(params)
    if (id !== request) return
    rows.value = result.items
    total.value = result.total
    offset.value = start
  } catch (cause) {
    if (id === request) error.value = errorMessage(cause)
  } finally {
    if (id === request) loading.value = false
  }
}

function refresh() {
  if (!loading.value) void load()
}

onMounted(() => {
  refresh()
  window.addEventListener('focus', refresh)
})
onUnmounted(() => window.removeEventListener('focus', refresh))
</script>

<template>
  <section>
    <PageHeading title="到货管理" description="登记或查看到货信息和照片。到货登记不改变库存数量。">
      <el-button :icon="Refresh" :loading="loading" @click="refresh">刷新</el-button>
      <el-button type="primary" @click="registering = true">到货登记</el-button>
    </PageHeading>
    <ArrivalForm v-if="registering" @cancel="registering=false" @saved="registering=false; query=''; dates=null; ElMessage.success('到货已登记'); load()" />
    <section class="panel" aria-label="到货记录" :aria-busy="loading">
      <form class="table-toolbar" @submit.prevent="load()">
        <el-input v-model="query" class="toolbar-search" aria-label="搜索到货" maxlength="240"
          placeholder="名称、规格、供应商、单号或登记人" clearable @clear="load()" />
        <ElConfigProvider :locale="zhCn">
          <el-date-picker v-model="dates" type="daterange" start-placeholder="开始日期" end-placeholder="结束日期"
            value-format="YYYY-MM-DD" range-separator="至" @change="load()" />
        </ElConfigProvider>
        <el-button native-type="submit" type="primary" :loading="loading">查询</el-button>
        <el-button @click="query = ''; dates = null; load()">清空筛选</el-button>
      </form>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <PanelState v-if="!rows.length" :loading="loading" :title="error ? '加载失败' : '暂无到货记录'" />
      <el-table v-else :data="rows" row-key="id" class="data-table warehouse-table" @row-click="(row: WarehouseArrival) => detail?.show(row)">
        <el-table-column label="到货时间" min-width="148">
          <template #default="{ row }">{{ timestamp.format(new Date(row.created_at)) }}</template>
        </el-table-column>
        <el-table-column label="名称 / 规格" min-width="155">
          <template #default="{ row }"><strong>{{ row.name }}</strong><small>{{ row.specification }}</small></template>
        </el-table-column>
        <el-table-column label="数量" min-width="100">
          <template #default="{ row }">{{ arrivalQuantity(row) }}</template>
        </el-table-column>
        <el-table-column label="供应商 / 快递单号" min-width="150">
          <template #default="{ row }">{{ row.supplier }}<small>{{ row.tracking_number }}</small></template>
        </el-table-column>
        <el-table-column label="照片" width="98">
          <template #default="{ row }">
            <template v-if="row.photo_urls.length">
              <el-image :src="row.photo_urls[0]" :alt="row.name" :preview-src-list="row.photo_urls" fit="cover" @click.stop preview-teleported />
              × {{ row.photo_urls.length }}
            </template>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column prop="operator_name" label="登记人" width="100" />
        <el-table-column prop="note" label="备注" min-width="145" />
        <el-table-column label="操作" fixed="right" width="90">
          <template #default="{ row }">
            <el-button link type="primary" :icon="View" @click.stop="detail?.show(row)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="total" class="table-footer">
        <span>共 {{ total }} 条</span>
        <div class="actions">
          <el-button :disabled="loading || !offset" @click="load(offset - limit)">上一页</el-button>
          <el-button :disabled="loading || offset + limit >= total" @click="load(offset + limit)">下一页</el-button>
        </div>
      </div>
    </section>
    <WarehouseDetail ref="detail" />
  </section>
</template>

<style scoped>
small { display: block; color: #596d86; }
.el-image { width: 42px; height: 42px; border-radius: 6px; vertical-align: middle; }
</style>
