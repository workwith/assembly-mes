import { expect, test } from '@playwright/test'
import { randomBytes, randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'

const sample = process.env.MES_BOM_WORKBOOK ?? 'fixtures/电池BOM 20260715210216.xlsx'
const headers = { 'X-MES-Request': '1' }
test.use({ actionTimeout: 15000 })

test('工单下达十台设备并批准单台配置变更', async ({ page }, testInfo) => {
  test.skip(!existsSync(sample), '需要 M1 验收工作簿')
  test.setTimeout(120000)
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置验收管理员账号和密码。')
  const suffix = randomBytes(4).toString('hex').toUpperCase()
  const code = `M3-${suffix}`
  const req = page.request
  const login = await req.post('/api/v1/auth/login', { headers, data: { username: admin, password } })
  expect(login.ok()).toBeTruthy()

  const modelResponse = await req.post('/api/v1/bom/models', { headers, data: {
    code, name: '生产快照验收型号',
  } })
  expect(modelResponse.ok()).toBeTruthy()
  const model = await modelResponse.json()
  const imported = await req.post('/api/v1/bom/versions/import', { headers, multipart: {
    model_id: String(model.id), version_code: 'BASE',
    configuration: JSON.stringify({
      sheet: 'Sheet1', header_row: 1, hierarchy: 'markers', marker_columns: ['B', 'C', 'D', 'E', 'F', 'G'], default_unit: '件',
      columns: { name: 'O', fallback_name: 'H', material_key: 'H', code: 'P', specification: 'M', quantity: 'U', position: 'A', source_total: 'K' },
    }),
    file: { name: 'fixture.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: readFileSync(sample) },
  } })
  expect(imported.ok()).toBeTruthy()
  const bomVersion = await imported.json()
  expect((await req.post(`/api/v1/bom/versions/${bomVersion.id}/publish`, { headers })).ok()).toBeTruthy()
  const nodes = await (await req.get(`/api/v1/bom/versions/${bomVersion.id}/nodes`)).json()
  const part = nodes.find((node: { name: string }) => node.name === '外筒母扣接头')
  expect(part).toBeDefined()
  const nodeMedia = await (await req.get(`/api/v1/bom/versions/${bomVersion.id}/nodes/${part.id}/media`)).json()

  const draft = await req.post('/api/v1/routing/routes', { headers, data: {
    product_model_id: model.id, bom_version_id: bomVersion.id, code: 'M3-FLOW', version_code: 'V1', name: '装配与质检路线',
  } })
  expect(draft.ok()).toBeTruthy()
  const route = await draft.json()
  const first = randomUUID()
  const saved = await req.put(`/api/v1/routing/routes/${route.id}`, { headers, data: {
    revision: route.revision, name: route.name, operations: [
      { key: first, code: 'FIT', name: '安装接头', sequence: 10, instruction: '清洁配合面后装配并拍照。',
        photo_required: true, min_photos: 2, quantity_confirmation: true,
        materials: [{ bom_item_id: part.id, purpose: 'install', quantity: part.unit_quantity, critical: true }],
        media: [{ source: 'bom', id: nodeMedia[0].id }] },
      { key: randomUUID(), code: 'QA', name: '装配检查', sequence: 20, role_code: 'inspector',
        inspection_required: true, depends_on: [first], materials: [{ bom_item_id: part.id, purpose: 'inspect' }] },
    ],
  } })
  expect(saved.ok()).toBeTruthy()
  expect((await req.post(`/api/v1/routing/routes/${route.id}/publish`,
    { headers, data: { revision: (await saved.json()).revision } })).ok()).toBeTruthy()

  await page.goto('/#/production')
  await page.getByRole('button', { name: '新建工单' }).click()
  const form = page.getByRole('dialog', { name: '新建生产工单' })
  await form.getByLabel('工单编号').fill(code)
  await form.getByLabel('工单名称').fill('十台设备生产验证')
  await form.getByLabel('计划台数').fill('10')
  await form.getByRole('combobox', { name: '产品型号' }).selectOption(String(model.id))
  await expect(form.getByRole('combobox', { name: '匹配工艺路线' })).toHaveValue(String(route.id))
  const created = page.waitForResponse(response => response.url().endsWith('/production/orders') && response.request().method() === 'POST')
  await form.getByRole('button', { name: '保存工单' }).click()
  const order = await (await created).json()

  await page.getByRole('button', { name: '编辑工单' }).click()
  const edit = page.getByRole('dialog', { name: '编辑生产工单' })
  await edit.getByLabel('备注').fill('冻结 BOM BASE 和工艺 V1')
  await edit.getByRole('button', { name: '保存工单' }).click()
  await expect(page.getByText('冻结 BOM BASE 和工艺 V1')).toBeVisible()

  await page.getByRole('button', { name: '下达工单' }).click()
  await page.getByRole('dialog', { name: '下达工单' }).getByRole('button', { name: '确认下达' }).click()
  await expect(page.getByText('工单已下达，已生成 10 台设备')).toBeVisible({ timeout: 15000 })
  const unitTable = page.getByRole('region', { name: '设备实例列表' })
  const terminal = await (await req.get(`/api/v1/production/orders/${order.id}`)).json()
  const retry = await req.post(`/api/v1/production/orders/${order.id}/issue`, { headers, data: { revision: terminal.revision - 1 } })
  expect((await retry.json()).unit_count).toBe(10)
  await expect(unitTable.getByRole('button', { name: '查看任务' })).toHaveCount(10)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('production-ten-units.png'), fullPage: true, animations: 'disabled' })
  const desktopViewport = page.viewportSize()!
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await expect(page.getByRole('button', { name: '暂停工单' })).toBeVisible()
  await page.setViewportSize(desktopViewport)

  async function openUnit(index: string) {
    await unitTable.getByRole('row', { name: new RegExp(`${code}-${index}`) }).getByRole('button', { name: '查看任务' }).click()
    await expect(page.getByRole('region', { name: '设备实例' })).toContainText(`${code}-${index}`)
  }
  await openUnit('001')
  await expect(page.getByRole('button', { name: '分配人员', exact: true })).toHaveCount(0)
  await expect(page.getByRole('region', { name: '设备实例' })).toContainText('实验 未执行')
  await expect(page.getByRole('region', { name: '设备任务详情' })).toContainText('至少 2 张照片')
  await page.getByRole('list', { name: '设备工序列表' }).getByRole('button', { name: /装配检查/ }).click()
  await expect(page.getByRole('region', { name: '设备任务详情' })).toContainText('FIT')
  const materials = page.getByRole('region', { name: '设备物料需求' })
  const oldQuantity = Number(part.unit_quantity)
  await materials.getByRole('textbox', { name: '搜索设备物料' }).fill('外筒母扣接头')
  await materials.getByRole('row', { name: /外筒母扣接头/ }).getByRole('button', { name: '申请变更' }).click()
  const change = page.getByRole('dialog', { name: '申请设备配置变更' })
  await change.getByLabel('拟生效数量').fill(String(oldQuantity + 1))
  await change.getByLabel('变更原因').fill('首台定制配置')
  await change.getByRole('button', { name: '提交申请' }).click()
  await expect(page.getByRole('region', { name: '设备配置变更' })).toContainText('待审批')

  await page.getByRole('button', { name: '返回工单' }).click()
  await page.getByRole('button', { name: '暂停工单', exact: true }).click()
  await page.getByRole('dialog', { name: '暂停工单' }).getByRole('button', { name: '确认操作' }).click()
  await expect(page.getByRole('region', { name: '工单信息' })).toContainText('已暂停')
  await openUnit('001')
  await page.getByRole('button', { name: '批准', exact: true }).click()
  const approval = page.getByRole('dialog', { name: '批准配置变更' })
  await approval.getByLabel('审批意见').fill('已核对单台需求')
  await approval.getByRole('button', { name: '确认审批' }).click()
  await expect(page.getByRole('region', { name: '设备配置变更' })).toContainText('已批准')
  await materials.getByRole('textbox', { name: '搜索设备物料' }).fill('外筒母扣接头')
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('production-device-change.png'), fullPage: true, animations: 'disabled' })

  const units = await (await req.get(`/api/v1/production/orders/${order.id}/units`)).json()
  const path = `/api/v1/production/mobile/devices/${units[0].qr_id}`
  const unitResponse = await req.get(path)
  expect(unitResponse.ok()).toBeTruthy()
  const detail = await unitResponse.json()
  const target = detail.materials.find((node: { bom_item_id: number }) => node.bom_item_id === part.id)
  expect(Number(target.effective_quantity)).toBe(oldQuantity + 1)
  expect(Number(target.base_quantity)).toBe(oldQuantity)
  expect(detail.tasks[0].snapshot.instruction).toBe('清洁配合面后装配并拍照。')
  const media = await (await req.get(`${path}/materials/${target.id}/media`)).json()
  expect(media).toHaveLength(1)
  expect((await req.get(media[0].url)).headers()['content-type']).toMatch(/^image\//)
  const other = await (await req.get(`/api/v1/production/units/${units[1].id}`)).json()
  expect(Number(other.materials.find((node: { bom_item_id: number }) => node.bom_item_id === part.id).effective_quantity)).toBe(oldQuantity)
  expect(other.changes).toHaveLength(0)

  await page.getByRole('button', { name: '返回工单' }).click()
  const revisionDraft = await req.post(`/api/v1/routing/routes/${route.id}/revise`, { headers })
  expect(revisionDraft.ok()).toBeTruthy()
  const revised = await revisionDraft.json()
  revised.operations[1].name = '装配终检记录'
  revised.operations.push({ key: randomUUID(), code: 'LABEL', name: '确认标识位置', sequence: 30,
    depends_on: [revised.operations[1].key] })
  const updated = await req.put(`/api/v1/routing/routes/${revised.id}`, { headers, data: {
    revision: revised.revision, name: revised.name, operations: revised.operations,
  } })
  expect(updated.ok()).toBeTruthy()
  expect((await req.post(`/api/v1/routing/routes/${revised.id}/publish`, { headers, data: {
    revision: (await updated.json()).revision,
  } })).ok()).toBeTruthy()
  await page.getByRole('button', { name: '应用工艺修订' }).click()
  const revisionDialog = page.getByRole('dialog', { name: '应用工艺修订' })
  await revisionDialog.getByRole('combobox', { name: '目标工艺版本' }).selectOption(String(revised.id))
  await revisionDialog.getByRole('button', { name: '预览变动' }).click()
  await expect(revisionDialog.getByRole('status')).toContainText('新增 10 · 修改 10 · 保留 10')
  await revisionDialog.locator('summary').first().click()
  await expect(revisionDialog.locator("details[open]").getByText(/新增 LABEL · 确认标识位置/)).toBeVisible()
  await revisionDialog.getByLabel('应用原因').fill('试装后增加标识检查步骤')
  await page.screenshot({ path: testInfo.outputPath('production-route-revision.png'), fullPage: true, animations: 'disabled' })
  await revisionDialog.getByRole('button', { name: '确认应用' }).click()
  await expect(page.getByText('工艺修订已应用，工单保持暂停')).toBeVisible()
  await expect(page.getByRole('region', { name: '工单信息' })).toContainText('已应用修订 V2')
  await expect(unitTable.getByRole('button', { name: '查看任务' })).toHaveCount(10)
  await page.getByRole('button', { name: '恢复工单', exact: true }).click()
  await page.getByRole('dialog', { name: '恢复工单' }).getByRole('button', { name: '确认操作' }).click()
  await expect(page.getByRole('region', { name: '工单信息' })).toContainText('已下达')
  await page.getByRole('button', { name: '关闭工单', exact: true }).click()
  const close = page.getByRole('dialog', { name: '关闭工单' })
  await close.getByLabel('关闭原因').fill('验收演练结束')
  await close.getByRole('button', { name: '确认操作' }).click()
  await expect(page.getByRole('region', { name: '工单信息' })).toContainText('已关闭')
  await expect(unitTable.getByText('待放行', { exact: true })).toHaveCount(10)

  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  const orderList = page.getByRole('region', { name: '生产工单列表' })
  await page.mouse.move(0, 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('production-list.png'), animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await expect(orderList.getByRole('button', { name: '打开', exact: true }).first()).toBeInViewport()
  await page.setViewportSize(desktopViewport)

  await page.getByRole('navigation', { name: '后台功能' }).getByRole('button', { name: '工作台' }).click()
  const schedule = page.getByRole('region', { name: '问题排期' })
  await page.clock.setFixedTime(new Date('2020-01-15T12:00:00+08:00'))
  await schedule.getByRole('button', { name: '登记问题' }).click()
  const issue = page.getByRole('dialog', { name: '登记问题' })
  await issue.getByLabel('问题标题').fill(`检查工位 ${code}`)
  await issue.getByRole('combobox', { name: '关联工单' }).fill(code)
  await page.getByRole('option', { name: new RegExp(code) }).click()
  await issue.getByRole('combobox', { name: '计划日期' }).click()
  const calendar = page.locator('.issue-date-calendar')
  await expect(calendar).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('issue-date-calendar.png'), animations: 'disabled' })
  await calendar.locator('.el-date-table td.available').getByText('1', { exact: true }).click()
  await expect(issue.getByRole('combobox', { name: '计划日期' })).toHaveValue('2020年01月01日')
  await issue.getByRole('button', { name: '保存问题' }).click()
  const row = schedule.getByRole('row', { name: new RegExp(`检查工位 ${code}`) })
  await expect(row).toContainText('逾期')
  await row.getByRole('button', { name: '编辑' }).click()
  const editIssue = page.getByRole('dialog', { name: '编辑问题' })
  await editIssue.getByLabel('处理状态').selectOption('resolved')
  await editIssue.getByRole('button', { name: '保存问题' }).click()
  await expect(row).toContainText('已解决')
  await expect(row).not.toContainText('逾期')
  await page.mouse.move(0, 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('workbench-progress-schedule.png'), fullPage: true, animations: 'disabled' })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.setViewportSize(desktopViewport)
  const disposableOrder = await req.post('/api/v1/production/orders', { headers, data: {
    code: `${code}-DRAFT`, name: '删除草稿测试', product_model_id: order.product_model_id,
    bom_version_id: order.bom_version_id, route_id: order.route_id, planned_count: 1,
  } })
  expect(disposableOrder.status()).toBe(201)
  await page.getByRole('navigation', { name: '后台功能' }).getByRole('button', { name: '生产工单' }).click()
  const draftRow = page.getByRole('row', { name: /删除草稿测试/ })
  await draftRow.getByRole('button', { name: '打开' }).click()
  await page.getByRole('button', { name: '删除草稿' }).click()
  const deleteOrder = page.getByRole('dialog', { name: '删除工单草稿' })
  await expect(deleteOrder).toContainText(`${code}-DRAFT`)
  await deleteOrder.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByText('工单草稿已删除')).toBeVisible()
  await expect(draftRow).toHaveCount(0)
})
