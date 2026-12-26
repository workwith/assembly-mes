<script setup lang="ts">
import { ref, onMounted } from 'vue'
import type { CatalogEntry, CatalogInput, WarehouseCategory, WarehouseStock } from '@mes/shared-types'
import { errorMessage, inventory, stockLocation, stockName, warehouse } from '@mes/api-client'
import StockPicker from './StockPicker.vue'

const query = ref('')
const lookup = ref('')
const sources = ref<Awaited<ReturnType<typeof inventory.source>>>([])
const categories = ref<WarehouseCategory[]>([])
const rows = ref<CatalogEntry[]>([])
const editing = ref<CatalogInput>()
const selected = ref<CatalogEntry>()
const location = ref({rack:'',level:'',slot:''})
const linking = ref(false)
const legacy = ref<WarehouseStock>()
const error = ref('')
const message = ref('')
const more = ref(false)
const busy = ref(false)
async function run(fn:()=>Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = message.value = ''
  try { await fn() } catch(e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
async function load(next = false) {
  const result = await inventory.catalog(query.value, next ? rows.value.length : 0)
  rows.value = next ? rows.value.concat(result.items) : result.items
  more.value = result.more
}
onMounted(() => run(async () => {
  await load()
  categories.value = await warehouse.categories()
}))
function start() {
  editing.value = { name:'',code:'',drawing:'',specification:'',grade:'',unit:'件',
    category_id:null,material_id:null,sourcing:'',note:'' }
  sources.value = []
  lookup.value = error.value = message.value = ''
}
function create() {
  run(async () => {
    const entry = await inventory.create(editing.value!)
    editing.value = undefined
    query.value = entry.code
    message.value = '已建档，请添加库位或关联已有备件。'
    await load()
    selected.value = rows.value.find(r => r.id === entry.id)
  })
}
function addLocation() {
  run(async () => {
    await inventory.location(selected.value!.id, { ...location.value, stock_id:legacy.value?.id, revision:legacy.value?.revision })
    message.value = '库位已保存，库存余额未改变。'
    query.value = selected.value!.code
    close()
    await load()
  })
}
function close() {
  editing.value = selected.value = legacy.value = undefined
  error.value = ''
  linking.value = false
  location.value = { rack:'',level:'',slot:'' }
}
</script>

<template>
  <p v-if="message" class="success">{{ message }}</p>
  <p v-if="error" role="alert">{{ error }}</p>
  <section v-if="editing" class="inv-sheet">
    <h2>新增物料</h2>
    <form class="inv-row" @submit.prevent="run(async () => { sources = await inventory.source(lookup); if (!sources.length) message = '没有匹配的已发布 BOM 物料。' })">
      <input v-model="lookup" placeholder="可选 · 按已发布 BOM 图号或名称查找" maxlength="160" required>
      <button :disabled="busy">查找 BOM</button>
    </form>
    <button v-for="s in sources" :key="s.id" class="inv-result" :disabled="busy"
      @click="Object.assign(editing, {name:s.name,drawing:s.code || '',specification:s.specification || '',unit:s.unit,material_id:s.id}); sources=[]">
      #{{ s.id }} {{ s.name }} · {{ s.code }} · {{ s.specification }} · {{ s.unit }}
    </button>
    <p v-if="editing.material_id">关联 BOM 物料 #{{ editing.material_id }}，不会改写已发布版本。</p>
    <form @submit.prevent="create">
      <div class="inv-grid">
        <label>物料名称<input v-model.trim="editing.name" required maxlength="160"></label>
        <label>物料编码<input v-model.trim="editing.code" placeholder="留空自动生成" maxlength="80"></label>
        <label>图号<input v-model.trim="editing.drawing" maxlength="200"></label>
        <label>规格型号<input v-model.trim="editing.specification" maxlength="240"></label>
        <label>材质<input v-model.trim="editing.grade" maxlength="100"></label>
        <label>计量单位<input v-model.trim="editing.unit" required maxlength="30" :readonly="!!editing.material_id"></label>
        <label>物料属性<select v-model="editing.sourcing"><option value="">未指定</option>
          <option v-for="v in ['自制','外购','外协','标准件']" :key="v">{{ v }}</option></select></label>
        <label>分类<select v-model="editing.category_id"><option :value="null">未分类</option>
          <option v-for="c in categories" :key="c.id" :value="c.id">{{ c.name }}</option></select></label>
        <label>备注<input v-model="editing.note" maxlength="500"></label>
      </div>
      <div class="inv-row"><button type="button" :disabled="busy" @click="close">取消</button>
        <button class="primary" :disabled="busy">保存档案</button></div>
    </form>
  </section>
  <section v-else-if="selected" class="inv-sheet">
    <button :disabled="busy" @click="close">返回物料列表</button>
    <h2>{{ selected.code }} · {{ selected.name }}</h2>
    <p>图号 {{ selected.drawing || '—' }}　{{ selected.specification }}　{{ selected.grade }}　{{ selected.sourcing }}
      {{ categories.find(c=>c.id === selected?.category_id)?.name }}　{{ selected.note }}</p>
    <p v-if="selected.material_id">BOM 物料 #{{ selected.material_id }}</p>
    <b>总库存 {{ selected.total }} {{ selected.unit }}</b>
    <p v-for="l in selected.locations" :key="l.id">#{{ l.id }} · {{ stockLocation(l) }}　{{ l.quantity }} {{ selected.unit }}</p>
    <div class="inv-row">
      <button :disabled="busy" :class="{primary:!linking}" @click="linking=false;legacy=undefined">新增库位</button>
      <button :disabled="busy" :class="{primary:linking}" @click="linking=true">关联已有备件</button>
    </div>
    <template v-if="linking">
      <p>仅关联确认相符的备件，原数量和照片保留。关联后数量通过出入库单变更。</p>
      <StockPicker unlinked :disabled="busy" @select="legacy=$event"/>
      <p v-if="legacy">选中 #{{ legacy.id }} {{ stockName(legacy) }} · {{ stockLocation(legacy) }} · {{ legacy.quantity }} 件</p>
    </template>
    <form @submit.prevent="addLocation">
      <div v-if="!linking" class="inv-grid">
        <label>货架<input v-model.trim="location.rack" required maxlength="60"></label>
        <label>层号<input v-model.trim="location.level" maxlength="30"></label>
        <label>位号<input v-model.trim="location.slot" maxlength="30"></label>
      </div>
      <button class="primary" :disabled="busy || (linking && !legacy)">{{ linking ? '确认关联' : '保存库位' }}</button>
    </form>
  </section>
  <section v-else class="inv-sheet">
    <form class="inv-row" @submit.prevent="run(() => load())">
      <input type="search" v-model="query" placeholder="物料编码、图号、名称、规格" @input="more=false">
      <button :disabled="busy">查询</button><button type="button" class="primary" :disabled="busy" @click="start">新增物料</button>
    </form>
    <p v-if="busy">正在读取…</p>
    <p v-else-if="!rows.length">暂无匹配物料。可手动建档或从已发布 BOM 选择。</p>
    <button v-for="r in rows" :key="r.id" class="inv-result" :disabled="busy" @click="selected=r;message=''">
      <span>{{ r.name }} · {{ r.code }}<small>{{ r.drawing }}　{{ r.specification }}　{{ r.grade }}</small></span>
      <b>{{ r.total }} {{ r.unit }} · {{ r.locations.length }} 个库位 ›</b>
    </button>
    <button v-if="more" :disabled="busy" @click="run(() => load(true))">加载更多</button>
  </section>
</template>
