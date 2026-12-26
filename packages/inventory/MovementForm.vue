<script setup lang="ts">
import { computed, ref } from 'vue'
import { ApiError, errorMessage, inventory, stockLocation, stockName, stockQuantity } from '@mes/api-client'
import type { InventoryCommand, InventoryDocument, WarehouseStock } from '@mes/shared-types'
import StockPicker from './StockPicker.vue'
import { submissionKey } from './key'

const props = defineProps<{kind:'in'|'out'}>()
const emit = defineEmits<{posted:[doc: InventoryDocument]}>()
const types = props.kind === 'in'
  ? ['采购入库','外协入库','自制件入库','其他入库']
  : ['生产领料出库','维修领用','实验领用','借用出库','报废出库','其他出库']
const reason = ref(types[0])
const reference = ref('')
const note = ref('')
const lines = ref<{stock:WarehouseStock; quantity:string}[]>([])
const error = ref('')
const busy = ref(false)
const pending = ref<InventoryCommand>()
const locked = computed(() => !!pending.value || busy.value)
const reload = ref(0)
function add(stock: WarehouseStock) {
  error.value = ''
  if (lines.value.some(l => l.stock.id === stock.id)) {
    error.value = '该库位已在单内，请直接修改本次数量。'
    return
  }
  lines.value.push({stock, quantity:''})
}
async function submit() {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    pending.value ??= {
      request_key:submissionKey(), kind:props.kind, reason:reason.value, reference:reference.value, note:note.value,
      lines:lines.value.map(({stock, quantity}) => {
        const value = stockQuantity(quantity)
        if (!(Number(value) > 0)) throw new Error('每行数量须大于零。')
        return { stock_id:stock.id, revision:stock.revision, quantity:value }
      }),
    }
    const doc = await inventory.post(pending.value)
    pending.value = undefined
    lines.value = []
    note.value = reference.value = ''
    reload.value++
    emit('posted', doc)
  } catch (e) {
    if (e instanceof ApiError && e.status < 500) {
      pending.value = undefined
      if (e.code === 'WAREHOUSE_SPARE_STALE') reload.value++
    }
    error.value = pending.value ? '提交结果待确认，请使用原单号重试，或到流水核对，勿重新开单。' : errorMessage(e)
  } finally { busy.value = false }
}
</script>
<template>
  <div class="inv-split">
    <section class="inv-sheet">
      <h2>选择物料与库位</h2>
      <p>点击加入单据。工单领料仅记录交接，正式出库才扣减库存。</p>
      <StockPicker :key="reload" :disabled="locked || lines.length >= 100" @select="add"/>
    </section>
    <form class="inv-sheet" @submit.prevent="submit">
      <h2>待过账 · {{ lines.length }} 行</h2>
      <div class="inv-grid">
        <label>业务类型<select v-model="reason" :disabled="locked"><option v-for="t in types" :key="t">{{ t }}</option></select></label>
        <label>关联单号 / 对方<input v-model="reference" maxlength="120" :disabled="locked" placeholder="工单号、供应商或领用人"></label>
      </div>
      <div v-for="(l,i) in lines" :key="l.stock.id" class="inv-item">
        <b>{{ stockName(l.stock) }} · {{ l.stock.code || '#' + l.stock.id }}　{{ l.stock.specification }}</b>
        <p>{{ stockLocation(l.stock) }} · 现存 {{ l.stock.quantity }} {{ l.stock.unit }}</p>
        <div class="inv-row">
          <input v-model="l.quantity" aria-label="本次数量" inputmode="decimal" placeholder="本次数量" maxlength="19" required :disabled="locked">
          <button type="button" :disabled="locked" @click="lines.splice(i,1)">移除</button>
        </div>
      </div>
      <label>备注<input v-model="note" maxlength="500" :disabled="locked" placeholder="选填"></label>
      <p v-if="error" role="alert">{{ error }}</p>
      <p>确认后立即{{ kind === 'in' ? '增加' : '扣减' }}库存并生成单据。</p>
      <button class="primary" style="width:100%" :disabled="!lines.length || busy">
        {{ busy ? '正在过账…' : pending ? '使用原单号重试' : kind === 'in' ? '确认入库' : '确认出库' }}
      </button>
    </form>
  </div>
</template>
