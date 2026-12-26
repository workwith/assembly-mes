<script setup lang="ts">
import { errorMessage, stockQuantity, warehouse } from '@mes/api-client'
import type { WarehouseArrival, WarehouseCategory, WarehouseStock } from '@mes/shared-types'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { showImagePreview, showSuccessToast } from 'vant'
import { compactPhoto, submissionKey } from './assemblyDraft'

const props = defineProps<{ arrival: boolean, row?: WarehouseStock }>()
const emit = defineEmits<{ cancel: [], saved: [record?: WarehouseArrival] }>()
const row = props.row
const title = props.arrival ? '到货登记' : row ? '编辑备件' : '新增备件'
const name = ref(row?.name ?? '')
const specification = ref(row?.specification ?? '')
const adjustment = ref('')
const quantity = ref(String(row?.quantity ?? ''))
const location = ref({ rack: row?.rack ?? '', level: row?.level ?? '', slot: row?.slot ?? '' })
const delivery = ref({ unit: '', supplier: '', tracking_number: '', note: '' })
const categories = ref<WarehouseCategory[]>([])
const category = ref(row?.category_id ?? null)
const newCategory = ref('')
const error = ref('')
const busy = ref(false)
const requestKey = submissionKey()
const photos = ref<{ url: string, file?: File }[]>(row?.photo_url ? [{ url: row.photo_url }] : [])
const urls = computed(() => photos.value.map(photo => photo.url))

onMounted(async () => {
  if (props.arrival) return
  try { categories.value = await warehouse.categories() }
  catch (cause) { error.value = errorMessage(cause) }
})

function remove(index: number) {
  const [photo] = photos.value.splice(index, 1)
  if (photo?.file) URL.revokeObjectURL(photo.url)
}
onUnmounted(() => photos.value.forEach(photo => { if (photo.file) URL.revokeObjectURL(photo.url) }))

async function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (busy.value || !files.length) return
  if (props.arrival && photos.value.length + files.length > 6) {
    error.value = '到货照片最多 6 张，请减少选择。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    for (const source of files) {
      const file = await compactPhoto(source)
      if (!props.arrival) remove(0)
      photos.value.push({ url: URL.createObjectURL(file), file })
    }
  } catch {
    error.value = '照片读取失败，请重新拍摄或选择 JPEG、PNG、WebP 图片。'
  } finally { busy.value = false }
}

