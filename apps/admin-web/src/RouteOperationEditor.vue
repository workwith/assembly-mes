<script setup lang="ts">
import { Link, Paperclip, Picture, Plus, Upload } from '@element-plus/icons-vue'
import type { BomNode, OperationMedia, RouteAsset, RouteOperation } from '@mes/shared-types'
import { computed, ref } from 'vue'
import RoutePartThumbnail from './RoutePartThumbnail.vue'

const props = defineProps<{
  operation: RouteOperation, operations: RouteOperation[], nodes: BomNode[], bomVersion: number,
  assets: RouteAsset[], readonly: boolean, busy: boolean,
}>()
const emit = defineEmits<{ choose: ['material' | 'media'], upload: [File], remove: [] }>()
const availableUploads = computed(() => props.assets.filter(asset => asset.source === 'upload'
  && !props.operation.media?.some(link => link.source === asset.source && link.id === asset.id)))
const editable = computed(() => !props.readonly && !props.busy)
const nodeById = computed(() => new Map(props.nodes.map(node => [node.id, node])))
const assetById = computed(() => new Map(props.assets.map(asset => [asset.source + ':' + asset.id, asset])))
const reusedAsset = ref<number>()

function preview(link: OperationMedia) {
  return assetById.value.get(link.source + ':' + link.id)
}

function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) emit('upload', file)
  input.value = ''
}

function reuseUpload(id: number) {
  props.operation.media?.push({ source: 'upload', id })
  reusedAsset.value = undefined
}
</script>

