<script setup lang="ts">
import { Search } from '@element-plus/icons-vue'
import { bom, errorMessage } from '@mes/api-client'
import type { BomNode, BomNodeDetail, RouteAsset } from '@mes/shared-types'
import type { ElTree } from 'element-plus'
import { computed, ref, watch } from 'vue'
import PanelState from './PanelState.vue'

const props = defineProps<{ nodes: BomNode[], bomVersion: number, mode: 'material' | 'media' }>()
const emit = defineEmits<{ material: [BomNode], media: [RouteAsset] }>()
interface TreeNode extends BomNode { children: TreeNode[] }
const search = ref('')
const treeRef = ref<InstanceType<typeof ElTree>>()
const selected = ref<BomNode>()
const detail = ref<BomNodeDetail>()
const busy = ref(false)
const error = ref('')
const tree = computed(() => {
  const byId = new Map(props.nodes.map(node => [node.id, { ...node, children: [] } as TreeNode]))
  const roots: TreeNode[] = []
  for (const node of byId.values()) {
    const parent = node.parent_id != null ? byId.get(node.parent_id) : undefined
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  return roots
})
watch(search, value => treeRef.value?.filter(value))

function filter(text: string, row: TreeNode) {
  const query = text.trim().toLowerCase()
  return !query || [row.name, row.position_key, row.code, row.specification]
    .some(value => value?.toLowerCase().includes(query))
}

async function choose(node: BomNode) {
  selected.value = node
  detail.value = undefined
  error.value = ''
  if (props.mode !== 'media') return
  busy.value = true
  try {
    const result = await bom.node(props.bomVersion, node.id)
    if (selected.value?.id === node.id) detail.value = result
  } catch (cause) {
    if (selected.value?.id === node.id) error.value = errorMessage(cause)
  } finally {
    if (selected.value?.id === node.id) busy.value = false
  }
}
</script>

<template>
  <div class="route-picker">
    <div>
      <el-input v-model="search" :prefix-icon="Search" placeholder="搜索名称、位置或编码" aria-label="搜索 BOM 安装位置" clearable />
      <div class="tree-body route-picker-tree">
        <el-tree ref="treeRef" :data="tree" node-key="id" highlight-current :expand-on-click-node="false"
          :default-expanded-keys="tree.map(node => node.id)" :filter-node-method="filter" @node-click="choose">
          <template #default="{ data }"><span class="tree-label">{{ data.position_key }} · {{ data.name }}</span></template>
        </el-tree>
      </div>
    </div>
    <div class="route-picker-selection">
      <PanelState v-if="!selected" title="选择一个安装位置" />
      <template v-else>
        <h3>{{ selected.name }}</h3>
        <p>位置 {{ selected.position_key }} · 单台需求 {{ selected.unit_quantity }} {{ selected.unit }}</p>
        <p v-if="selected.specification">{{ selected.specification }}</p>
        <el-button v-if="mode === 'material'" type="primary" @click="emit('material', selected)">关联该位置</el-button>
        <template v-else>
          <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
          <PanelState v-else-if="busy || !detail?.media.length" :loading="busy" title="该安装位置暂无截图" />
          <div v-else class="route-picker-media">
            <template v-for="item in detail.media" :key="item.id">
              <div v-if="item.kind === 'image'">
                <el-image :src="item.url" :alt="item.title" fit="contain" />
                <el-button size="small" @click="emit('media', { id: item.id, source: 'bom', name: item.title, kind: item.kind, url: item.url })">
                  引用截图
                </el-button>
              </div>
            </template>
          </div>
        </template>
      </template>
    </div>
  </div>
</template>
