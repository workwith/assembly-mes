<script setup lang="ts">
import { ref } from 'vue'
import { errorMessage } from '@mes/api-client'
import type { InventoryDocument } from '@mes/shared-types'
import MaterialCenter from './MaterialCenter.vue'
import MovementForm from './MovementForm.vue'
import StockHistory from './StockHistory.vue'
import './inventory.css'

defineProps<{ mode: 'locations' | 'materials' | 'in' | 'out' | 'history' }>()
const titles = { locations: '库位管理', materials: '物料中心', in: '入库管理', out: '出库管理', history: '出入库流水' }
const labels = { in: '入库单', out: '出库单', opening: '期初单', adjust: '库存调整单' }
const selected = ref<InventoryDocument>()
const error = ref('')
const printing = () => window.print()
async function download(doc: InventoryDocument) {
  error.value = ''
  try {
    const { default: write } = await import('write-excel-file/browser')
    await write([
      [labels[doc.kind], doc.number, doc.reason, doc.reference],
      ['登记人', doc.operator, '时间', new Date(doc.time).toLocaleString('zh-CN')],
      ['备注', doc.note],
      ['库存编号', '编码', '名称', '规格', '库位', '单位', '原库存', '变动', '余额'],
      ...doc.lines.map(l => [l.stock_id, l.code, l.name, l.specification, l.location, l.unit, l.before, l.delta, l.balance]),
    ], { sheet: labels[doc.kind], columns: [14,24,28,32,24,10,18,18,18].map(width => ({width})) }).toFile(doc.number + '.xlsx')
  } catch (e) { error.value = errorMessage(e) }
}
</script>

<template>
  <section v-show="!selected" class="inv">
    <h1>{{ titles[mode] }}</h1>
    <p v-if="mode === 'locations'">选择物料查看货架、层号和位号，可新增库位或关联已有备件。</p>
    <MaterialCenter v-if="mode === 'materials' || mode === 'locations'" />
    <StockHistory v-else-if="mode === 'history'" @view="selected = $event" />
    <MovementForm v-else :kind="mode" @posted="selected = $event" />
  </section>
  <Teleport to="body">
    <div v-if="selected" class="inv inv-overlay">
      <article class="inv-sheet">
        <div class="inv-row inv-actions">
          <button @click="selected = undefined; error = ''">返回</button>
          <button @click="printing">打印单据</button>
          <button class="primary" @click="download(selected)">导出 Excel</button>
        </div>
        <p v-if="error" role="alert">{{ error }}</p>
        <h1>{{ labels[selected.kind] }} · 已过账</h1>
        <b>{{ selected.number }}　{{ selected.reason }}</b>
        <p>经办人 {{ selected.operator }}　{{ new Date(selected.time).toLocaleString('zh-CN') }}</p>
        <p v-if="selected.reference">关联单号 / 对方　{{ selected.reference }}</p>
        <p v-if="selected.note">备注　{{ selected.note }}</p>
        <div class="inv-scroll">
          <table>
            <thead><tr><th>物料 / 规格</th><th>库位</th><th>原库存</th><th>变动</th><th>余额</th></tr></thead>
            <tbody><tr v-for="l in selected.lines" :key="l.stock_id">
              <td>{{ l.name || '未命名备件' }} · {{ l.unit }}<br>{{ l.code }} {{ l.specification }}</td>
              <td>#{{ l.stock_id }} {{ l.location }}</td><td>{{ l.before }}</td>
              <td><b>{{ Number(l.delta) > 0 ? '+' : '' }}{{ l.delta }}</b></td><td>{{ l.balance }}</td>
            </tr></tbody>
          </table>
        </div>
        <p class="signature"><span>库管签字 ______________</span>　<span>交接人 ______________</span></p>
      </article>
    </div>
  </Teleport>
</template>
