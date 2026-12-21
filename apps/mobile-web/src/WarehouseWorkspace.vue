<script setup lang="ts">
import { arrivalQuantity, errorMessage, stockLocation, stockName, warehouse } from '@mes/api-client'
import type { WarehouseArrival, WarehouseCategory, WarehouseStock } from '@mes/shared-types'
import { ref } from 'vue'
import { showImagePreview } from 'vant'
import AssemblyDiagram from './AssemblyDiagram.vue'
import WarehouseForm from './WarehouseForm.vue'

type Page = 'home' | 'stock' | 'arrivals' | 'register' | 'edit'
const page = ref<Page>('home')
const current = ref<WarehouseStock>()
const categories = ref<WarehouseCategory[]>([])
const stock = ref<WarehouseStock[]>([])
const records = ref<WarehouseArrival[]>([])
const query = ref('')
const loading = ref(false)
const error = ref('')
const total = ref(0)
const next = ref(0)
const limit = 20
let request = 0

async function load(more = false) {
  const id = ++request
  loading.value = true
  error.value = ''
  const offset = more ? next.value : 0
  const params = new URLSearchParams({ query: query.value.trim(), offset: String(offset), limit: String(limit) })
  try {
    if (page.value === 'stock') {
      const [result, names] = await Promise.all([warehouse.stock(params), warehouse.categories()])
      if (request !== id) return
      categories.value = names
      stock.value = more ? stock.value.concat(result.items) : result.items
      total.value = result.total
      next.value = stock.value.length
    } else {
      const result = await warehouse.arrivals(params)
      if (request !== id) return
      records.value = more ? records.value.concat(result.items) : result.items
      total.value = result.total
      next.value = records.value.length
    }
  } catch (cause) {
    if (request === id) error.value = errorMessage(cause)
  } finally {
    if (request === id) loading.value = false
  }
}

function navigate(target: Page, row?: WarehouseStock) {
  request++
  page.value = target
  current.value = row
  stock.value = []
  records.value = []
  total.value = next.value = 0
  query.value = error.value = ''
  window.scrollTo(0, 0)
  if (target === 'stock' || target === 'arrivals') void load()
}
</script>

<template>
  <section class="warehouse">
    <template v-if="page === 'home'">
      <div class="mobile-hero">
        <AssemblyDiagram class="diagram" />
        <small>装配 MES</small>
        <h1>库房工作台</h1>
      </div>
      <section class="card">
        <h2>到货管理</h2>
        <p class="muted">拍照登记到货，库存数量保持不变。</p>
        <van-button type="primary" block aria-label="到货登记" icon="photograph" @click="navigate('register')">到货登记</van-button>
        <van-button block aria-label="到货记录" icon="orders-o" @click="navigate('arrivals')">到货记录</van-button>
      </section>
      <section class="card">
        <h2>备件库存</h2>
        <van-button block aria-label="库存查询" icon="search" @click="navigate('stock')">库存查询</van-button>
        <van-button block aria-label="新增备件" icon="plus" @click="navigate('edit')">新增备件</van-button>
      </section>
    </template>
    <WarehouseForm v-else-if="page === 'edit' || page === 'register'" :arrival="page === 'register'" :row="current"
      @cancel="navigate(current ? 'stock' : 'home')" @saved="navigate(page === 'register' ? 'arrivals' : 'stock')" />
    <template v-else>
      <button class="back-control" @click="navigate('home')">‹ 返回库房工作台</button>
      <h1>{{ page === 'stock' ? '库存查询' : '到货记录' }}</h1>
      <form class="search" @submit.prevent="load()">
        <input v-model="query" type="search" aria-label="关键词" maxlength="240" @input="next = total = 0"
          :placeholder="page === 'stock' ? '名称、规格或编号' : '名称、规格、供应商、单号或登记人'" />
        <van-button native-type="submit" type="primary" :loading="loading">查询</van-button>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-else-if="!loading && !stock.length && !records.length" class="muted">暂无匹配记录</p>
      <article v-for="row in stock" :key="row.id" class="card item">
        <button v-if="row.photo_url" class="thumb" @click="showImagePreview([row.photo_url])">
          <img :src="row.photo_url" :alt="stockName(row)" />
        </button>
        <div>
          <h2>{{ stockName(row) }}</h2>
          <small>{{ categories.find(c => c.id === row.category_id)?.name || '未分类' }} {{ row.specification }}</small>
          <p>{{ stockLocation(row) }}</p>
          <strong>库存 {{ row.quantity }}</strong>
        </div>
        <van-button size="small" plain type="primary" @click="navigate('edit', row)">编辑</van-button>
      </article>
      <article v-for="record in records" :key="record.id" class="card">
        <h2>{{ record.name }}</h2>
        <p>{{ record.specification }} {{ arrivalQuantity(record) }}</p>
        <p v-if="record.supplier">供应商　{{ record.supplier }}</p>
        <p v-if="record.tracking_number">快递单号　{{ record.tracking_number }}</p>
        <p v-if="record.note">{{ record.note }}</p>
        <button v-for="(url, index) in record.photo_urls" :key="url" class="thumb"
          @click="showImagePreview({ images: record.photo_urls, startPosition: index })">
          <img :src="url" :alt="record.name + ' 到货照片 ' + (index + 1)" />
        </button>
        <small>{{ record.operator_name }} · {{ new Date(record.created_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }}</small>
      </article>
      <van-button v-if="next && next < total" :loading="loading" block @click="load(true)">加载更多</van-button>
    </template>
  </section>
</template>

<style scoped>
.warehouse { overflow-wrap: anywhere; }
h2 { font-size: 1.12rem; margin: 0; }
p { margin: .4rem 0; }
.card small { display: block; color: var(--mobile-muted); margin-top: .4rem; }
.card > .van-button { margin-top: .75rem; }
.search, .item { display: flex; align-items: center; gap: .75rem; margin-bottom: 1rem; }
.item > div, input { min-width: 0; flex: 1; }
input { font: inherit; height: 50px; padding: .65rem; border-radius: 9px; border: 1px solid var(--mobile-border); }
.item .van-button { margin: 0; min-height: 44px; }
.thumb { border: 0; padding: 0; background: transparent; margin: .35rem .35rem 0 0; }
img { width: 62px; height: 62px; object-fit: cover; border-radius: 8px; }
</style>
