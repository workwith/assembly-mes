<script setup lang="ts">
import { Plus, Refresh, View } from '@element-plus/icons-vue'
import WarehouseDetail from './WarehouseDetail.vue'
import { errorMessage, stockLocation, stockName, stockQuantity, warehouse } from '@mes/api-client'
import type { WarehouseCategory, WarehouseStock, WarehouseStockInput } from '@mes/shared-types'
import { computed, onMounted, ref } from 'vue'
import PageHeading from './PageHeading.vue'
import PanelState from './PanelState.vue'

const detail = ref<InstanceType<typeof WarehouseDetail>>()

const pageSize = 30
const page = ref(1)
const total = ref(0)
const rows = ref<WarehouseStock[]>([])
const categories = ref<WarehouseCategory[]>([])
const categoryNames = computed(() => new Map(categories.value.map(category => [category.id, category.name])))
const query = ref('')
const rackFilter = ref('')
const categoryFilter = ref<number>()
const loading = ref(false)
const listError = ref('')
const categoryError = ref('')
const open = ref(false)
const editing = ref<WarehouseStock>()
const formError = ref('')
const saving = ref(false)
const categorySaving = ref(false)
const newCategory = ref('')
const replacement = ref<File>()
const quantity = ref('')
const fields = ref<Omit<WarehouseStockInput, 'quantity' | 'category_id'> & { category_id?: number | null }>({
  name: '', specification: '', rack: '', level: '', slot: '',
})
let listRequest = 0

async function load(target = 1) {
  const request = ++listRequest
  loading.value = true
  listError.value = ''
  try {
    const parameters = new URLSearchParams({
      query: query.value.trim(), rack: rackFilter.value.trim(), limit: String(pageSize),
      offset: String((target - 1) * pageSize),
    })
    if (categoryFilter.value) parameters.set('category_id', String(categoryFilter.value))
    const result = await warehouse.stock(parameters)
    if (request !== listRequest) return
    rows.value = result.items
    total.value = result.total
    page.value = target
  } catch (cause) {
    if (request === listRequest) listError.value = errorMessage(cause)
  } finally {
    if (request === listRequest) loading.value = false
  }
}

onMounted(async () => {
  void load()
  try { categories.value = await warehouse.categories() }
  catch (cause) { categoryError.value = errorMessage(cause) }
})

function edit(row?: WarehouseStock) {
  editing.value = row
  fields.value = {
    category_id: row ? row.category_id : categoryFilter.value,
    name: row?.name ?? '', specification: row?.specification ?? '', rack: row?.rack ?? '',
    level: row?.level ?? '', slot: row?.slot ?? '', revision: row?.revision,
  }
  quantity.value = String(row?.quantity ?? '')
  replacement.value = undefined
  newCategory.value = ''
  formError.value = ''
  open.value = true
}

async function addCategory() {
  if (!newCategory.value.trim() || categorySaving.value || saving.value) return
  categorySaving.value = true
  formError.value = ''
  try {
    const category = await warehouse.createCategory(newCategory.value.trim())
    categories.value = [...categories.value, category].sort((first, second) => first.name.localeCompare(second.name, 'zh'))
    fields.value.category_id = category.id
    newCategory.value = ''
  } catch (cause) { formError.value = errorMessage(cause) }
  finally { categorySaving.value = false }
}

function pickPhoto(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 4 * 1024 * 1024) {
    formError.value = '照片不能超过 4 MiB。'
    return
  }
  formError.value = ''
  replacement.value = file
  fields.value.remove_photo = false
}

async function save() {
  if (saving.value || categorySaving.value) return
  const form = fields.value
  saving.value = true
  formError.value = ''
  try {
    const count = stockQuantity(quantity.value)
    if (newCategory.value.trim()) {
      const name = newCategory.value.trim()
      const category = categories.value.find(item => item.name === name) ?? await warehouse.createCategory(name)
      if (!categories.value.some(item => item.id === category.id)) categories.value.push(category)
      form.category_id = category.id
      newCategory.value = ''
    }
    await warehouse.save({ ...form, category_id: form.category_id ?? null, quantity: quantity.value.trim() || editing.value ? count : undefined }, replacement.value, editing.value?.id)
    open.value = false
    await load(editing.value ? page.value : 1)
  } catch (cause) { formError.value = errorMessage(cause) }
  finally { saving.value = false }
}
</script>

