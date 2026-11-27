<script setup lang="ts">
import { ApiError, assembly, errorMessage } from '@mes/api-client'
import type { AssemblyPart, AssemblyReceipt, AssemblyTask } from '@mes/shared-types'
import { showConfirmDialog, showImagePreview } from 'vant'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { accessDraft, compactPhoto, submissionKey, type Action, type Draft, type DraftInput, type TaskDraft } from './assemblyDraft'
import './assembly.css'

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
  return [...entries].map(([id, group]) => {
    const installations = group.parts.filter(item => item.task)
    return {
      id: id === null ? 'root' : String(id),
      ...group,
      installationCount: installations.length,
      installedCount: installations.filter(item => Number(item.task?.remaining) <= 0).length,
    }
  })
})
const groupStorageKey = computed(() => data.value
  ? 'mes-folded-material-groups:' + JSON.stringify([props.user, data.value.device.work_order_id, data.value.task.snapshot.code])
  : '')
const foldedGroups = ref<string[]>([])
watch(groupStorageKey, key => {
  foldedGroups.value = []
  if (!key) return
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? '[]')
    if (Array.isArray(saved)) foldedGroups.value = saved.filter((id): id is string => typeof id === 'string')
  } catch { /* Continue with expanded groups when storage is unavailable. */ }
}, { flush: 'sync' })
function toggleGroup(id: string) {
  foldedGroups.value = foldedGroups.value.includes(id)
    ? foldedGroups.value.filter(group => group !== id)
    : [...foldedGroups.value, id]
  try { localStorage.setItem(groupStorageKey.value, JSON.stringify(foldedGroups.value)) } catch { /* Keep this session's setting. */ }
}
const partName = (item: AssemblyPart) => item.requirement.snapshot.name || '未填写名称'
const materialThumbnail = (item: AssemblyPart) => item.requirement.snapshot.media.find(media => media.kind === 'image')?.url
const positions = ref<Record<string, DraftInput>>({})
const positionKey = (id?: number) => id === undefined ? 'operation' : String(id)
const activeDraftKey = computed(() => positionKey(requirement.value))
const emptyDraft: DraftInput = { quantity: '1', photos: [] }
const activeDraft = computed(() => positions.value[activeDraftKey.value] ?? emptyDraft)
function updateDraft(change: Partial<DraftInput>) {
  positions.value[activeDraftKey.value] = { ...activeDraft.value, ...change }
}
const quantity = computed({ get: () => activeDraft.value.quantity, set: value => updateDraft({ quantity: value }) })
const photos = computed({ get: () => activeDraft.value.photos, set: value => updateDraft({ photos: value }) })
const otherDrafts = computed(() => Object.entries(positions.value)
  .filter(([position, draft]) => position !== activeDraftKey.value && draft.photos.length > 0))
const partInstalled = computed(() => !!part.value?.task && Number(part.value.task.remaining) <= 0)
const partPhotoTarget = computed(() => part.value?.task ? part.value.requirement.id : undefined)
const onOverview = computed(() => requirement.value === undefined)
const visiblePhotos = computed(() => data.value?.photos.filter(photo =>
  photo.requirement_id === (partPhotoTarget.value ?? null),
) ?? [])
const showEvidence = computed(() => onOverview.value
  ? data.value?.can_finish || data.value?.task.status === 'completed'
  : partPhotoTarget.value !== undefined
    && ((data.value?.can_execute && data.value.dependency_ready) || visiblePhotos.value.length > 0))
const requiredOperationPhotos = computed(() => Math.max(1, data.value?.task.snapshot.min_photos ?? 0))
const enoughOperationPhotos = computed(() => visiblePhotos.value.length + photos.value.length >= requiredOperationPhotos.value)
const tooManyDraftPhotos = computed(() => photos.value.length > 8)
const missingPhotos = computed(() => data.value?.parts.filter(item => item.photo_required
  && Number(item.task?.remaining) <= 0 && !item.has_completion_photo) ?? [])
const canSavePhotos = computed(() => partPhotoTarget.value === undefined || Number(part.value?.task?.installed) > 0)
function partPhotoState(item: AssemblyPart) {
  if (item.photo_required && Number(item.task?.remaining) > 0) return '装齐后必拍'
  if (item.has_completion_photo) return '已拍照'
  return item.photo_required ? '待拍照' : '拍照可选'
}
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
const snapshot = (action: Action, photoChange?: { id: number, file?: File }): Draft => ({
  key: submissionKey(), action, requirement: requirement.value, quantity: quantity.value,
  evidenceFor: action === 'evidence' ? partPhotoTarget.value : undefined,
  photoId: photoChange?.id,
  photos: photoChange ? (photoChange.file ? [photoChange.file] : []) : [...photos.value],
  attempted: true,
})

