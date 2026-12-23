<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { showImagePreview, showSuccessToast, Popup as VanPopup } from 'vant'
import { ApiError, errorMessage, groupPicks, picking } from '@mes/api-client'
import type { PickLine, PickOptions } from '@mes/shared-types'
import { compactPhoto, submissionKey } from './assemblyDraft'

const options = ref<PickOptions>({ orders: [], partners: [] })
const order = ref<number>()
const device = ref('')
const partner = ref<number>()
const search = ref('')
const rows = ref<PickLine[]>([])
const whole = ref(false)
const busy = ref(false)
const error = ref('')
const selected = ref<PickLine>()
const quantity = ref('')
const note = ref('')
const photo = ref<File>()
const key = ref('')
const kind = ref<'short' | 'pick'>('pick')
const active = computed(() => options.value.orders.find(o => o.id === order.value)?.status === 'issued')
const groups = computed(() => groupPicks(rows.value.filter(r => r.option === whole.value &&
  (!device.value || r.device === device.value) &&
  [r.code, r.name, r.spec, r.config, r.position].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))))

async function load() {
  busy.value = true
  error.value = ''
  rows.value = []
  try {
    options.value = await picking.options()
    order.value ??= options.value.orders.find(o => o.status === 'issued')?.id ?? options.value.orders[0]?.id
    if (order.value) rows.value = await picking.lines(order.value)
  } catch (e) { error.value = errorMessage(e) }
  finally { busy.value = false }
}
onMounted(load)

function open(line: PickLine) {
  selected.value = line
  quantity.value = line.remaining
  kind.value = 'pick'
  note.value = error.value = ''
  photo.value = undefined
  key.value = submissionKey()
}

async function save() {
  if (busy.value || !selected.value || !partner.value) return
  let submitted = false
  busy.value = true
  error.value = ''
  try {
    const body = new FormData()
    const fields = { requirement_id: selected.value.id, partner_id: partner.value, request_key: key.value,
      quantity: quantity.value, kind: kind.value, note: note.value }
    for (const [field, value] of Object.entries(fields)) body.set(field, String(value))
    if (photo.value) body.set('photo', await compactPhoto(photo.value))
    submitted = true
    await picking.register(body)
    selected.value = undefined
    whole.value = false
    showSuccessToast('已登记')
    await load()
  } catch (e) {
    if (!submitted) {
      error.value = '照片处理失败，尚未提交。请更换照片后重试。'
    } else if (e instanceof ApiError && e.status === 413) {
      error.value = '照片过大，本次未登记。请换用不超过 4 MiB 的照片后重试。'
    } else if (e instanceof ApiError && e.status < 500 && e.status !== 408) {
      error.value = errorMessage(e)
    } else {
      error.value = '未能确认登记结果。请返回清单刷新，核对该位置的登记记录后再操作。'
    }
  } finally { busy.value = false }
}
</script>

