<script setup lang="ts">
import { ApiError, assembly, errorMessage } from '@mes/api-client'
import type { AssemblyPart, AssemblyReceipt, AssemblyTask } from '@mes/shared-types'
import { showImagePreview } from 'vant'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { accessDraft, compactPhoto, submissionKey, type Action, type Draft } from './assemblyDraft'

const props = defineProps<{ user: number, unit: number, task: number }>()
const emit = defineEmits<{ device: [identifier: string, completedTask?: number] }>()
const key = `${props.user}:${props.unit}:${props.task}`
const data = ref<AssemblyTask>()
const requirement = ref<number>()
const part = computed(() => data.value?.parts.find(item => item.requirement.id === requirement.value))
const groups = computed(() => {
  const entries = new Map<number | null, { label: string, parts: AssemblyPart[] }>()
  for (const item of data.value?.parts ?? []) {
    const parent = item.requirement.snapshot.parent_bom_item_id
    const title = item.hierarchy.slice(0, -1).map(name => name || '未填写名称').join(' / ')
    const group = entries.get(parent) ?? { label: title || '根级零件', parts: [] }
    group.parts.push(item)
    entries.set(parent, group)
  }
  return [...entries].map(([id, group]) => ({ id, ...group }))
})
const partName = (item: AssemblyPart) => item.requirement.snapshot.name || '未填写名称'
const materialThumbnail = (item: AssemblyPart) => item.requirement.snapshot.media.find(media => media.kind === 'image')?.url
const quantity = ref('1')
const photos = ref<File[]>([])
const previews = ref<string[]>([])
const error = ref('')
const notice = ref('')
const io = ref(false)
const progress = ref(0)
const hydrated = ref(false)
const started = ref<Draft>()
const lookedUp = ref(false)
const stateLabels = { pending: '未开始', in_progress: '进行中', completed: '已完成' }
let writes: Promise<unknown> = Promise.resolve()
const snapshot = (action: Action, attempted: boolean, requestKey = submissionKey()): Draft => ({
  key: requestKey, action, requirement: requirement.value, quantity: quantity.value,
  photos: [...photos.value], attempted,
})

function save(value: Draft | null) {
  const next = writes.catch(() => undefined).then(() => accessDraft(key, value))
  writes = next
  return next
}

watch([quantity, requirement, photos], () => {
  previews.value.forEach(URL.revokeObjectURL)
  previews.value = photos.value.map(file => URL.createObjectURL(file))
  if (hydrated.value && !started.value && !io.value) {
    void save(snapshot('install', false)).catch(() => { error.value = '无法保存本机草稿，请检查浏览器存储。' })
  }
}, { flush: 'sync' })
onUnmounted(() => previews.value.forEach(URL.revokeObjectURL))

async function load() {
  data.value = await assembly.task(props.unit, props.task)
}

onMounted(async () => {
  try {
    const draft = await accessDraft(key)
    if (draft) {
      quantity.value = draft.quantity
      photos.value = draft.photos
      requirement.value = draft.requirement
      if (draft.attempted) started.value = draft
    }
  } catch { error.value = '无法读取本机草稿。' }
  hydrated.value = true
  try { await load() } catch (cause) { error.value = errorMessage(cause) }
  if (started.value) await check()
})

function selectPart(id?: number) {
  if (photos.value.length && id !== requirement.value) {
    error.value = '请先提交或移除当前草稿照片，再切换安装位置。'
    return
  }
  error.value = ''
  requirement.value = id
  quantity.value = '1'
  notice.value = ''
}

function step(delta: 1 | -1) {
  const match = /^(\d*)(?:\.(\d*))?$/.exec(quantity.value)
  if (!match) { quantity.value = '1'; return }
  const integer = BigInt(match[1] || '0') + BigInt(delta)
  quantity.value = integer < 0 ? '0' : String(integer) + (match[2] ? '.' + match[2] : '')
}

