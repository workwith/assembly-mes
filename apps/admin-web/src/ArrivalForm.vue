<script setup lang="ts">
import { ref } from 'vue'
import { warehouse, errorMessage, stockQuantity } from '@mes/api-client'
import { submissionKey } from '../../../packages/inventory/key'

const emit = defineEmits<{saved:[];cancel:[]}>()
const form = ref({name:'',specification:'',supplier:'',unit:'',tracking_number:'',note:'',request_key:submissionKey()})
const quantity = ref('')
const photos = ref<File[]>([])
const busy = ref(false)
const error = ref('')
async function submit() {
  if (busy.value) return
  busy.value = true
  try {
    const count = quantity.value ? stockQuantity(quantity.value) : null
    if (count && !Number(count)) throw new Error('到货数量应大于零。')
    if (photos.value.length > 6) throw new Error('最多选择 6 张照片。')
    await warehouse.register({...form.value, quantity: count}, photos.value)
    emit('saved')
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
</script>
<template>
  <el-dialog title="到货登记" :model-value="true" width="min(620px,95vw)" :close-on-click-modal="false"
    :close-on-press-escape="!busy" :show-close="!busy" @close="emit('cancel')">
    <form class="inv" @submit.prevent="submit">
      <div class="inv-grid">
        <label>到货名称<input v-model.trim="form.name" required maxlength="160"></label>
        <label>规格型号<input v-model="form.specification" maxlength="240"></label>
        <label>到货数量<input v-model="quantity" inputmode="decimal" placeholder="选填"></label>
        <label>单位<input v-model="form.unit" maxlength="30"></label>
        <label>供应商<input v-model="form.supplier" maxlength="160"></label>
        <label>快递单号<input v-model="form.tracking_number" maxlength="100"></label>
        <label>备注<input v-model="form.note" maxlength="1000"></label>
        <label>到货照片 · 最多 6 张<input type="file" multiple accept="image/jpeg,image/png,image/webp"
          @change="photos = Array.from(($event.target as HTMLInputElement).files || [])"></label>
      </div>
      <p v-if="error" role="alert">{{ error }}</p>
      <p>登记不增加库存，验收后请另行开入库单。</p>
      <button class="primary" :disabled="busy">确认登记</button>
    </form>
  </el-dialog>
</template>
