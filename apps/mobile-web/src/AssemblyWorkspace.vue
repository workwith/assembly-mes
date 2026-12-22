<script setup lang="ts">
import AssemblyDiagram from './AssemblyDiagram.vue'
import { assembly, errorMessage } from '@mes/api-client'
import type { AssemblyTaskItem, Profile } from '@mes/shared-types'
import { ref } from 'vue'
import AssemblyTask from './AssemblyTask.vue'

const { profile, visible } = defineProps<{ profile: Profile, visible: boolean }>()
const mode = ref<'home' | 'mine' | 'device' | 'task'>('home')
const selectedSerial = ref('')
const serial = ref('')
const searchedSerial = ref('')
const mine = ref<AssemblyTaskItem[]>([])
const tasks = ref<AssemblyTaskItem[]>([])
const pending = ref(false)
const error = ref('')
const more = ref(false)
const cursor = ref(0)
const lastKey = `mes-last-task-${profile.id}`
const last = ref<{ unit: number, task: number, serial: string }>()
try { last.value = JSON.parse(localStorage.getItem(lastKey) ?? 'null') ?? undefined } catch { /* browser storage unavailable */ }
const labels = { pending: '未开始', in_progress: '进行中', completed: '已完成' }

async function run(action: () => Promise<void>) {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try { await action() } catch (cause) { error.value = errorMessage(cause) } finally { pending.value = false }
}

async function list(reset = true) {
  await run(async () => {
    if (reset) {
      mine.value = []
      more.value = false
      cursor.value = 0
      searchedSerial.value = serial.value.trim()
    }
    mode.value = 'mine'
    const fetched = await assembly.mine(cursor.value, searchedSerial.value)
    mine.value.push(...fetched)
    cursor.value = fetched.at(-1)?.task.id ?? cursor.value
    more.value = fetched.length === 50
  })
}

async function resolve(serialNo: string, completedTask?: number) {
  await run(async () => {
    const device = await assembly.resolve(serialNo)
    selectedSerial.value = device.device.serial_no
    tasks.value = device.tasks
    mode.value = 'device'
    if (completedTask !== undefined) {
      const next = tasks.value.filter(item => item.can_execute && item.dependency_ready
        && item.task.predecessor_ids.includes(completedTask))
      if (next.length === 1) open(next[0]!)
    }
  })
}

function open(item: AssemblyTaskItem) {
  last.value = { unit: item.device.id, task: item.task.id, serial: item.device.serial_no }
  try { localStorage.setItem(lastKey, JSON.stringify(last.value)) } catch { /* draft storage is managed separately */ }
  mode.value = 'task'
}

function resume() {
  if (last.value) mode.value = 'task'
}

function home() {
  if (pending.value) return
  error.value = ''
  mode.value = 'home'
}

function showMine() {
  serial.value = ''
  return list()
}
</script>

<template>
  <section v-if="mode === 'home'" class="mobile-home">
    <div class="mobile-hero">
      <AssemblyDiagram class="diagram" />
      <small>装配 MES</small>
      <h1>移动工作台</h1>
    </div>
    <div class="mobile-home-actions">
      <button class="mobile-action mobile-action-primary" type="button" :disabled="pending" @click="showMine">
        <span class="mobile-action-icon"><van-icon name="todo-list-o" /></span>
        <span class="mobile-action-details"><strong>我的任务</strong><small>查看共享工序，按设备编号查找</small></span>
        <van-icon name="arrow" />
      </button>
      <button class="mobile-action" type="button" :disabled="!last || pending" @click="resume">
        <span class="mobile-action-icon"><van-icon name="clock-o" /></span>
        <span class="mobile-action-details"><strong>继续上次任务</strong><small v-if="last">{{ last.serial }}</small></span>
        <van-icon name="arrow" />
      </button>
    </div>
  </section>
  <template v-else>
    <button class="back-control" type="button" :disabled="pending" @click="home"><van-icon name="arrow-left" /> 返回工作台</button>
    <section v-if="mode === 'mine' || mode === 'device'" class="card station" aria-label="工序列表">
      <h1>{{ mode === 'mine' ? '我的任务' : selectedSerial }}</h1>
      <form v-if="mode === 'mine'" class="mobile-search" @submit.prevent="list()">
        <label class="mobile-search-field"><van-icon name="search" />
          <input v-model="serial" aria-label="设备编号" placeholder="输入设备编号" maxlength="85" :disabled="pending" autocapitalize="characters" autocomplete="off">
        </label>
        <van-button type="primary" native-type="submit" :loading="pending">查找</van-button>
      </form>
      <p v-if="!pending && !(mode === 'mine' ? mine : tasks).length" class="muted mobile-empty">
        {{ searchedSerial && mode === 'mine' ? '未找到此设备编号的未完成工序。' : '暂无可查看的工序。' }}
      </p>
      <button v-for="item in mode === 'mine' ? mine : tasks" :key="item.task.id" class="task-tile mobile-task-row"
        type="button" :disabled="pending" @click="open(item)">
        <span><strong>{{ item.task.snapshot.name }}</strong><small>{{ item.device.serial_no }} · {{ item.task.snapshot.code }}</small></span>
        <span class="task-state" :class="`task-${item.task.status}`">{{ labels[item.task.status] }}
          <small v-if="item.device.order_status === 'paused'">工单已暂停</small>
          <small v-else-if="!item.dependency_ready">等待前置</small>
        </span>
        <van-icon name="arrow" />
      </button>
      <van-button v-if="mode === 'mine' && more" block :loading="pending" @click="list(false)">查看更多任务</van-button>
    </section>
    <AssemblyTask :visible="visible" v-else-if="mode === 'task' && last" :key="last.task" :user="profile.id" :unit="last.unit" :task="last.task"
      @device="resolve" />
  </template>
  <p v-if="pending" role="status" class="muted">正在读取…</p>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
</template>
