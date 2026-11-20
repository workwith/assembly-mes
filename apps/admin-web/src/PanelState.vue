<script setup lang="ts">
import { FolderOpened } from '@element-plus/icons-vue'

defineProps<{ loading?: boolean, title: string, description?: string }>()
</script>

<template>
  <div v-if="loading" class="panel-skeleton" role="status" aria-live="polite">
    <span class="sr-only">正在加载</span>
    <el-skeleton :rows="3" animated />
  </div>
  <div v-else class="panel-state">
    <span class="state-icon" aria-hidden="true"><el-icon><FolderOpened /></el-icon></span>
    <strong>{{ title }}</strong>
    <p v-if="description">{{ description }}</p>
    <slot />
  </div>
</template>
