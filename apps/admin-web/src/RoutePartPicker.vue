<script setup lang="ts">
import { Search } from '@element-plus/icons-vue'
import { bom, errorMessage } from '@mes/api-client'
import type { BomNode, BomNodeDetail, RouteAsset } from '@mes/shared-types'
import type { ElTree } from 'element-plus'
import { computed, ref, watch } from 'vue'
import PanelState from './PanelState.vue'

type Purpose = 'install' | 'reference'
interface TreeNode extends BomNode { children: TreeNode[] }

const props = defineProps<{ nodes: BomNode[], bomVersion: number, mode: 'material' | 'media', linkedIds?: number[] }>()
const emit = defineEmits<{ material: [BomNode[], Purpose], media: [RouteAsset] }>()
const search = ref('')
const treeRef = ref<InstanceType<typeof ElTree>>()
const selected = ref<TreeNode>()
const checkedIds = ref<Set<number>>(new Set())
const useChecks = ref(false)
const purpose = ref<Purpose>('reference')
const detail = ref<BomNodeDetail>()
const busy = ref(false)
const error = ref('')
const imageIndex = ref(0)
let detailRequest = 0
const images = computed(() => detail.value?.media.filter(item => item.kind === 'image') ?? [])
const currentImage = computed(() => images.value[imageIndex.value])
const linked = computed(() => new Set(props.linkedIds ?? []))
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
const leavesByNode = computed(() => {
  const byId = new Map<number, number[]>()
  function collect(node: TreeNode): number[] {
    const items = node.children.length ? node.children.flatMap(collect) : linked.value.has(node.id) ? [] : [node.id]
    byId.set(node.id, items)
    return items
  }
  tree.value.forEach(collect)
  return byId
})
const candidates = computed(() => {
  if (useChecks.value) return props.nodes.filter(node => checkedIds.value.has(node.id) && !linked.value.has(node.id))
  const node = selected.value
  return node && !linked.value.has(node.id) ? [node] : []
})
watch(search, value => treeRef.value?.filter(value))

function filter(text: string, row: TreeNode) {
  const query = text.trim().toLowerCase()
  return !query || [row.name || '未填写名称', row.position_key, row.code, row.specification]
    .some(value => value?.toLowerCase().includes(query))
}

function checkboxState(node: TreeNode) {
  const leaves = leavesByNode.value.get(node.id) ?? []
  const count = leaves.reduce((sum, id) => sum + Number(checkedIds.value.has(id)), 0)
  return { disabled: !leaves.length, checked: leaves.length > 0 && count === leaves.length,
    mixed: count > 0 && count < leaves.length }
}

function toggle(node: TreeNode, checked: boolean) {
  useChecks.value = true
  const next = new Set(checkedIds.value)
  for (const id of leavesByNode.value.get(node.id) ?? []) {
    if (checked) next.add(id)
    else next.delete(id)
  }
  checkedIds.value = next
  if (selected.value?.id !== node.id) void choose(node)
}

async function choose(node: TreeNode) {
  const request = ++detailRequest
  selected.value = node
  detail.value = undefined
  imageIndex.value = 0
  error.value = ''
  busy.value = true
  try {
    const result = await bom.node(props.bomVersion, node.id)
    if (request === detailRequest) detail.value = result
  } catch (cause) {
    if (request === detailRequest) error.value = errorMessage(cause)
  } finally {
    if (request === detailRequest) busy.value = false
  }
}

function citeImage() {
  const item = currentImage.value
  if (item) emit('media', { id: item.id, source: 'bom', name: item.title, kind: item.kind, url: item.url })
}
</script>

<template>
  <div class="route-picker">
    <div>
      <el-input v-model="search" :prefix-icon="Search" placeholder="搜索名称、位置或编码" aria-label="搜索 BOM 安装位置" clearable />
      <p v-if="mode === 'material'" class="route-picker-help">勾选组件可选中其全部下级零件。已关联的位置会跳过。</p>
      <div class="tree-body route-picker-tree">
        <el-tree ref="treeRef" :data="tree" node-key="id" highlight-current :expand-on-click-node="false"
          :default-expanded-keys="tree.map(node => node.id)" :filter-node-method="filter" @node-click="choose">
          <template #default="{ data }">
            <span class="route-picker-tree-row">
              <input v-if="mode === 'material'" type="checkbox"
                :aria-label="`选择 ${data.position_key} · ${data.name || '未填写名称'}`"
                :checked="checkboxState(data).checked" :indeterminate.prop="checkboxState(data).mixed"
                :disabled="checkboxState(data).disabled" @click.stop
                @change="toggle(data, ($event.target as HTMLInputElement).checked)">
              <span class="tree-label">{{ data.position_key }} · {{ data.name || '未填写名称' }}</span>
            </span>
          </template>
        </el-tree>
      </div>
    </div>
    <div class="route-picker-selection">
      <PanelState v-if="!selected" title="选择一个安装位置查看截图" />
      <template v-else>
        <h3>{{ selected.name || '未填写名称' }}</h3>
        <p>位置 {{ selected.position_key }} · 单台需求 {{ selected.unit_quantity }} {{ selected.unit }}</p>
        <p v-if="selected.specification || selected.material_grade">
          {{ [selected.specification, selected.material_grade].filter(Boolean).join(' · ') }}
        </p>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
        <PanelState v-else-if="busy || !currentImage" :loading="busy" title="该安装位置暂无截图" />
        <div v-else class="route-picker-media" aria-label="BOM 三维截图">
          <el-image :src="currentImage.url" :alt="`${selected.name || '未填写名称'} 三维截图 ${imageIndex + 1}`" fit="contain"
            :preview-src-list="images.map(item => item.url)" :initial-index="imageIndex" preview-teleported hide-on-click-modal />
          <div v-if="images.length > 1" class="actions">
            <el-button size="small" :disabled="imageIndex === 0" @click="imageIndex--">上一张</el-button>
            <span>{{ imageIndex + 1 }} / {{ images.length }}</span>
            <el-button size="small" :disabled="imageIndex === images.length - 1" @click="imageIndex++">下一张</el-button>
          </div>
          <el-button v-if="mode === 'media'" size="small" @click="citeImage">引用截图</el-button>
        </div>
      </template>
    </div>
    <div v-if="mode === 'material'" class="route-picker-footer">
      <label class="inline-filter">关联用途
        <select v-model="purpose" aria-label="关联用途"><option value="reference">参考</option><option value="install">安装</option></select>
      </label>
      <span v-if="useChecks">已选 {{ candidates.length }} 个零件</span>
      <el-button type="primary" :disabled="!candidates.length" @click="emit('material', candidates, purpose)">
        {{ useChecks ? '关联所选零件' : selected?.children.length ? '仅关联此组件位置' : '关联该位置' }}
      </el-button>
    </div>
  </div>
</template>
