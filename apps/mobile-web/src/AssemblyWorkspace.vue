<script setup lang="ts">
import { assembly, errorMessage } from '@mes/api-client'
import type { AssemblyTaskItem, Profile } from '@mes/shared-types'
import { onMounted, ref } from 'vue'
import AssemblyTask from './AssemblyTask.vue'
import DeviceScanner from './DeviceScanner.vue'

const { profile } = defineProps<{ profile: Profile }>()
const mode = ref<'home' | 'scan' | 'mine' | 'device' | 'task'>('home')
const selectedSerial = ref('')
const mine = ref<AssemblyTaskItem[]>([])
const tasks = ref<AssemblyTaskItem[]>([])
const pending = ref(false)
const error = ref('')
const more = ref(false)
const cursor = ref(0)
const lastKey = `mes-last-task-${profile.id}`
const last = ref<{ unit: number, task: number, serial: string }>()
try { last.value = JSON.parse(localStorage.getItem(lastKey) ?? 'null') ?? undefined } catch { /* browser storage unavailable */ }
const labels = { pending: '未开始', in_progress: '进行中', awaiting_inspection: '待质检', completed: '已完成' }

async function run(action: () => Promise<void>) {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try { await action() } catch (cause) { error.value = errorMessage(cause) } finally { pending.value = false }
}

async function list(reset = true) {
  await run(async () => {
    if (reset) { mine.value = []; cursor.value = 0 }
    mode.value = 'mine'
    const list = await assembly.mine(cursor.value)
    mine.value.push(...list)
    cursor.value = list.at(-1)?.task.id ?? cursor.value
    more.value = list.length === 50
  })
}

function scan() { error.value = ''; mode.value = 'scan' }

async function resolve(identifier: string) {
  await run(async () => {
    const device = await assembly.resolve(identifier)
    selectedSerial.value = device.device.serial_no
    tasks.value = device.tasks
    mode.value = 'device'
  })
}

function open(item: AssemblyTaskItem) {
  last.value = { unit: item.device.id, task: item.task.id, serial: item.device.serial_no }
  try { localStorage.setItem(lastKey, JSON.stringify(last.value)) } catch { /* draft storage is managed separately */ }
  mode.value = 'task'
}

function resume() {
  if (!last.value) return
  mode.value = 'task'
}

function home() {
  error.value = ''
  mode.value = 'home'
}

onMounted(() => {
  const code = new URLSearchParams(location.search).get('device')
  if (code) { scan(); void resolve(code) }
})
</script>

<template>
  <section v-if="mode === 'home'" class="card station">
    <h1>移动工作台</h1>
    <div class="station-actions">
      <van-button block type="primary" @click="scan">扫码装配</van-button>
      <van-button block @click="list()">我的任务</van-button>
      <van-button block :disabled="!last" @click="resume">继续上次任务</van-button>
    </div>
    <p v-if="last" class="muted last-device">上次设备 {{ last.serial }}</p>
  </section>
  <template v-else>
    <button class="back-control" type="button" @click="home">‹ 返回工作台</button>
    <section v-if="mode === 'scan'" class="card">
      <h1>扫码装配</h1>
      <DeviceScanner @resolved="resolve" />
      <van-button block plain @click="list()">从我的任务选择设备</van-button>
    </section>
    <section v-else-if="mode === 'mine' || mode === 'device'" class="card station">
      <h1>{{ mode === 'mine' ? '我的任务' : selectedSerial }}</h1>
      <p v-if="!pending && !(mode === 'mine' ? mine : tasks).length" class="muted">暂无可查看的工序。</p>
      <button v-for="item in mode === 'mine' ? mine : tasks" :key="item.task.id" class="task-tile" type="button" @click="open(item)">
        <span><strong>{{ item.task.snapshot.name }}</strong><small>{{ item.device.serial_no }} · {{ item.task.snapshot.code }}</small></span>
        <span class="task-state">{{ labels[item.task.status] }}<small v-if="!item.dependency_ready">等待前置</small></span>
      </button>
      <van-button v-if="mode === 'mine' && more" block :loading="pending" @click="list(false)">查看更多任务</van-button>
    </section>
    <AssemblyTask v-else-if="mode === 'task' && last" :key="last.task" :user="profile.id" :unit="last.unit" :task="last.task"
      @device="resolve" />
  </template>
  <p v-if="pending" role="status">正在读取…</p>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
</template>
