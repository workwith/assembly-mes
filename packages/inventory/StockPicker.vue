<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { errorMessage, stockLocation, stockName, warehouse } from '@mes/api-client'
import type { WarehouseStock } from '@mes/shared-types'
defineProps<{unlinked?: boolean; disabled?: boolean}>()
defineEmits<{select:[row:WarehouseStock]}>()
const query = ref('')
const rows = ref<WarehouseStock[]>([])
const error = ref('')
const busy = ref(false)
const more = ref(false)
async function search(next = false) {
  busy.value = true
  error.value = ''
  if (!next) rows.value = []
  try {
    const params = new URLSearchParams({query:query.value, limit:'20', offset:String(rows.value.length)})
    const result = await warehouse.stock(params)
    rows.value.push(...result.items)
    more.value = rows.value.length < result.total
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
onMounted(() => search())
</script>
<template>
  <form class="inv-row" @submit.prevent="search()">
    <input v-model="query" type="search" aria-label="搜索库存" placeholder="编码、名称、图号、规格" :disabled="busy" @input="more = false">
    <button :disabled="busy">搜索</button>
  </form>
  <p v-if="error" role="alert">{{ error }}</p>
  <p v-if="busy">正在查询…</p>
  <p v-else-if="!rows.length">暂无库存记录，请先在物料中心建立库位或新增备件。</p>
  <div class="inv-scroll" style="max-height:42vh">
    <button v-for="r in rows" :key="r.id" class="inv-result" :disabled="disabled || (unlinked && !!r.catalog_id)" @click="$emit('select',r)">
      <span>{{ stockName(r) }} · {{ r.code || '#' + r.id }}
        <small>{{ r.specification }}　{{ stockLocation(r) }}</small></span>
      <b>{{ r.quantity }} {{ r.unit }} {{ unlinked && r.catalog_id ? '已关联' : '＋' }}</b>
    </button>
    <button v-if="more" :disabled="busy" @click="search(true)">加载更多</button>
  </div>
</template>
