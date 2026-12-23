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
const status = ref('全部')
const statuses = ['全部', '待领', '缺料', '已领齐']
const busy = ref(false)
const error = ref('')
const selected = ref<PickLine>()
const history = computed(() => selected.value?.history.slice().reverse() ?? [])
const quantity = ref('')
const note = ref('')
const photo = ref<File>()
const key = ref('')
const kind = ref<'short' | 'pick'>('pick')
const active = computed(() => options.value.orders.find(o => o.id === order.value)?.status === 'issued')
const allGroups = computed(() => groupPicks(rows.value.filter(r => r.option === whole.value &&
  (!device.value || r.device === device.value) &&
  [r.code, r.name, r.spec, r.config, r.position].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))))

const groups = computed(() => allGroups.value.filter(group => {
  if (status.value === '缺料') return Number(group.shortage) > 0
  const pending = group.lines.some(line => Number(line.remaining) > 0)
  if (status.value === '待领') return pending
  if (status.value === '已领齐') return !pending
  return true
}))

function changeMode(value: boolean) {
  whole.value = value
  status.value = '全部'
}

async function load() {
  busy.value = true
  error.value = ''
  try {
    options.value = await picking.options()
    order.value ??= options.value.orders.find(o => o.status === 'issued')?.id ?? options.value.orders[0]?.id
    if (order.value) rows.value = await picking.lines(order.value)
  } catch (e) {
    rows.value = []
    error.value = errorMessage(e)
  }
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
    if (whole.value) changeMode(false)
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
    <div class="card filters">
      <div class="line">
        <b>领料清单</b>
        <button class="text-control" :disabled="busy" @click="load">刷新</button>
      </div>
      <div class="selectors">
        <select v-model="order" aria-label="选择领料工单" :disabled="busy" @change="device = ''; rows = []; load()">
          <option v-for="o in options.orders" :key="o.id" :value="o.id">{{ o.name }}</option>
        </select>
        <select v-model="device" aria-label="领料设备">
          <option value="">全部设备</option>
          <option v-for="d in new Set(rows.map(r => r.device))" :key="d">{{ d }}</option>
        </select>
      </div>
      <input v-model="search" type="search" placeholder="搜索图号、名称、位置、配置" />
      <div class="modes">
        <button :aria-pressed="!whole" @click="changeMode(false)">应领清单</button>
        <button :aria-pressed="whole" @click="changeMode(true)">改领整套</button>
      </div>
      <p v-if="!active && !busy">当前工单仅可查看</p>
      <p v-else-if="whole" class="warning">首次登记整套后，子件将不再单独领料。</p>
    </div>
    <div v-if="!whole" class="statuses">
      <button v-for="item in statuses" :key="item" :aria-pressed="status === item" @click="status = item">
        {{ item }}
      </button>
    </div>
    <p v-if="error && !selected" class="error">{{ error }}</p>
    <p v-if="busy && !selected" role="status">正在处理…</p>
    <p v-else-if="!groups.length && !error" class="empty">暂无匹配项</p>
    <article v-for="g in groups" :key="g.part.group" class="card material">
      <div class="part">
        <img v-if="g.part.image" loading="lazy" :src="g.part.image" alt="查看零件" @click="showImagePreview({ images: [g.part.image], closeable: true })" />
        <div>
          <b>{{ g.part.whole ? '整套 · ' : '' }}{{ g.part.name }}</b>
          <p>{{ g.part.code }}</p>
          <p>{{ g.part.spec || g.part.config }} {{ g.part.grade }}</p>
        </div>
      </div>
      <div class="line progress">
        <span>已领 <b>{{ g.picked }}</b> / {{ g.required }} {{ g.part.unit }}</span>
        <strong v-if="Number(g.shortage)" class="warning">缺料 {{ g.shortage }}</strong>
        <strong v-else-if="g.lines.some(line => Number(line.remaining) < 0)" class="warning">核对超领</strong>
        <strong v-else-if="g.lines.every(line => !Number(line.remaining))" class="success">已领齐</strong>
      </div>
      <button v-if="g.lines.length === 1" class="entry" :disabled="busy" @click="open(g.part)">
        <span>{{ g.part.device }} · 位置 {{ g.part.position }}</span>
        <b>{{ active && Number(g.part.remaining) > 0 ? '去登记' : '查看' }} <van-icon name="arrow" /></b>
      </button>
      <details v-else>
        <summary>选择设备与位置（{{ g.lines.length }}）</summary>
        <button v-for="r in g.lines" :key="r.id" class="entry" :disabled="busy" @click="open(r)">
          <span>{{ r.device }} · 位置 {{ r.position }}
            <small>{{ Number(r.remaining) < 0 ? '需求调减，请核对超领' : Number(r.remaining) ? '剩余 ' + r.remaining : '已领齐' }}
              {{ Number(r.shortage) ? ' · 缺 ' + r.shortage : '' }}</small>
          </span>
          <b>{{ active && Number(r.remaining) > 0 ? '去登记' : '查看' }} <van-icon name="arrow" /></b>
        </button>
      </details>
    </article>
    <van-popup :show="!!selected" position="bottom" round safe-area-inset-bottom :close-on-click-overlay="!busy"
      @close="selected = undefined">
      <div v-if="selected" :key="selected.id" class="picks sheet">
        <div class="line">
          <b>{{ selected.name }}</b>
          <button class="text-control" :disabled="busy" @click="selected = undefined">返回清单</button>
        </div>
        <div>
          <p>{{ selected.code }} {{ selected.spec || selected.config }}</p>
          <b>{{ selected.device }} · 位置 {{ selected.position }}</b>
        </div>
        <div class="summary">
          <span>应领<b>{{ selected.required }}</b></span>
          <span>已领<b>{{ selected.picked }}</b></span>
          <span>剩余<b>{{ selected.remaining }}</b></span>
          <span class="warning">缺料<b>{{ selected.shortage }}</b></span>
        </div>
        <strong v-if="Number(selected.remaining) < 0" class="warning">需求已调减，请核对超领</strong>
        <form v-if="active && Number(selected.remaining) > 0" @submit.prevent="save">
          <div class="modes">
            <button type="button" :aria-pressed="kind === 'pick'" @click="kind = 'pick'">领取物料</button>
            <button type="button" :aria-pressed="kind === 'short'" @click="kind = 'short'">登记缺料</button>
          </div>
          <label>同行人员
            <select v-model="partner" required aria-label="同行人员">
              <option disabled :value="undefined">请选择同行人员</option>
              <option v-for="p in options.partners" :key="p.id" :value="p.id">{{ p.name }}</option>
            </select>
          </label>
          <p v-if="!options.partners.length">暂无可选同行人员，请联系管理员核对库房和装配账号。</p>
          <label>{{ kind === 'pick' ? '本次领取数量' : '当前缺料数量' }}（{{ selected.unit }}）
            <input v-model="quantity" required inputmode="decimal" aria-label="本次数量" />
          </label>
          <input v-model="note" placeholder="备注（选填）" maxlength="500" />
          <div class="line">
            <label class="photo">
              <van-icon name="photograph" size="20" />
              {{ photo?.name || '添加现场照片（选填）' }}
              <input :key="photo ? 'chosen' : 'empty'" type="file" accept="image/*" aria-label="现场照片"
                @change="photo = ($event.target as HTMLInputElement).files?.[0]" />
            </label>
            <button v-if="photo" type="button" class="text-control" @click="photo = undefined">移除</button>
          </div>
          <p v-if="selected.option" class="warning">整套登记后，该组件下级零件不能再单独登记。</p>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <van-button block native-type="submit" type="primary" :loading="busy">{{ kind === 'pick' ? '确认领料' : '确认缺料' }}</van-button>
        </form>
        <b>登记记录（{{ history.length }}）</b>
        <div v-for="e in history" :key="e.id" class="line record">
          <div>
            <b :class="e.kind === 'pick' ? 'success' : 'warning'">{{ e.kind === 'pick' ? '领取' : '缺料' }} {{ e.quantity }} {{ selected.unit }}</b>
            <p>{{ new Date(e.time).toLocaleString('zh-CN') }}</p>
            <p>登记人 {{ e.actor }}　同行人 {{ e.partner }}</p>
            <p v-if="e.note">{{ e.note }}</p>
          </div>
          <img v-if="e.photo" :src="e.photo" alt="登记照片" @click="showImagePreview({ images: [e.photo], closeable: true })" />
        </div>
      </div>
    </van-popup>
  </section>
</template>

<style scoped>
.picks, .filters, form { display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); overflow-wrap: anywhere; }
.card { padding: 12px 15px; margin: 0; }
.sheet { padding: 12px 20px 24px; max-height: 90dvh; overflow: auto; overscroll-behavior: contain; }
.line, .part, .entry, .statuses, .modes, .summary { display: flex; align-items: center; gap: 10px; }
.line, .entry { justify-content: space-between; }
.text-control { flex: none; padding: 0 5px; }
.filters .line { margin: -7px 0 -6px; }
.selectors { display: grid; grid-template-columns: 3fr 2fr; gap: 8px; }
.picks p, small { display: block; font-size: 14px; margin: 2px 0; }
.picks p:not(.error, .warning), small { color: var(--mobile-muted); }
.picks img { width: 64px; height: 64px; flex: none; object-fit: contain; border-radius: 8px; }
.picks select, .picks input, .entry, .modes button, .statuses button {
  width: 100%; min-width: 0; min-height: 44px; border: 1px solid var(--mobile-border);
  background: #f7faff; padding: 9px; border-radius: 9px; font: inherit; color: inherit;
}
.modes, .summary { background: #edf3fa; border-radius: 10px; padding: 4px; gap: 4px; }
.modes button, .statuses button { background: transparent; font-size: 14px; padding: 5px 0; }
.modes button { border: 0; }
.statuses { gap: 6px; }
.statuses button { background: white; }
.picks button[aria-pressed="true"] { background: var(--van-primary-color); color: white; font-weight: 600; }
.progress { padding: 10px 0; font-size: 15px; border-bottom: 1px solid var(--mobile-border); }
.entry, summary { font-size: 15px; padding: 10px 0; text-align: left; background: white; border: 0; }
.entry b, summary { color: var(--van-primary-color); flex: none; }
.material { padding-bottom: 3px; }
.warning { color: #a5460d; }
.summary { align-items: flex-start; padding: 10px 0; font-size: 13px; }
.summary span { flex: 1; text-align: center; }
.summary b { display: block; font-size: 17px; }
form label { font-size: 14px; }
.picks form input, .picks form select { display: block; margin-top: 4px; font-size: 16px; }
.photo {
  display: flex; align-items: center; gap: 8px; position: relative; flex: 1; min-height: 46px;
  padding: 8px 12px; border: 1px dashed #aabedb; color: var(--van-primary-color); border-radius: 9px;
}
.photo:focus-within { outline: 2px solid var(--van-primary-color); }
.picks form .photo input { position: absolute; inset: 0; height: 100%; margin: 0; opacity: 0; }
.record { border-top: 1px solid var(--mobile-border); padding: 10px 0; }
.empty { text-align: center; padding: 28px 0; }
</style>
