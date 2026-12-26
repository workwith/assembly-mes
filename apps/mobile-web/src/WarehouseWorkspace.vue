<script setup lang="ts">
import { arrivalQuantity, errorMessage, stockLocation, stockName, warehouse, warehouseDetails, type WarehouseDetails } from '@mes/api-client'
import type { WarehouseArrival, WarehouseCategory, WarehouseStock } from '@mes/shared-types'
import { defineAsyncComponent, ref } from 'vue'
import { Popup as VanPopup, showImagePreview } from 'vant'
import AssemblyDiagram from './AssemblyDiagram.vue'
import WarehouseForm from './WarehouseForm.vue'

const InventoryPanel = defineAsyncComponent(() => import('../../../packages/inventory/InventoryPanel.vue'))
type Page = 'materials' | 'in' | 'out' | 'history' | 'home' | 'stock' | 'arrivals' | 'register' | 'edit'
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
const submitted = ref<WarehouseArrival>()
const open = ref(false)
const details = ref<WarehouseDetails>()
const detailError = ref('')
let detailRequest = 0

async function show(row: WarehouseStock | WarehouseArrival) {
  const id = ++detailRequest
  open.value = true
  details.value = undefined
  detailError.value = ''
  try {
    const result = await warehouseDetails(row)
    if (id === detailRequest) details.value = result
  } catch (cause) {
    if (id === detailRequest) detailError.value = errorMessage(cause)
  }
}

function saved(record?: WarehouseArrival) {
  navigate(record ? 'arrivals' : 'stock')
  submitted.value = record
  if (record) records.value = [record]
}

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
  submitted.value = undefined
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
        <h2>库存业务</h2>
        <div class="inv-grid">
          <van-button block type="primary" @click="navigate('in')">入库登记</van-button>
          <van-button block @click="navigate('out')">出库登记</van-button>
          <van-button block @click="navigate('history')">出入库流水</van-button>
          <van-button block @click="navigate('materials')">物料中心</van-button>
        </div>
      </section>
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
    <template v-else-if="page === 'materials' || page === 'in' || page === 'out' || page === 'history'">
      <button class="back-control" @click="navigate('home')">‹ 返回库房工作台</button>
      <InventoryPanel :key="page" :mode="page" />
    </template>
    <WarehouseForm v-else-if="page === 'edit' || page === 'register'" :arrival="page === 'register'" :row="current"
      @cancel="navigate(current ? 'stock' : 'home')" @saved="saved" />
    <template v-else>
      <button class="back-control" @click="navigate('home')">‹ 返回库房工作台</button>
      <h1>{{ page === 'stock' ? '库存查询' : '到货记录' }}</h1>
      <button v-if="submitted" class="receipt" @click="show(submitted)">
        <span>已登记 #{{ submitted.id }} · 库存未变</span><b>查看详情 ›</b>
      </button>
      <form class="search" @submit.prevent="submitted = undefined; load()">
        <input v-model="query" type="search" aria-label="关键词" maxlength="240" @input="next = total = 0"
          :placeholder="page === 'stock' ? '名称、规格或编号' : '名称、规格、供应商、单号或登记人'" />
        <van-button native-type="submit" type="primary" :loading="loading">查询</van-button>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-else-if="!loading && !stock.length && !records.length" class="muted">暂无匹配记录</p>
      <article v-for="row in stock" :key="row.id" class="card item" @click="show(row)">
        <button v-if="row.photo_url" class="thumb" @click.stop="showImagePreview([row.photo_url])">
          <img :src="row.photo_url" :alt="stockName(row)" />
        </button>
        <div>
          <h2>{{ stockName(row) }}</h2>
          <small>{{ categories.find(c => c.id === row.category_id)?.name || '未分类' }} {{ row.specification }}</small>
          <p>{{ stockLocation(row) }}</p>
          <strong>库存 {{ row.quantity }} {{ row.unit }}　{{ row.code }}</strong>
        </div>
        <aside>
          <van-button size="small" plain type="primary" @click.stop="show(row)">查看</van-button>
          <van-button size="small" plain @click.stop="navigate('edit', row)">编辑</van-button>
        </aside>
      </article>
      <article v-for="record in records" :key="record.id" class="card" @click="show(record)">
        <div class="record-heading">
          <h2>{{ record.name }}</h2>
          <van-button size="small" plain type="primary" @click.stop="show(record)">查看</van-button>
        </div>
        <p>{{ record.specification }} {{ arrivalQuantity(record) }}</p>
        <p v-if="record.supplier">供应商　{{ record.supplier }}</p>
        <p v-if="record.tracking_number">快递单号　{{ record.tracking_number }}</p>
        <p v-if="record.note">{{ record.note }}</p>
        <button v-for="(url, index) in record.photo_urls" :key="url" class="thumb"
          @click.stop="showImagePreview({ images: record.photo_urls, startPosition: index })">
          <img :src="url" :alt="record.name + ' 到货照片 ' + (index + 1)" />
        </button>
        <small>{{ record.operator_name }} · {{ new Date(record.created_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }}</small>
      </article>
      <van-button v-if="next && next < total" :loading="loading" block @click="load(true)">加载更多</van-button>
    </template>
    <van-popup v-model:show="open" position="bottom" round closeable safe-area-inset-bottom>
      <div class="detail" role="dialog" aria-label="库房详情">
        <p v-if="detailError" class="error" role="alert">{{ detailError }}</p>
        <p v-else-if="!details">正在读取…</p>
        <template v-else>
          <h2>{{ details.title }}</h2>
          <h3>{{ details.name }}</h3>
          <button v-for="(url, index) in details.photos" :key="url" class="thumb"
            @click="showImagePreview({ images: details.photos, startPosition: index })">
            <img :src="url" :alt="'照片 ' + (index + 1)" />
          </button>
          <p v-if="!details.photos.length" class="muted">暂无照片</p>
          <dl>
            <div v-for="(value, label) in details.fields" :key="label">
              <dt>{{ label }}</dt><dd>{{ value === '' || value == null ? '—' : value }}</dd>
            </div>
          </dl>
        </template>
        <van-button block @click="open = false">关闭详情</van-button>
      </div>
    </van-popup>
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
.record-heading, .receipt { display: flex; gap: .75rem; align-items: center; justify-content: space-between; }
.receipt { width: 100%; margin-bottom: 1rem; background: #def5ea; color: #12644b; font: inherit; font-size: 14px; border: 0; border-radius: 12px; padding: 14px; }
.item aside { display: grid; gap: .4rem; }
.record-heading .van-button, .item aside .van-button { flex: none; min-width: 56px; min-height: 44px; }
.detail { max-height: 85dvh; overflow-y: auto; padding: 22px 20px; }
.detail img { width: 80px; height: 80px; }
.detail dl > div { display: grid; grid-template-columns: 5.5rem minmax(0, 1fr); border-bottom: 1px solid var(--mobile-border); padding-block: .65rem; }
.detail dt { color: var(--mobile-muted); }
.detail dd { margin: 0; white-space: pre-wrap; }
</style>
