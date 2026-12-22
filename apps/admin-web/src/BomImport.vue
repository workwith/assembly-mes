<script setup lang="ts">
import { UploadFilled } from '@element-plus/icons-vue'
import { bom, errorMessage } from '@mes/api-client'
import type { BomMapping, BomVersion, WorkbookPreview } from '@mes/shared-types'
import { computed, reactive, ref } from 'vue'

const props = defineProps<{ modelId: number, previousMapping?: BomMapping }>()
const emit = defineEmits<{ imported: [BomVersion], close: [] }>()
const workbook = ref<File | null>(null)
const preview = ref<WorkbookPreview | null>(null)
const versionCode = ref('')
const sheet = ref('')
const headerRow = ref(1)
const inspectedRow = ref<number>()
const advanced = ref(false)
const recognized = ref(false)
const canImport = computed(() =>
  preview.value?.selected_sheet === sheet.value && inspectedRow.value === headerRow.value,
)
const craftsman = computed(() => recognized.value && preview.value?.columns.J === '$数量小计'
  && preview.value?.columns.AG === '$配置名' && columns.quantity === 'U')
const hierarchy = ref<BomMapping['hierarchy']>('level')
const baseLevel = ref(0)
const markerColumns = ref('')
const defaultUnit = ref('')
const allowedUnits = ref('')
const busy = ref(false)
const error = ref('')
const submitting = ref(false)
const step = computed(() => submitting.value ? 3 : canImport.value ? 2 : 1)
const columns = reactive({
  name: 'S', fallback_name: '', code: 'R', material_grade: 'AF', material_key: '', specification: '',
  quantity: '', unit: '', position: '', level: '', parent: '', source_total: '', instruction: '',
})

const labels: Record<keyof typeof columns, string> = {
  name: '名称列', fallback_name: '备用名称列', code: '物料编码列',
  material_key: '物料匹配键列', specification: '规格列', material_grade: '材质列', quantity: '本级数量列',
  unit: '单位列', position: '安装位置键列', level: '数字层级列',
  parent: '父位置键列', source_total: '原表总量列', instruction: '安装说明列',
}


const standardHeaders: Record<string, string> = {
  A: '序号', B: '0', C: '1', D: '2', E: '3', F: '4', G: '5',
  H: '$文件名', K: '$总数量', M: '$包络尺寸', Q: '$三维截图', U: '$本级别数量',
}