<template>
  <section class="picks">
    <div class="card">
      <div class="line"><b>领料清单</b><van-button size="small" :loading="busy" @click="load">刷新</van-button></div>
      <select v-model="order" aria-label="选择领料工单" :disabled="busy" @change="device = ''; load()">
        <option v-for="o in options.orders" :key="o.id" :value="o.id">{{ o.name }}</option>
      </select>
      <select v-model="device" aria-label="领料设备">
        <option value="">全部设备</option>
        <option v-for="d in new Set(rows.map(r => r.device))" :key="d">{{ d }}</option>
      </select>
      <input v-model="search" type="search" placeholder="搜索图号、名称、位置、配置" />
      <div class="line">
        <van-button block :type="!whole ? 'primary' : 'default'" @click="whole = false">应领清单</van-button>
        <van-button block :type="whole ? 'primary' : 'default'" @click="whole = true">改领整套</van-button>
      </div>
      <p>{{ !active ? '未下达或暂停、关闭的工单不能登记' : whole ? '首次登记整套后，子件将不再单独领料。' : '展开选择设备与位置 · 不扣库存' }}</p>
    </div>
    <p v-if="error && !selected" class="error">{{ error }}</p>
    <p v-if="busy">正在处理…</p>
    <p v-else-if="!groups.length">暂无匹配项</p>
    <article v-for="g in groups" :key="g.part.group" class="card">
      <div class="line">
        <img v-if="g.part.image" loading="lazy" :src="g.part.image" alt="查看零件" @click="showImagePreview([g.part.image])" />
        <div><b>{{ g.part.whole ? '整套 · ' : '' }}{{ g.part.name }}</b>
          <p>{{ g.part.code }} {{ g.part.spec || g.part.config }} {{ g.part.grade }}</p>
        </div>
      </div>
      <details>
        <summary>已领 {{ g.picked }} / {{ g.required }} {{ g.part.unit }}
          <strong v-if="Number(g.shortage)">缺 {{ g.shortage }}</strong> · {{ g.lines.length }} 个位置</summary>
        <button v-for="r in g.lines" :key="r.id" class="entry" @click="open(r)">
          {{ r.device }} · 位置 {{ r.position }}<br />
          {{ Number(r.remaining) < 0 ? '需求调减，请核对超领' : Number(r.remaining) ? '剩余 ' + r.remaining : '已领齐' }}
          {{ Number(r.shortage) ? ' · 缺 ' + r.shortage : '' }}　查看 / 登记 ›
        </button>
      </details>
    </article>
    <van-popup :show="!!selected" position="bottom" round safe-area-inset-bottom :close-on-click-overlay="!busy"
      @close="selected = undefined">
      <div v-if="selected" class="picks sheet">
        <b>{{ selected.name }} · 位置 {{ selected.position }}</b>
        <p>{{ selected.device }} · {{ selected.spec || selected.config }}</p>
        <p v-for="e in selected.history" :key="e.id">
          {{ new Date(e.time).toLocaleString() }} · {{ e.actor }} / {{ e.partner }}
          {{ e.kind === 'pick' ? '已领' : '缺料' }} {{ e.quantity }} {{ e.note }}
          <img v-if="e.photo" :src="e.photo" alt="登记照片" @click="showImagePreview([e.photo])" />
        </p>
        <form v-if="active && Number(selected.remaining) > 0" @submit.prevent="save">
          <select v-model="partner" required aria-label="同行人员">
            <option disabled :value="undefined">请选择同行人员</option>
            <option v-for="p in options.partners" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
          <p v-if="!options.partners.length">暂无可选同行人员，请联系管理员核对库房和装配账号。</p>
          <select v-model="kind" aria-label="登记类型"><option value="pick">领取数量</option><option value="short">当前缺料数量</option></select>
          <label>剩余 {{ selected.remaining }} {{ selected.unit }}
            <input v-model="quantity" required inputmode="decimal" aria-label="本次数量" />
          </label>
          <input v-model="note" placeholder="备注（选填）" maxlength="500" />
          <label>现场照片（选填）<input type="file" accept="image/*" @change="photo = ($event.target as HTMLInputElement).files?.[0]" /></label>
          <p v-if="selected.option">整套登记后，该组件下级零件不能再单独登记。</p>
          <p v-if="error" class="error">{{ error }}</p>
          <van-button block native-type="submit" type="primary" :loading="busy">{{ kind === 'pick' ? '确认领料' : '登记缺料' }}</van-button>
        </form>
        <van-button block :disabled="busy" @click="selected = undefined">返回清单</van-button>
      </div>
    </van-popup>
  </section>
</template>

<style scoped>
.picks {overflow-wrap:anywhere; display:grid; gap:12px; grid-template-columns:minmax(0,1fr)}
.sheet {padding:22px; max-height:84dvh; overflow:auto}
.line {display:flex; align-items:center; justify-content:space-between; gap:10px}
.picks p {font-size:14px; margin:7px 0}
.picks img {width:68px; height:68px; object-fit:contain}
.picks select,.picks input,.entry {width:100%; min-height:46px; border:1px solid #d7e0ee; background:#f7faff; padding:10px; margin:5px 0 10px; border-radius:10px; font-size:16px; color:#20395b; text-align:left}
summary {color:#165ab4; padding:14px 0 6px}
strong {color:#b44912}
</style>
