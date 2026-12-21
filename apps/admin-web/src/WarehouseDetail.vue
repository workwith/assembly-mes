<script setup lang="ts">
import { errorMessage, warehouseDetails, type WarehouseDetails } from '@mes/api-client'
import type { WarehouseArrival, WarehouseStock } from '@mes/shared-types'
import { ref } from 'vue'

const open = ref(false)
const detail = ref<WarehouseDetails>()
const error = ref('')
const title = ref('')
let request = 0

async function show(row: WarehouseArrival | WarehouseStock) {
  const id = ++request
  title.value = 'photo_urls' in row ? '到货详情' : '备件详情'
  open.value = true
  detail.value = undefined
  error.value = ''
  try {
    const result = await warehouseDetails(row)
    if (id === request) detail.value = result
  } catch (cause) {
    if (id === request) error.value = errorMessage(cause)
  }
}

defineExpose({ show })
</script>

<template>
  <el-drawer v-model="open" :title="title" size="min(100%, 500px)" destroy-on-close>
    <el-alert v-if="error" type="error" :title="error" :closable="false" />
    <section v-else-if="detail">
      <h2>{{ detail.name }}</h2>
      <div v-if="detail.photos.length" class="gallery">
        <el-image v-for="(url, i) in detail.photos" :key="url" :src="url" :alt="detail.name + ' 照片 ' + (i+1)"
          fit="cover" :preview-src-list="detail.photos" :initial-index="i" preview-teleported />
      </div>
      <p v-else>暂无照片</p>
      <dl>
        <div v-for="(value, label) in detail.fields" :key="label">
          <dt>{{ label }}</dt><dd>{{ value === '' || value == null ? '—' : value }}</dd>
        </div>
      </dl>
    </section>
    <el-skeleton v-else animated :rows="6" />
  </el-drawer>
</template>

<style scoped>
section { overflow-wrap: anywhere; }
h2 { font-size: 20px; margin: 0 0 16px; }
.gallery { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.el-image { width: 100%; aspect-ratio: 1; border-radius: 10px; }
dl > div { display: grid; grid-template-columns: 6rem 1fr; padding: 12px 0; border-bottom: 1px solid var(--border, #e4eaf1); }
dt, p { color: #62738b; }
dd { margin: 0; white-space: pre-wrap; }
</style>