function save(pending = started.value) {
  const value: TaskDraft = {
    requirement: requirement.value,
    pending: pending && { ...pending, photos: [...pending.photos] },
    positions: Object.fromEntries(Object.entries(positions.value).map(([position, draft]) =>
      [position, { quantity: draft.quantity, photos: [...draft.photos] }],
    )),
  }
  const next = writes.catch(() => undefined).then(() => accessDraft(key, value))
  writes = next
  return next
}

watch(photos, files => {
  previews.value.forEach(URL.revokeObjectURL)
  previews.value = files.map(file => URL.createObjectURL(file))
}, { flush: 'sync' })
watch([quantity, requirement, photos], () => {
  if (hydrated.value && !started.value && !io.value) {
    void save().catch(() => { error.value = '无法保存本机草稿，请检查浏览器存储。' })
  }
})
onUnmounted(() => previews.value.forEach(URL.revokeObjectURL))

async function load() {
  data.value = await assembly.task(props.unit, props.task)
  if (started.value) return
  // Older clients let users take whole-operation photos while viewing a reference item.
  const referenceKeys = data.value.parts.filter(item => !item.task)
    .map(item => positionKey(item.requirement.id))
    .filter(position => positions.value[position]?.photos.length)
  if (referenceKeys.length) {
    const operationDraft = positions.value.operation ?? emptyDraft
    positions.value.operation = {
      ...operationDraft,
      photos: [...operationDraft.photos, ...referenceKeys.flatMap(position => positions.value[position].photos)],
    }
    for (const position of referenceKeys) delete positions.value[position]
    await save()
  }
}

onMounted(async () => {
  try {
    const draft = await accessDraft(key)
    if (draft && 'positions' in draft) {
      positions.value = draft.positions
      requirement.value = draft.pending?.requirement ?? draft.requirement
      started.value = draft.pending
    } else if (draft) {
      requirement.value = draft.requirement
      positions.value[activeDraftKey.value] = { quantity: draft.quantity, photos: draft.photos }
      if (draft.attempted) started.value = draft
    }
  } catch { error.value = '无法读取本机草稿。' }
  hydrated.value = true
  try { await load() } catch (cause) { error.value = errorMessage(cause) }
  if (started.value) await check()
})

function selectPart(id?: number) {
  error.value = ''
  requirement.value = id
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
    await save()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally { io.value = false }
}

async function removePhoto(id: number) {
  try {
    await showConfirmDialog({
      title: '删除这张照片？',
      message: '照片将从当前工序中撤下。必拍照片需要重新补齐。',
      confirmButtonText: '删除',
    })
  } catch { return }
  if (!started.value) await submit('remove_photo', { id })
}

async function replacePhoto(id: number, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || started.value || io.value) return
  io.value = true
  let processed: File
  try {
    processed = await compactPhoto(file)
  } catch (cause) {
    error.value = errorMessage(cause)
    return
  } finally { io.value = false }
  await submit('replace_photo', { id, file: processed })
}

function preview(images: string[], startPosition = 0) {
  if (images.length) showImagePreview({ images, startPosition, closeable: true, loop: false, maxZoom: 5 })
}