function applyMapping(mapping: BomMapping) {
  hierarchy.value = mapping.hierarchy ?? 'level'
  baseLevel.value = mapping.base_level ?? 0
  markerColumns.value = mapping.marker_columns?.join(',') ?? ''
  allowedUnits.value = mapping.allowed_units?.join(',') ?? ''
  defaultUnit.value = mapping.default_unit ?? ''
  for (const key of Object.keys(columns) as (keyof typeof columns)[]) {
    columns[key] = mapping.columns[key] ?? ''
  }
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function inspect(autoApply = true) {
  if (!workbook.value) return
  inspectedRow.value = undefined
  const result = await bom.inspect(workbook.value, headerRow.value, sheet.value)
  preview.value = result
  sheet.value = result.selected_sheet
  inspectedRow.value = headerRow.value
  if (!autoApply) return

  const matches = Object.entries(standardHeaders)
    .every(([column, label]) => result.columns[column]?.trim() === label)
  if (matches) {
    applyMapping({
      sheet: result.selected_sheet,
      header_row: headerRow.value,
      base_level: 0,
      hierarchy: 'markers',
      marker_columns: ['B', 'C', 'D', 'E', 'F', 'G'],
      default_unit: '件',
      columns: {
        name: 'S', code: 'R', material_grade: 'AF', specification: 'M',
        quantity: 'U', position: 'A', source_total: 'K',
      },
    })
  } else if (recognized.value) {
    applyMapping({
      sheet: result.selected_sheet, header_row: headerRow.value, hierarchy: 'level',
      base_level: 0, columns: { name: 'S', code: 'R', material_grade: 'AF', quantity: '' },
    })
  }
  recognized.value = matches
  advanced.value = !matches
}

function pick(event: Event) {
  workbook.value = (event.target as HTMLInputElement).files?.[0] ?? null
  preview.value = null
  sheet.value = ''
  headerRow.value = 1
  return run(inspect)
}

function reuse() {
  const mapping = props.previousMapping
  if (!mapping) return
  return run(async () => {
    sheet.value = mapping.sheet
    headerRow.value = mapping.header_row ?? 1
    await inspect(false)
    applyMapping(mapping)
    recognized.value = false
  })
}

function split(text: string) {
  return text.split(/[,，\s]+/).map(value => value.trim()).filter(Boolean)
}

function submit() {
  return run(async () => {
    if (!workbook.value || !canImport.value) throw new Error('请选择工作簿并读取表头。')
    const optional = Object.fromEntries(Object.entries(columns).filter(([, value]) => value.trim())
      .map(([key, value]) => [key, value.trim().toUpperCase()]))
    if (hierarchy.value !== 'level') delete optional.level
    if (hierarchy.value !== 'parent') delete optional.parent
    const mapping: BomMapping = {
      craftsman: craftsman.value,
      sheet: sheet.value,
      header_row: headerRow.value,
      hierarchy: hierarchy.value,
      base_level: baseLevel.value,
      marker_columns: hierarchy.value === 'markers' ? split(markerColumns.value.toUpperCase()) : [],
      default_unit: defaultUnit.value.trim() || null,
      allowed_units: split(allowedUnits.value),
      columns: { ...optional, name: columns.name.trim().toUpperCase(), quantity: columns.quantity.trim().toUpperCase() },
    }
    submitting.value = true
    try {
      emit('imported', await bom.importVersion(workbook.value, props.modelId, versionCode.value, mapping))
    } finally {
      submitting.value = false
    }
  })
}
</script>

<template>
  <form class="import-wizard" @submit.prevent="submit" @invalid.capture="advanced = true">
    <ol class="wizard-steps" aria-label="导入进度">
      <li v-for="(label, index) in ['选择工作簿', '确认映射', '创建草稿']" :key="label"
        :aria-current="step === index + 1 ? 'step' : undefined" :class="{ complete: step > index + 1 }">
        <span>{{ index + 1 }}</span>{{ label }}
      </li>
    </ol>
    <label class="workbook-file">
      <span class="upload-icon"><el-icon><UploadFilled /></el-icon></span>
      <span class="file-copy"><strong>Excel 工作簿</strong><small>支持 .xlsx、.xlsm，最大 50 MiB</small></span>
      <input type="file" aria-label="Excel 工作簿" accept=".xlsx,.xlsm" required :disabled="busy" @change="pick">
    </label>
    <div class="form-grid import-version-field">
      <label>版本号<el-input v-model="versionCode" required maxlength="200" :disabled="busy" placeholder="例如 V1" /></label>
    </div>
    <template v-if="preview">
      <el-alert v-if="recognized" :title="craftsman ? '已识别标准 BOM 格式 · 大国工匠级别表。优先图号和文件名，按配置区分，J 列核对数量。下方为原始属性。' : '已识别标准 BOM 格式。名称取 S 列，物料编码取 R 列，材质取 AF 列。'"
        type="success" show-icon :closable="false" role="status" />
      <el-alert v-else title="请核对下方导入设置，或复用已有版本的映射。" type="info" show-icon :closable="false" />
      <el-table v-if="recognized && preview.identity_sample.length" :data="preview.identity_sample" size="small"
        aria-label="导入数据预览">
        <el-table-column prop="row" label="行" width="60" />
        <el-table-column label="零件名称（S）"><template #default="{ row }">{{ row.name || '未填写名称' }}</template></el-table-column>
        <el-table-column label="物料编码（R）"><template #default="{ row }">{{ row.code || '—' }}</template></el-table-column>
        <el-table-column label="材质（AF）"><template #default="{ row }">{{ row.material_grade || '—' }}</template></el-table-column>
      </el-table>
      <el-button link :aria-expanded="advanced" :disabled="busy" @click="advanced = !advanced">
        {{ advanced ? '收起导入设置' : '查看导入设置' }}
      </el-button>
    </template>
    <fieldset v-if="preview" v-show="advanced" :disabled="busy" class="bom-import-settings">
      <div class="form-grid">
        <label>表头行<input v-model.number="headerRow" type="number" min="1" required></label>
        <label>工作表
          <select v-model="sheet" required :disabled="busy || !preview" @change="run(inspect)">
            <option v-for="name in preview?.sheets" :key="name">{{ name }}</option>
          </select>
        </label>
      </div>
      <div class="actions">
        <el-button :disabled="busy" @click="run(inspect)">读取表头</el-button>
        <el-button v-if="previousMapping && !recognized" :disabled="busy" @click="reuse">使用所选版本的映射</el-button>
      </div>
      <details class="bom-column-reference">
        <summary>查看工作表列</summary>
        <p v-for="(label, col) in preview.columns" :key="col"><strong>{{ col }}</strong> {{ label || '（无表头）' }}</p>
      </details>
      <div class="form-grid">
        <label>层级识别方式
          <select v-model="hierarchy">
            <option value="level">数字层级列</option>
            <option value="markers">按顺序排列的层级标记列</option>
            <option value="parent">显式父位置键</option>
          </select>
        </label>
        <label v-if="hierarchy === 'level'">根层级值<input v-model.number="baseLevel" type="number" min="0" max="63" required></label>
        <label v-if="hierarchy === 'markers'">标记列（从根到叶）<el-input v-model="markerColumns" placeholder="B,C,D" required /></label>
        <label>默认单位<el-input v-model="defaultUnit" placeholder="例如 件" /></label>
        <label>允许单位<el-input v-model="allowedUnits" placeholder="可选，多个单位用逗号分隔" /></label>
        <template v-for="(label, key) in labels" :key="key">
          <label v-if="(!recognized || (key !== 'fallback_name' && key !== 'material_key')) && (key !== 'level' || hierarchy === 'level') && (key !== 'parent' || hierarchy === 'parent')">{{ label }}
            <el-input v-model="columns[key]" placeholder="列字母" maxlength="3"
              :readonly="recognized && (key === 'name' || key === 'code' || key === 'material_grade')"
              :required="key === 'name' || key === 'quantity' || key === 'level' || key === 'parent' || (key === 'position' && hierarchy === 'parent')" />
          </label>
        </template>
      </div>
    </fieldset>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" role="alert" />
    <p v-if="busy" class="drawer-caption" role="status">{{ submitting ? '正在上传工作簿并校验结构与图片…' : '正在读取工作表和表头…' }}</p>
    <div class="form-footer">
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <el-button native-type="submit" type="primary" :loading="submitting" :disabled="busy || !canImport">创建草稿并校验</el-button>
    </div>
  </form>
</template>
