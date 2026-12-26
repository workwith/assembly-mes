<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { inventory, errorMessage } from '@mes/api-client'
import type { InventoryDocument } from '@mes/shared-types'
defineEmits<{view:[doc:InventoryDocument]}>()
const rows = ref<InventoryDocument[]>([])
const more = ref(false)
const query = ref('')
const kind = ref('')
const error = ref('')
const busy = ref(false)
async function load(next = false) {
  busy.value = true
  error.value = ''
  if (!next) rows.value = []
  try {
    const params = new URLSearchParams({query:query.value, kind:kind.value})
    if (next) params.set('before', String(rows.value.at(-1)?.id))
    const data = await inventory.documents(params)
    rows.value.push(...data.items)
    more.value = data.more
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
onMounted(() => load())
</script>
<template>
  <section class="inv-sheet">
    <form class="inv-row" @submit.prevent="load()">
      <select v-model="kind" aria-label="单据类型" :disabled="busy" @change="load()">
        <option value="">全部单据</option><option value="in">入库</option><option value="out">出库</option>
        <option value="opening">期初</option><option value="adjust">调整</option>
      </select>
      <input v-model="query" :disabled="busy" type="search" placeholder="单号、物料、经办人、库位" @input="more = false">
      <button class="primary" :disabled="busy">查询</button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="busy">正在查询…</p>
    <p v-else-if="!rows.length">没有匹配的单据</p>
    <button v-for="d in rows" :key="d.id" class="inv-result" @click="$emit('view',d)">
      <span><b>{{ d.number }}</b>　{{ d.reason }} · {{ d.lines.length }} 行
        <small>{{ d.lines[0].name || '#' + d.lines[0].stock_id }}　{{ d.reference }}</small></span>
      <span>{{ d.operator }}　{{ new Date(d.time).toLocaleString('zh-CN') }} ›</span>
    </button>
    <button v-if="more" :disabled="busy" @click="load(true)">查看更多</button>
  </section>
</template>