async function pickPhoto(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || photos.value.length >= 8 || started.value) return
  io.value = true
  try {
    photos.value = [...photos.value, await compactPhoto(file)]
    await save(snapshot('install', false))
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally { io.value = false }
}

function preview(images: string[], startPosition = 0) {
  if (images.length) showImagePreview({ images, startPosition, closeable: true, loop: false, maxZoom: 5 })
}

async function success(result: AssemblyReceipt) {
  notice.value = {
    install: `安装已保存，数量 ${result.quantity}`, evidence: '工序照片已保存',
    finish: '工序已完成',
    inspect: '历史装配记录已确认',
  }[result.kind]
  started.value = undefined
  lookedUp.value = false
  photos.value = []
  quantity.value = '1'
  try { await save(null) } catch { error.value = '服务器已保存，但本机旧草稿尚未清除。' }
  try { await load() } catch (cause) { error.value = errorMessage(cause) }
}

async function checkCurrent() {
  if (!started.value) return
  try {
    const result = await assembly.receipt(props.unit, props.task, started.value.key)
    await success(result)
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === 'ASSEMBLY_RECEIPT_NOT_FOUND') {
      lookedUp.value = true
      error.value = '服务器暂未查到此提交。可以再次查询，或保留原编号和内容重试。'
    } else {
      lookedUp.value = false
      error.value = '无法确认服务器是否已保存，请恢复网络后查询。'
    }
  }
}

async function check() {
  if (io.value) return
  io.value = true
  error.value = ''
  try { await checkCurrent() } finally { io.value = false }
}

async function submit(action?: Action) {
  if (io.value || (started.value && !lookedUp.value)) return
  io.value = true
  progress.value = 0
  notice.value = ''
  error.value = ''
  try {
    if (!started.value) {
      if (!action) return
      const draft = snapshot(action, true)
      try { await save(draft) } catch {
        error.value = '无法保存提交编号及草稿。本次没有向服务器发送。'
        return
      }
      started.value = draft
    }
    const draft = started.value
    lookedUp.value = false
    const body = new FormData()
    body.set('request_key', draft.key)
    body.set('action', draft.action)
    if (draft.action === 'install') {
      body.set('requirement_id', String(draft.requirement))
      body.set('quantity', draft.quantity)
    }
    for (const photo of draft.photos) body.append('photos', photo)
    const result = await assembly.submit(props.unit, props.task, body, percent => { progress.value = percent })
    await success(result)
  } catch (cause) {
    if (cause instanceof ApiError && [400, 403, 409, 413, 422].includes(cause.status)
        && cause.code !== 'ASSEMBLY_KEY_CONFLICT') {
      started.value = undefined
      error.value = errorMessage(cause)
      await save(snapshot('install', false)).catch(() => { /* previous key can still be queried after reload */ })
      await load().catch(() => undefined)
    } else {
      await checkCurrent()
    }
  } finally { io.value = false }
}
</script>