async function success(result: AssemblyReceipt) {
  notice.value = {
    install: `安装已保存，数量 ${result.quantity}`, evidence: result.requirement_id ? '零件照片已保存' : '工序照片已保存',
    finish: '工序已完成',
    inspect: '历史装配记录已确认',
    remove_photo: '照片已删除',
    replace_photo: '新照片已保存',
  }[result.kind]
  started.value = undefined
  lookedUp.value = false
  if (result.kind === 'evidence') {
    photos.value = []
    requirement.value = undefined
  } else if (result.kind === 'install' || result.kind === 'finish') {
    delete positions.value[activeDraftKey.value]
  }
  try { await save() } catch { error.value = '服务器已保存，但本机旧草稿尚未清除。' }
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

async function submit(action?: Action, photoChange?: { id: number, file?: File }) {
  if (io.value || (started.value && !lookedUp.value)) return
  io.value = true
  progress.value = 0
  notice.value = ''
  error.value = ''
  try {
    if (!started.value) {
      if (!action) return
      const draft = snapshot(action, photoChange)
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
    if (draft.photoId !== undefined) body.set('photo_id', String(draft.photoId))
    if (draft.action === 'install') {
      body.set('requirement_id', String(draft.requirement))
      body.set('quantity', draft.quantity)
    }
    if (draft.action === 'evidence' && draft.evidenceFor !== undefined) {
      body.set('requirement_id', String(draft.evidenceFor))
    }
    for (const photo of draft.photos) body.append('photos', photo)
    const result = await assembly.submit(props.unit, props.task, body, percent => { progress.value = percent })
    await success(result)
  } catch (cause) {
    if (cause instanceof ApiError && [400, 403, 409, 413, 422].includes(cause.status)
        && cause.code !== 'ASSEMBLY_KEY_CONFLICT') {
      started.value = undefined
      error.value = errorMessage(cause)
      await save().catch(() => { /* previous key can still be queried after reload */ })
      await load().catch(() => undefined)
    } else {
      await checkCurrent()
    }
  } finally { io.value = false }
}
</script>

<template>
  <div class="assembly-screen">
    <header v-if="data" class="task-context" aria-label="当前设备和工序">
      <div class="task-context-copy">
        <button type="button" class="task-device" @click="emit('device', data.device.serial_no)">
          <span>{{ data.device.serial_no }}</span><van-icon name="arrow" aria-hidden="true" />
        </button>
        <h1 :title="data.task.snapshot.name">{{ data.task.snapshot.name }}</h1>
      </div>
      <span class="task-context-state" :data-state="data.task.status">{{ stateLabels[data.task.status] }}</span>
    </header>
    <p v-if="!data && !error" class="card assembly-alert" role="status">正在读取任务…</p>
    <p v-if="error" class="error assembly-alert" role="alert">{{ error }}</p>
    <p v-if="notice" class="assembly-alert success" role="status">{{ notice }}</p>
    <section v-if="started" class="card submission-card" aria-label="提交状态">
      <h2>{{ io ? '正在提交' : '等待确认' }}</h2>
      <p v-if="io" role="status">{{ progress < 100 && progress > 0 ? `上传中 ${progress}%` : '正在等待服务器确认…' }}</p>
      <p v-else>提交结果待确认，草稿已保存在本机。</p>
      <progress v-if="io && progress > 0 && progress < 100" :value="progress" max="100" aria-label="照片上传进度"></progress>
      <code>{{ started.key }}</code>
      <van-button block :disabled="io" @click="check">查询提交结果</van-button>
      <van-button v-if="lookedUp" block :disabled="io" @click="submit()">使用原编号重试</van-button>
    </section>
    <template v-if="data">
      <section class="card task-guidance" aria-label="工序指导">
        <p class="task-code">{{ data.task.snapshot.code }}</p>
        <p v-if="data.device.order_status !== 'issued'">工单当前不可执行。</p>
        <template v-if="data.prerequisites.length">
          <p>前置工序{{ data.dependency_ready ? '已完成' : '尚未全部完成' }}</p>
          <ul class="prerequisites" aria-label="前置工序">
            <li v-for="prerequisite in data.prerequisites" :key="prerequisite.code">
              {{ prerequisite.code }} · {{ prerequisite.name }} · {{ stateLabels[prerequisite.status] }}
            </li>
          </ul>
        </template>
        <p v-if="data.unallocated.length" class="error">新增需求待管理员分配工序 · {{ data.unallocated.join('、') }}</p>
        <details class="guidance-details" open>
          <summary>装配指导</summary>
          <p v-if="data.task.snapshot.instruction" class="instruction">{{ data.task.snapshot.instruction }}</p>
          <p v-else-if="!data.task.snapshot.media.length" class="muted">暂无装配指导。</p>
          <div class="photo-strip" v-if="data.task.snapshot.media.some(x => x.kind === 'image')">
            <button v-for="(image, index) in data.task.snapshot.media.filter(x => x.kind === 'image')" :key="image.url"
              type="button" :aria-label="`查看工序图 ${index + 1}`"
              @click="preview(data.task.snapshot.media.filter(x => x.kind === 'image').map(x => x.url), index)"><img :src="image.url" alt=""></button>
          </div>
          <a v-for="file in data.task.snapshot.media.filter(x => x.kind !== 'image')" :key="file.url"
            :href="file.url" target="_blank" rel="noopener">{{ file.name }}</a>
        </details>
      </section>

      <van-button v-if="data.task.status === 'completed'" block type="primary" class="next-task"
        @click="emit('device', data.device.serial_no, data.task.id)">下一道工序</van-button>

      <section v-if="!part" class="card" aria-label="工序用料">
        <h2>工序用料</h2>
        <p v-if="!data.parts.length" class="muted">此工序没有分配零件。</p>
        <div v-for="group in groups" :key="group.id" class="part-group">
          <h3><button type="button" class="part-group-toggle"
            :aria-expanded="!foldedGroups.includes(group.id)" :aria-controls="`parts-${group.id}`"
            @click="toggleGroup(group.id)">
            <van-icon :name="foldedGroups.includes(group.id) ? 'arrow' : 'arrow-down'" aria-hidden="true" />
            <span>{{ group.label }}<small>{{ group.parts.length }} 个零件<span v-if="group.installationCount">
              · 已装齐 {{ group.installedCount }}/{{ group.installationCount }}</span></small></span>
          </button></h3>
          <div v-show="!foldedGroups.includes(group.id)" :id="`parts-${group.id}`">
          <button v-for="item in group.parts" :key="item.requirement.id" type="button" class="task-tile material-tile"
            :class="{ 'critical-material': item.critical }" :disabled="!!started || io" @click="selectPart(item.requirement.id)">
            <img v-if="materialThumbnail(item)" :src="materialThumbnail(item)" alt="" loading="lazy" width="48" height="48">
            <span class="material-tile-content">
              <strong>{{ partName(item) }}</strong>
              <span v-if="item.critical" class="critical-chip"><van-icon name="warning-o" aria-hidden="true" />关键零件</span>
              <small>位置 {{ item.requirement.position_key }}</small>
              <small v-if="item.task" class="material-tile-quantities">需装 {{ item.task.required }} · 已装 {{ item.task.installed }} · 剩余 {{ item.task.remaining }} {{ item.requirement.snapshot.unit }}</small>
              <small v-else>参考</small>
              <small v-if="item.task" class="part-evidence-state" :class="{ 'draft-marker': item.photo_required && !item.has_completion_photo }">
                {{ Number(item.task.remaining) <= 0 ? '已装齐' : Number(item.task.installed) > 0 ? '安装中' : '未安装' }} · {{ partPhotoState(item) }}
              </small>
              <small v-if="positions[positionKey(item.requirement.id)]?.photos.length" class="draft-marker">
                {{ positions[positionKey(item.requirement.id)]?.photos.length }} 张待上传照片
              </small>
            </span>
          </button>
          </div>
        </div>
      </section>

      <section v-else class="card assembly-part" aria-label="零件详情">
        <button type="button" class="text-control" :disabled="!!started || io" @click="selectPart()">‹ 工序用料</button>
        <div class="part-detail-title">
          <h2>{{ part.requirement.snapshot.name || '未填写名称' }}</h2>
          <span v-if="part.critical" class="critical-chip"><van-icon name="warning-o" aria-hidden="true" />关键零件</span>
        </div>
        <div class="part-reference">
          <dl class="part-meta">
            <dt>物料编码</dt><dd>{{ part.requirement.snapshot.code || '—' }}</dd>
            <dt>规格</dt><dd>{{ part.requirement.snapshot.specification || '—' }}</dd>
            <dt>材质</dt><dd>{{ part.requirement.snapshot.material_grade || '—' }}</dd>
            <dt>安装位置</dt><dd>{{ part.requirement.position_key }}</dd>
          </dl>
          <div v-if="part.requirement.snapshot.media.some(x => x.kind === 'image')" class="photo-strip part-images">
            <button v-for="(image, index) in part.requirement.snapshot.media.filter(x => x.kind === 'image')" :key="image.url"
              type="button" :aria-label="`查看三维截图 ${index + 1}`"
              @click="preview(part.requirement.snapshot.media.filter(x => x.kind === 'image').map(x => x.url), index)">
              <img :src="image.url" alt=""><van-icon name="expand-o" aria-hidden="true" />
            </button>
          </div>
        </div>
        <dl class="part-meta part-path"><dt>BOM 层级</dt>
          <dd>{{ part.hierarchy.map(name => name || '未填写名称').join(' / ') }}</dd>
        </dl>
        <p v-if="part.requirement.snapshot.instruction" class="instruction">{{ part.requirement.snapshot.instruction }}</p>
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
        <p v-if="partInstalled" class="part-installed"><van-icon name="checked" aria-hidden="true" /> 本工序此零件已装齐 · {{ partPhotoState(part) }}</p>
        <div v-else-if="part.task && data.can_execute && data.dependency_ready" class="quantity-box">
          <label for="install-quantity">本次安装数量</label>
          <div class="quantity-input">
            <van-button aria-label="减少数量" :disabled="!!started || io" @click="step(-1)">−</van-button>
            <input id="install-quantity" v-model="quantity" inputmode="decimal" :disabled="!!started || io">
            <van-button aria-label="增加数量" :disabled="!!started || io" @click="step(1)">＋</van-button>
          </div>
        </div>
      </section>

      <section v-if="showEvidence" class="card assembly-evidence">
        <h2>{{ onOverview ? '工序整体照片' : '零件安装照片' }}</h2>
        <p class="evidence-count">已保存 {{ visiblePhotos.length }} 张<span v-if="photos.length"> · 待上传 {{ photos.length }} 张</span></p>
        <p v-if="onOverview && data.task.status !== 'completed'" class="evidence-count">
          完成工序前至少需要 {{ requiredOperationPhotos }} 张整体照片。
        </p>
        <p v-else-if="part?.photo_required" class="evidence-count">此位置装齐后至少保存一张照片。</p>
        <p v-else-if="!onOverview" class="evidence-count">此位置拍照可选。</p>
        <p v-if="tooManyDraftPhotos" class="error">每次最多上传 8 张照片，请移除多余草稿。</p>
        <div class="photo-strip">
          <div v-for="(photo, index) in visiblePhotos" :key="photo.id" class="saved-photo">
            <button type="button" :aria-label="`查看已保存照片 ${index + 1}`"
              @click="preview(visiblePhotos.map(x => x.url), index)"><img :src="photo.url" alt=""></button>
            <template v-if="data.can_change_photos">
              <label class="text-control photo-retake">
                重拍<input type="file" accept="image/*" capture="environment" :aria-label="`重拍照片 ${index + 1}`"
                  :disabled="!!started || io" @change="replacePhoto(photo.id, $event)">
              </label>
              <button v-if="data.task.status !== 'completed'" type="button" class="text-control"
                :aria-label="`删除照片 ${index + 1}`" :disabled="!!started || io" @click="removePhoto(photo.id)">删除</button>
            </template>
          </div>
        </div>
        <p v-if="photos.length && !canSavePhotos" class="muted">首次安装时随「确认安装」保存照片。</p>
        <div v-if="photos.length" class="photo-strip">
          <div v-for="(url, index) in previews" :key="url">
            <button type="button" :aria-label="`预览待上传照片 ${index + 1}`" @click="preview(previews, index)"><img :src="url" alt=""></button>
            <button type="button" class="text-control" :disabled="!!started || io" @click="photos = photos.filter((_, i) => i !== index)">移除</button>
          </div>
        </div>
        <label v-if="data.can_execute && data.dependency_ready && !started && !io && photos.length < 8" class="capture-control">
          <span><van-icon name="photograph" aria-hidden="true" /> {{ photos.length ? '继续拍照' : '拍照或选择照片' }}</span>
          <input type="file" accept="image/*" capture="environment" aria-label="拍照或选择照片" @change="pickPhoto">
        </label>
        <van-button v-if="data.can_execute && data.dependency_ready && photos.length && canSavePhotos"
          block plain :disabled="!!started || io || tooManyDraftPhotos" @click="submit('evidence')">
          {{ partPhotoTarget === undefined ? '保存工序照片' : '保存零件照片' }}
        </van-button>
      </section>

      <div v-if="data.can_execute && data.dependency_ready && (onOverview || part?.task)" class="station-actions assembly-actions">
        <p v-if="onOverview && otherDrafts.length" class="pending-photo-note">零件还有照片草稿。保存或移除后可完成工序。</p>
        <p v-else-if="onOverview && missingPhotos.length" class="pending-photo-note">
          待拍照 · {{ missingPhotos.slice(0, 2).map(item => partName(item) + '（' + item.requirement.position_key + '）').join('、') }}
          <span v-if="missingPhotos.length > 2">等 {{ missingPhotos.length }} 个位置</span>
        </p>
        <van-button v-if="part?.task" block type="primary" :disabled="!!started || io || !Number(quantity) || partInstalled"
          @click="submit('install')">确认安装</van-button>
        <van-button v-if="onOverview" block type="primary"
          :disabled="!!started || io || !data.can_finish || !enoughOperationPhotos || tooManyDraftPhotos || !!otherDrafts.length"
          @click="submit('finish')">完成工序</van-button>
      </div>
    </template>
  </div>
</template>