<template>
  <section>
    <PageHeading title="库存管理" description="按分类和库位查找备件，登记库存数量。">
      <el-button :icon="Refresh" :loading="loading" @click="load()">刷新</el-button>
      <el-button type="primary" :icon="Plus" @click="edit()">新增备件</el-button>
    </PageHeading>
    <el-alert v-if="categoryError" :title="categoryError" type="error" :closable="false" show-icon />
    <section class="panel" aria-label="备件库存" :aria-busy="loading">
      <form class="table-toolbar" @submit.prevent="load()">
        <el-input v-model="query" class="toolbar-search" maxlength="240" aria-label="搜索备件" placeholder="搜索名称、规格或编号" clearable />
        <el-select v-model="categoryFilter" class="stock-filter" aria-label="筛选分类" placeholder="全部分类" clearable @change="load()">
          <el-option v-for="category in categories" :key="category.id" :value="category.id" :label="category.name" />
        </el-select>
        <el-input v-model="rackFilter" class="stock-filter" maxlength="60" aria-label="筛选货架" placeholder="输入货架编号" clearable />
        <el-button native-type="submit" :loading="loading">查询</el-button>
      </form>
      <el-alert v-if="listError" :title="listError" type="error" :closable="false" show-icon />
      <PanelState v-if="!rows.length" :loading="loading" :title="listError ? '库存加载失败' : '暂无匹配的备件'" />
      <el-table v-else :data="rows" row-key="id" class="data-table warehouse-table" @row-click="(row: WarehouseStock) => detail?.show(row)">
        <el-table-column label="照片" width="80">
          <template #default="{ row }">
            <el-image v-if="row.photo_url" class="stock-photo" :src="row.photo_url" :alt="stockName(row)"
              :preview-src-list="[row.photo_url]" fit="cover" @click.stop preview-teleported />
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column label="备件名称" min-width="145">
          <template #default="{ row }"><strong>{{ stockName(row) }}</strong> {{ row.code }}</template>
        </el-table-column>
        <el-table-column label="分类" min-width="110"><template #default="{ row }">{{ categoryNames.get(row.category_id) ?? '—' }}</template></el-table-column>
        <el-table-column prop="specification" label="规格" min-width="135" />
        <el-table-column label="库位" min-width="175"><template #default="{ row }">{{ stockLocation(row) }}</template></el-table-column>
        <el-table-column label="数量" min-width="120" align="right"><template #default="{row}">{{ row.quantity }} {{ row.unit }}</template></el-table-column>
        <el-table-column label="操作" fixed="right" width="146">
          <template #default="{ row }">
            <el-button link type="primary" :icon="View" @click.stop="detail?.show(row)">查看</el-button>
            <el-button link type="primary" @click.stop="edit(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="total" class="table-footer">
        <span>共 {{ total }} 条</span>
        <div class="actions">
          <el-button :disabled="page === 1 || loading" @click="load(page - 1)">上一页</el-button>
          <el-button :disabled="page * pageSize >= total || loading" @click="load(page + 1)">下一页</el-button>
        </div>
      </div>
    </section>
    <WarehouseDetail ref="detail" />
    <el-dialog v-model="open" :title="editing ? '编辑备件' : '新增备件'" class="compact-dialog"
      :close-on-click-modal="false" :close-on-press-escape="!saving && !categorySaving" :show-close="!saving && !categorySaving">
      <form @submit.prevent="save()">
        <el-alert v-if="formError" :title="formError" type="error" :closable="false" show-icon role="alert" />
        <p v-if="editing?.catalog_id">{{ editing.code }} · 请通过出入库单调整库存，此处可维护照片。</p>
        <template v-else>
        <p class="drawer-caption">填写任意一项或上传照片即可保存，未命名备件自动显示编号。</p>
        <div class="form-grid">
          <label>备件名称<el-input v-model="fields.name" maxlength="160" placeholder="选填" /></label>
          <label>规格<el-input v-model="fields.specification" maxlength="240" /></label>
          <label>分类<el-select v-model="fields.category_id" aria-label="备件分类" placeholder="未分类" clearable :value-on-clear="null">
            <el-option v-for="category in categories" :key="category.id" :value="category.id" :label="category.name" />
          </el-select></label>
          <label>数量<el-input v-model="quantity" inputmode="decimal" maxlength="19" placeholder="留空为 0" /></label>
          <label v-if="editing && String(editing.quantity) !== quantity">调整原因<el-input v-model="fields.adjustment_note" maxlength="500" placeholder="选填，会写入调整单" /></label>
          <label>货架<el-input v-model="fields.rack" maxlength="60" /></label>
          <label>层号<el-input v-model="fields.level" maxlength="30" /></label>
          <label>位号<el-input v-model="fields.slot" maxlength="30" /></label>
        </div>
        <div class="stock-category-create">
          <el-input v-model="newCategory" maxlength="80" aria-label="新分类名称" placeholder="新分类名称，保存时自动创建" @keydown.enter.prevent="addCategory()" />
          <el-button :disabled="!newCategory.trim() || saving" :loading="categorySaving" @click="addCategory()">新建分类</el-button>
        </div>
        </template>
        <div class="stock-photo-edit">
          <el-image v-if="editing?.photo_url && !fields.remove_photo && !replacement" class="stock-photo" :src="editing.photo_url"
            :preview-src-list="[editing.photo_url]" alt="当前照片" fit="cover" @click.stop preview-teleported />
          <label>备件照片<input type="file" accept="image/jpeg,image/png,image/webp" :disabled="saving" @change="pickPhoto" /></label>
          <span v-if="replacement">{{ replacement.name }}</span>
          <el-button v-if="replacement" link :disabled="saving" @click="replacement = undefined">取消选图</el-button>
          <el-button v-else-if="editing?.photo_url" link :disabled="saving" @click="fields.remove_photo = !fields.remove_photo">
            {{ fields.remove_photo ? '保留原照片' : '移除照片' }}
          </el-button>
        </div>
        <div class="dialog-actions">
          <el-button :disabled="saving || categorySaving" @click="open = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="saving" :disabled="categorySaving">保存备件</el-button>
        </div>
      </form>
    </el-dialog>
  </section>
</template>

<style scoped>
.stock-filter { width: 145px; max-width: 100%; }
.stock-photo { display: block; width: 46px; height: 46px; border-radius: var(--radius-sm); }
.stock-category-create { display: flex; align-items: center; gap: var(--space-2); }
.stock-photo-edit { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin: var(--space-4) 0; }
.stock-photo-edit label { display: grid; gap: var(--space-1); }
.stock-photo-edit input { max-width: 100%; }
.form-grid label { display: grid; gap: var(--space-1); }
.dialog-actions { display: flex; justify-content: flex-end; }
</style>