<template>
  <div class="route-editor-body">
    <div class="route-section-title"><h3>基本信息</h3>
      <el-button v-if="editable" link type="danger" @click="emit('remove')">移除工序</el-button>
    </div>
    <fieldset :disabled="!editable">
      <div class="form-grid route-form">
        <label>工序编号<el-input v-model="operation.code" maxlength="80" required :disabled="!editable" /></label>
        <label>工序名称<el-input v-model="operation.name" maxlength="200" required :disabled="!editable" /></label>
        <label>工位<el-input v-model="operation.workstation" maxlength="120" :disabled="!editable" /></label>
        <label>排序<input v-model.number="operation.sequence" type="number" min="1" max="100000" required></label>
      </div>
      <label>工序描述<el-input v-model="operation.description" type="textarea" :rows="2" maxlength="4000" :disabled="!editable" /></label>
      <label class="route-instruction">装配指导<el-input v-model="operation.instruction" type="textarea" :rows="3" maxlength="12000" :disabled="!editable" /></label>
    </fieldset>

    <section class="route-section">
      <h3>装配规则</h3>
      <div class="route-rules">
        <el-checkbox v-model="operation.quantity_confirmation" :disabled="!editable">数量确认</el-checkbox>
        <el-checkbox v-model="operation.photo_required" :disabled="!editable"
          @change="operation.min_photos = operation.photo_required ? Math.max(operation.min_photos ?? 0, 1) : 0">提高工序照片要求</el-checkbox>
        <label v-if="operation.photo_required" class="inline-filter">最少照片
          <input v-model.number="operation.min_photos" type="number" min="1" max="50" :disabled="!editable" required>
        </label>
        <span class="route-helper">每道工序至少保留 1 张照片。</span>
      </div>
    </section>

    <section class="route-section">
      <h3>前置工序</h3>
      <p class="route-helper">无前置的工序可以并行；依赖多项时须等待全部完成。</p>
      <el-select v-model="operation.depends_on" multiple filterable clearable aria-label="前置工序" placeholder="选择需要先完成的工序" :disabled="!editable">
        <template v-for="item in operations" :key="item.key">
          <el-option v-if="item.key !== operation.key" :value="item.key" :label="`${item.code} · ${item.name}`" />
        </template>
      </el-select>
    </section>

    <section class="route-section">
      <div class="route-section-title"><h3>工序用料</h3>
        <el-button v-if="editable" :icon="Plus" @click="emit('choose', 'material')">关联 BOM 零件</el-button>
      </div>
      <p class="route-helper">安装量按单台设备分配。勾选必拍的位置，装齐后须留一张实拍照。</p>
      <p v-if="!operation.materials?.length" class="route-muted">暂无用料关联。</p>
      <div v-for="(material, index) in operation.materials" :key="material.bom_item_id" class="route-material">
        <div class="route-part-summary">
          <RoutePartThumbnail :key="`${bomVersion}-${material.bom_item_id}`" :version="bomVersion"
            :node="nodeById.get(material.bom_item_id)" />
          <div>
            <strong>{{ nodeById.get(material.bom_item_id)?.name || '未填写名称' }}</strong>
            <small>位置 {{ nodeById.get(material.bom_item_id)?.position_key }} · 单台需求
              {{ nodeById.get(material.bom_item_id)?.unit_quantity }} {{ nodeById.get(material.bom_item_id)?.unit }}</small>
            <small>{{ [nodeById.get(material.bom_item_id)?.specification, nodeById.get(material.bom_item_id)?.material_grade].filter(Boolean).join(' · ') }}</small>
          </div>
        </div>
        <div class="route-material-controls">
          <el-tag v-if="material.purpose !== 'install'" type="info">历史参考</el-tag>
          <label v-if="material.purpose === 'install'">安装分配量
            <el-input v-model="material.quantity" inputmode="decimal" required :disabled="!editable" />
          </label>
          <el-checkbox v-model="material.critical" :disabled="!editable">关键零件</el-checkbox>
          <el-checkbox v-if="material.purpose === 'install'" v-model="material.photo_required" :disabled="!editable">必须拍照</el-checkbox>
          <el-button v-if="editable" link type="danger" @click="operation.materials?.splice(index, 1)">移除关联</el-button>
        </div>
        <label v-if="editable" class="route-material-instruction">本零件装配指导
          <el-input v-model="material.instruction" type="textarea" :rows="2" maxlength="2000"
            placeholder="选填，例如安装方向、紧固顺序或注意事项" />
        </label>
        <div v-else-if="material.instruction" class="route-material-instruction">
          <strong>本零件装配指导</strong><p>{{ material.instruction }}</p>
        </div>
      </div>
    </section>

    <section class="route-section">
      <div class="route-section-title"><h3>安装示意图与附件</h3>
        <div v-if="editable" class="actions">
          <el-button :icon="Picture" @click="emit('choose', 'media')">引用 BOM 截图</el-button>
          <label class="route-upload"><el-icon><Upload /></el-icon>上传工艺附件
            <input type="file" aria-label="上传工艺附件" accept=".png,.jpg,.jpeg,.webp,.gif,.pdf,.txt,.csv,.docx,.xlsx,.dxf,.stp,.step,.zip" @change="upload">
          </label>
        </div>
      </div>
      <p v-if="!operation.media?.length" class="route-muted">暂无技术图片或附件。</p>
      <div v-if="operation.media?.length" class="route-media">
        <div v-for="(link, index) in operation.media" :key="`${link.source}:${link.id}`" class="route-asset">
          <el-image v-if="preview(link)?.kind === 'image'" :src="preview(link)?.url" :alt="preview(link)?.name" fit="contain"
            :preview-src-list="[preview(link)!.url]" preview-teleported />
          <a v-else-if="preview(link)" :href="preview(link)?.url"><el-icon><Paperclip /></el-icon> {{ preview(link)?.name }}</a>
          <span v-else>附件 {{ link.id }}</span>
          <div><small>{{ link.source === 'bom' ? 'BOM 截图' : '工艺附件' }}</small>
            <el-button v-if="editable" link type="danger" @click="operation.media?.splice(index, 1)">移除</el-button></div>
        </div>
      </div>
      <el-select v-if="editable && availableUploads.length" v-model="reusedAsset" aria-label="复用已上传附件"
        placeholder="复用已上传附件" @change="reuseUpload">
        <template #prefix><el-icon><Link /></el-icon></template>
        <el-option v-for="asset in availableUploads" :key="asset.id" :value="asset.id" :label="asset.name" />
      </el-select>
    </section>
  </div>
</template>
