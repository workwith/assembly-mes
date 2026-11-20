<script setup lang="ts">
import { onUnmounted, ref } from 'vue'

const emit = defineEmits<{ resolved: [identifier: string] }>()
const video = ref<HTMLVideoElement>()
const identifier = ref('')
const message = ref('')
const camera = ref(false)
const canUseCamera = window.isSecureContext && !!navigator.mediaDevices?.getUserMedia
let stream: MediaStream | undefined
let timer: number | undefined
let generation = 0
const canvas = document.createElement('canvas')
const context = canvas.getContext('2d', { willReadFrequently: true })!

function stop() {
  generation += 1
  if (timer !== undefined) window.clearInterval(timer)
  stream?.getTracks().forEach(track => track.stop())
  stream = undefined
  camera.value = false
}

function accept(raw: string) {
  let value = raw.trim()
  if (/^https?:\/\//i.test(value)) {
    try {
      const link = new URL(value)
      value = link.origin === location.origin ? link.searchParams.get('device') ?? '' : ''
    } catch { value = '' }
  }
  if (!/^[A-Za-z0-9_-]{1,85}$/.test(value)) {
    message.value = '二维码内容无效，请扫描设备标识或输入设备序列号。'
    return
  }
  stop()
  message.value = ''
  emit('resolved', value)
}

function imageData(image: CanvasImageSource, width: number, height: number) {
  const ratio = Math.min(1, 1200 / Math.max(width, height))
  canvas.width = Math.round(width * ratio)
  canvas.height = Math.round(height * ratio)
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  return context.getImageData(0, 0, canvas.width, canvas.height)
}

async function start() {
  stop()
  const ticket = generation
  message.value = ''
  try {
    const { default: decode } = await import('jsqr')
    const media = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' } } })
    if (ticket !== generation) { media.getTracks().forEach(track => track.stop()); return }
    stream = media
    video.value!.srcObject = stream
    await video.value!.play()
    if (ticket !== generation) return
    camera.value = true
    timer = window.setInterval(() => {
      const frame = video.value
      if (!frame?.videoWidth) return
      const image = imageData(frame, frame.videoWidth, frame.videoHeight)
      const code = decode(image.data, image.width, image.height)
      if (code) accept(code.data)
    }, 250)
  } catch {
    if (ticket !== generation) return
    stop()
    message.value = '摄像头不可用，请拍摄二维码照片或输入设备序列号。'
  }
}

async function pick(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    const [{ default: decode }, bitmap] = await Promise.all([import('jsqr'), createImageBitmap(file)])
    try {
      const image = imageData(bitmap, bitmap.width, bitmap.height)
      const code = decode(image.data, image.width, image.height)
      if (code) accept(code.data)
      else message.value = '照片里没有识别出二维码，请重新拍摄。'
    } finally {
      bitmap.close()
    }
  } catch {
    message.value = '无法读取二维码照片。'
  }
}

onUnmounted(stop)
</script>

<template>
  <div class="scan-controls">
    <video v-show="camera" ref="video" playsinline muted aria-label="摄像头扫码画面"></video>
    <van-button v-if="canUseCamera" block type="primary" @click="camera ? stop() : start()">
      {{ camera ? '关闭摄像头' : '打开摄像头扫码' }}
    </van-button>
    <label class="capture-control">拍摄二维码照片
      <input type="file" accept="image/*" capture="environment" aria-label="拍摄二维码照片" @change="pick">
    </label>
    <form class="manual-scan" @submit.prevent="accept(identifier)">
      <label>设备序列号或二维码标识<input v-model="identifier" maxlength="100" autocapitalize="characters" autocomplete="off"></label>
      <van-button block native-type="submit" type="primary" :disabled="!identifier.trim()">查找设备</van-button>
    </form>
    <p v-if="message" class="error" role="alert">{{ message }}</p>
  </div>
</template>