async function save() {
  if (busy.value) return
  if (props.arrival && !name.value.trim()) {
    error.value = '请输入到货名称。'
    return
  }
  error.value = ''
  busy.value = true
  try {
    const common = { name: name.value.trim(), specification: specification.value.trim() }
    if (props.arrival) {
      const count = quantity.value.trim()
      if (count && (!/^\d{1,12}(\.\d{1,6})?$/.test(count) || Number(count) <= 0)) {
        throw new Error('到货数量可留空，填写时须大于 0，最多 12 位整数和 6 位小数。')
      }
      const record = await warehouse.register({ ...common, ...delivery.value, quantity: count || null, request_key: requestKey },
        photos.value.flatMap(photo => photo.file ? [photo.file] : []))
      emit('saved', record)
    } else {
      const count = stockQuantity(quantity.value)
      const label = newCategory.value.trim()
      if (label) {
        const selected = categories.value.find(item => item.name === label) ?? await warehouse.createCategory(label)
        if (!categories.value.some(item => item.id === selected.id)) categories.value.push(selected)
        category.value = selected.id
        newCategory.value = ''
      }
      await warehouse.save({ ...common, ...location.value, category_id: category.value,
        quantity: quantity.value.trim() || row ? count : undefined,
        adjustment_note: adjustment.value, revision: row?.revision, remove_photo: !!row?.photo_url && !photos.value.length }, photos.value[0]?.file, row?.id)
      showSuccessToast('备件已保存')
      emit('saved')
    }
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
</script>

<template>
  <button class="back-control" :disabled="busy" @click="emit('cancel')">‹ 返回</button>
  <h1>{{ title }}</h1>
  <form @submit.prevent="save">
    <fieldset class="card" :disabled="busy">
      <p class="muted">{{ arrival ? '仅名称必填，登记后不会增加库存。' : '填写任意一项或上传照片，数量留空按 0 保存。' }}</p>
      <p v-if="row?.catalog_id">{{ row.code }} · 请通过出入库单调整数量，此处可维护照片。</p>
      <template v-if="!row?.catalog_id">
      <van-field v-model="name" :label="arrival ? '到货名称' : '备件名称'" :placeholder="arrival ? '必填' : '选填'" maxlength="160" />
      <van-field v-model="specification" label="规格型号" maxlength="240" placeholder="选填" />
      <van-field v-model="quantity" label="数量" inputmode="decimal" :placeholder="arrival ? '选填' : '0'" />
      <van-field v-if="row && String(row.quantity) !== quantity" v-model="adjustment" label="调整原因" maxlength="500" placeholder="选填，会写入调整单" />
      <template v-if="arrival">
        <van-field v-model="delivery.unit" label="单位" maxlength="30" placeholder="件、套、米…" />
        <van-field v-model="delivery.supplier" label="供应商" maxlength="160" placeholder="选填" />
        <van-field v-model="delivery.tracking_number" label="快递单号" maxlength="100" placeholder="选填" />
        <van-field v-model="delivery.note" label="备注" type="textarea" rows="2" maxlength="1000" placeholder="包装、到货情况等" />
      </template>
      <template v-else>
        <label class="category">分类
          <select v-model="category" :disabled="!!newCategory.trim()">
            <option :value="null">未分类</option>
            <option v-for="item in categories" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <van-field v-model="newCategory" label="新分类" maxlength="80" placeholder="填写后自动创建并选用" />
        <van-field v-model="location.rack" label="货架" maxlength="60" placeholder="选填" />
        <van-field v-model="location.level" label="层号" maxlength="30" placeholder="选填" />
        <van-field v-model="location.slot" label="位号" maxlength="30" placeholder="选填" />
      </template>
      </template>
      <p>{{ arrival ? '到货照片（最多 6 张）' : '备件照片（1 张）' }}</p>
      <div class="pictures">
        <div v-for="(url, i) in urls" :key="url">
          <button type="button" @click="showImagePreview({ images: urls, startPosition: i })"><img :src="url" :alt="'照片 ' + (i + 1)" /></button>
          <button type="button" class="remove" :aria-label="'移除照片 ' + (i + 1)" @click="remove(i)">×</button>
        </div>
      </div>
      <div v-if="!arrival || photos.length < 6" class="choose">
        <label><van-icon name="photograph" /> 拍照<input type="file" aria-label="拍照" accept="image/*" capture="environment" @change="pick" /></label>
        <label>从相册选择<input type="file" aria-label="从相册选择" accept="image/*" :multiple="arrival" @change="pick" /></label>
      </div>
    </fieldset>
    <footer>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <van-button type="primary" native-type="submit" block :loading="busy" loading-text="处理中…">{{ arrival ? '确认登记' : '保存备件' }}</van-button>
    </footer>
  </form>
</template>

<style scoped>
fieldset { min-width: 0; margin-inline: 0; }
.muted { font-size: .88rem; margin: 0 0 .5rem; }
.category, .choose, .pictures { display: flex; gap: .75rem; align-items: center; }
.category { font-size: 14px; min-height: 46px; }
select { font: inherit; flex: 1; min-width: 0; border: 0; background: white; padding: 10px; margin-left: 4em; }
.pictures { flex-wrap: wrap; }
.pictures div, .choose label { position: relative; }
button { border: 0; padding: 0; background: transparent; }
img { width: 76px; height: 76px; border-radius: 9px; object-fit: cover; }
.remove { position: absolute; top: -6px; right: -6px; background: #172b45; color: white; width: 30px; height: 30px; border-radius: 50%; font-size: 20px; }
.choose label { flex: 1; background: #edf3ff; color: var(--van-primary-color); text-align: center; padding: .8rem 0; border-radius: 9px; }
.choose input { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; }
footer { position: sticky; bottom: 0; background: #f1f5fb; padding: .5rem 0 max(.5rem, env(safe-area-inset-bottom)); }
.error { margin: 0 0 .5rem; }
</style>
