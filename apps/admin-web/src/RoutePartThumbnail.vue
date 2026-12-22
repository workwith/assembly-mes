<script setup lang="ts">
import { Picture } from '@element-plus/icons-vue'
import { bom } from '@mes/api-client'
import type { BomNode } from '@mes/shared-types'
import { onMounted, onUnmounted, ref } from 'vue'

const props = defineProps<{ version: number, node?: BomNode }>()
const container = ref<HTMLElement>()
const images = ref<string[]>([])
const visible = ref(false)
const failed = ref(false)
const loading = ref(!!props.node?.media_count)
let observer: IntersectionObserver | undefined

async function load() {
  if (!props.node?.media_count) return
  loading.value = true
  failed.value = false
  images.value = []
  try {
    const media = await bom.nodeMedia(props.version, props.node.id)
    images.value = media.filter(item => item.kind === 'image').map(item => item.url)
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (!loading.value) return
  if (!window.IntersectionObserver) return void load()
  observer = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return
    observer?.disconnect()
    void load()
  }, { rootMargin: '240px' })
  observer.observe(container.value!)
})
onUnmounted(() => observer?.disconnect())
</script>

<template>
  <div ref="container" class="part-thumbnail">
    <button v-if="failed" type="button" @click="load">重新加载</button>
    <button v-else-if="images.length" type="button" class="zoom" :aria-label="`放大 ${node?.position_key} ${node?.name} 零件截图`"
      @click="visible = true">
      <img :src="images[0]" :alt="`${node?.name || '零件'} 缩略图`" @error="failed = true" />
      <span v-if="images.length > 1">{{ images.length }} 张</span>
    </button>
    <template v-else>
      <el-icon :size="19"><Picture /></el-icon>
      {{ loading ? '加载中' : '暂无图片' }}
    </template>
    <el-image-viewer v-if="visible" :url-list="images" teleported hide-on-click-modal @close="visible = false" />
  </div>
</template>

<style scoped>
.part-thumbnail { position: relative; flex: 0 0 60px; height: 60px; display: grid; justify-items: center; align-content: center; gap: 3px; font-size: 12px; color: #667891; background: white; border-radius: 8px; box-shadow: inset 0 0 0 1px var(--line); }
button { position: absolute; inset: 0; padding: 3px; border: 0; border-radius: inherit; background: transparent; color: var(--el-color-primary); font: inherit; cursor: pointer; }
button:hover, button:focus-visible { outline: 2px solid var(--el-color-primary); }
.zoom { cursor: zoom-in; }
img { width: 100%; height: 100%; display: block; object-fit: contain; }
span { position: absolute; right: 1px; bottom: 1px; border-radius: 5px; color: white; background: #142d50cc; font-size: 11px; padding: 0 4px; }
</style>