<template>
  <p v-if="!data && !error" role="status">正在读取任务…</p>
  <p v-if="error" class="error assembly-alert" role="alert">{{ error }}</p>
  <p v-if="notice" class="assembly-alert success" role="status">{{ notice }}</p>
  <section v-if="started" class="card" aria-label="提交状态">
    <p v-if="io" role="status">{{ progress < 100 && progress > 0 ? `上传中 ${progress}%` : '正在等待服务器确认…' }}</p>
    <p v-else>提交结果待确认，草稿已保存在本机。</p>
    <code>{{ started.key }}</code>
    <van-button block :disabled="io" @click="check">查询提交结果</van-button>
    <van-button v-if="lookedUp" block :disabled="io" @click="submit()">使用原编号重试</van-button>
  </section>
  <template v-if="data">
    <section class="card task-heading">
      <p class="muted"><button type="button" class="text-control" @click="emit('device', data.device.serial_no)">{{ data.device.serial_no }}</button> · {{ data.task.snapshot.code }}</p>
      <h1>{{ data.task.snapshot.name }}</h1>
      <p class="task-state">{{ stateLabels[data.task.status] }}</p>
      <p v-if="data.device.order_status !== 'issued'">工单当前不可执行。</p>
      <template v-if="data.prerequisites.length">
        <p>前置工序{{ data.dependency_ready ? '已完成' : '尚未全部完成' }}</p>
        <ul class="prerequisites" aria-label="前置工序">
          <li v-for="prerequisite in data.prerequisites" :key="prerequisite.code">
            {{ prerequisite.code }} · {{ prerequisite.name }} · {{ stateLabels[prerequisite.status] }}
          </li>
        </ul>
      </template>
      <p v-if="data.task.snapshot.instruction" class="instruction">{{ data.task.snapshot.instruction }}</p>
      <div class="photo-strip" v-if="data.task.snapshot.media.some(x => x.kind === 'image')">
        <button v-for="(image, index) in data.task.snapshot.media.filter(x => x.kind === 'image')" :key="image.url"
          type="button" :aria-label="`查看工序图 ${index + 1}`"
          @click="preview(data.task.snapshot.media.filter(x => x.kind === 'image').map(x => x.url), index)"><img :src="image.url" alt=""></button>
      </div>
      <a v-for="file in data.task.snapshot.media.filter(x => x.kind !== 'image')" :key="file.url"
        :href="file.url" target="_blank" rel="noopener">{{ file.name }}</a>
      <p v-if="data.unallocated.length" class="error">新增需求待管理员分配工序 · {{ data.unallocated.join('、') }}</p>
    </section>

    <van-button v-if="data.task.status === 'completed'" block type="primary" class="next-task"
      @click="emit('device', data.device.serial_no, data.task.id)">下一道工序</van-button>

    <section v-if="!part" class="card" aria-label="工序用料">
      <h2>工序用料</h2>
      <p v-if="!data.parts.length" class="muted">此工序没有分配零件。</p>
      <div v-for="group in groups" :key="group.id ?? 'root'" class="part-group">
        <h3>{{ group.label }}</h3>
        <button v-for="item in group.parts" :key="item.requirement.id" type="button" class="task-tile material-tile"
          :disabled="!!started || io" @click="selectPart(item.requirement.id)">
          <img v-if="materialThumbnail(item)" :src="materialThumbnail(item)" alt="" loading="lazy" width="48" height="48">
          <span class="material-tile-content">
            <strong>{{ partName(item) }}</strong>
            <small>位置 {{ item.requirement.position_key }}</small>
            <small v-if="item.task" class="material-tile-quantities">需装 {{ item.task.required }} · 已装 {{ item.task.installed }} · 剩余 {{ item.task.remaining }} {{ item.requirement.snapshot.unit }}</small>
            <small v-else>参考</small>
          </span>
        </button>
      </div>
    </section>

    <section v-else class="card" aria-label="零件详情">
      <button type="button" class="text-control" :disabled="!!started || io" @click="selectPart()">‹ 工序用料</button>
      <h2>{{ part.requirement.snapshot.name || '未填写名称' }}</h2>
      <dl class="part-meta">
        <dt>物料编码</dt><dd>{{ part.requirement.snapshot.code || '—' }}</dd>
        <dt>规格</dt><dd>{{ part.requirement.snapshot.specification || '—' }}</dd>
        <dt>材质</dt><dd>{{ part.requirement.snapshot.material_grade || '—' }}</dd>
        <dt>安装位置</dt><dd>{{ part.requirement.position_key }}{{ part.critical ? ' · 关键零件' : '' }}</dd>
        <dt>BOM 层级</dt><dd>{{ part.hierarchy.map(name => name || '未填写名称').join(' / ') }}</dd>
      </dl>
      <p v-if="part.requirement.snapshot.instruction" class="instruction">{{ part.requirement.snapshot.instruction }}</p>
      <div class="photo-strip">
        <button v-for="(image, index) in part.requirement.snapshot.media.filter(x => x.kind === 'image')" :key="image.url"
          type="button" :aria-label="`查看三维截图 ${index + 1}`"
          @click="preview(part.requirement.snapshot.media.filter(x => x.kind === 'image').map(x => x.url), index)"><img :src="image.url" alt=""></button>
      </div>
      <a v-for="file in part.requirement.snapshot.media.filter(x => x.kind !== 'image')" :key="file.url"
        :href="file.url" target="_blank" rel="noopener">{{ file.title }}</a>
      <table class="quantity-summary">
        <caption>数量（{{ part.requirement.snapshot.unit }}）</caption>
        <thead><tr><th scope="col">范围</th><th scope="col">总需</th><th scope="col">已装</th><th scope="col">剩余</th></tr></thead>
        <tbody>
          <tr><th scope="row">单台设备</th><td>{{ part.unit.required }}</td><td>{{ part.unit.installed }}</td><td>{{ part.unit.remaining }}</td></tr>
          <tr><th scope="row">整张工单</th><td>{{ part.order.required }}</td><td>{{ part.order.installed }}</td><td>{{ part.order.remaining }}</td></tr>
          <tr v-if="part.task"><th scope="row">当前工序</th><td>{{ part.task.required }}</td><td>{{ part.task.installed }}</td><td>{{ part.task.remaining }}</td></tr>
        </tbody>
      </table>
      <div v-if="part.task && data.can_execute && data.dependency_ready" class="quantity-box">
        <label for="install-quantity">本次安装数量</label>
        <div class="quantity-input">
          <van-button aria-label="减少数量" :disabled="!!started || io" @click="step(-1)">−</van-button>
          <input id="install-quantity" v-model="quantity" inputmode="decimal" :disabled="!!started || io">
          <van-button aria-label="增加数量" :disabled="!!started || io" @click="step(1)">＋</van-button>
        </div>
      </div>
    </section>

    <section v-if="(data.can_execute && data.dependency_ready) || data.photos.length" class="card assembly-evidence">
      <h2>装配照片</h2>
      <p>已保存 {{ data.photos.length }} 张，完成工序前至少 {{ Math.max(1, data.task.snapshot.min_photos) }} 张</p>
      <div class="photo-strip">
        <button v-for="(photo, index) in data.photos" :key="photo.id" type="button" :aria-label="`查看已保存照片 ${index + 1}`"
          @click="preview(data.photos.map(x => x.url), index)"><img :src="photo.url" alt=""></button>
      </div>
      <p v-if="photos.length" class="muted">照片将随本次确认上传。安装提交关联所选零件，工序提交关联整道工序。</p>
      <div v-if="photos.length" class="photo-strip">
        <div v-for="(url, index) in previews" :key="url">
          <button type="button" :aria-label="`预览待上传照片 ${index + 1}`" @click="preview(previews, index)"><img :src="url" alt=""></button>
          <button type="button" class="text-control" :disabled="!!started || io" @click="photos = photos.filter((_, i) => i !== index)">移除</button>
        </div>
      </div>
      <label v-if="data.can_execute && data.dependency_ready && !started && !io && photos.length < 8" class="capture-control">
        {{ photos.length ? '继续拍照' : '拍照或选择照片' }}
        <input type="file" accept="image/*" capture="environment" aria-label="拍照或选择照片" @change="pickPhoto">
      </label>
      <van-button v-if="data.can_execute && data.dependency_ready && photos.length && !part?.task"
        block plain :disabled="!!started || io" @click="submit('evidence')">保存工序照片</van-button>
    </section>

    <div v-if="data.can_execute && data.dependency_ready" class="station-actions assembly-actions">
      <van-button v-if="part?.task" block type="primary" :disabled="!!started || io || !Number(quantity) || Number(part.task.remaining) <= 0"
        @click="submit('install')">确认安装</van-button>
      <van-button block :type="part?.task ? 'default' : 'primary'" :disabled="!!started || io || !data.can_finish"
        @click="submit('finish')">完成工序</van-button>
    </div>
  </template>
</template>
