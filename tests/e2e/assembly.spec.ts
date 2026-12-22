import { expect, test, type Page } from '@playwright/test'
import { randomBytes, randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'

const sample = process.env.MES_BOM_WORKBOOK ?? 'fixtures/电池BOM 20260715210216.xlsx'
const headers = { 'X-MES-Request': '1' }
const production = '/api/v1/production'
const assembly = '/api/v1/assembly'

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' })

test('手机按设备编号查找真实 BOM 工单，分次安装、照片、弱网回执和直接完工', async ({ page, browser, baseURL }, testInfo) => {
  test.skip(!existsSync(sample), '需要 M1 验收工作簿')
  test.setTimeout(120000)
  const suffix = randomBytes(4).toString('hex')
  const code = `M4-${suffix.toUpperCase()}`
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置隔离验收管理员')
  const apiContext = await browser.newContext({ baseURL })
  const req = apiContext.request
  try {
    expect((await req.post('/api/v1/auth/login', { headers, data: { username: admin, password } })).ok()).toBeTruthy()
    const createModel = await req.post('/api/v1/bom/models', { headers, data: { code, name: '手机装配验收型号' } })
    expect(createModel.ok()).toBeTruthy()
    const model = await createModel.json()
    const imported = await req.post('/api/v1/bom/versions/import', { headers, multipart: {
      model_id: String(model.id), version_code: 'BASE',
      configuration: JSON.stringify({
        sheet: 'Sheet1', header_row: 1, hierarchy: 'markers', marker_columns: ['B', 'C', 'D', 'E', 'F', 'G'], default_unit: '件',
        craftsman: true, columns: { name: 'S', code: 'R', specification: 'M', quantity: 'U', position: 'A', source_total: 'K', material_grade: 'AF' },
      }),
      file: { name: 'fixture.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: readFileSync(sample) },
    } })
    expect(imported.ok()).toBeTruthy()
    const bom = await imported.json()
    expect((await req.post(`/api/v1/bom/versions/${bom.id}/publish`, { headers })).ok()).toBeTruthy()
    const nodes = await (await req.get(`/api/v1/bom/versions/${bom.id}/nodes`)).json()
    expect(nodes).toHaveLength(69)
    const node = nodes.find((item: { unit_quantity: string, level: number, material_grade: string | null }) =>
      Number(item.unit_quantity) >= 2 && item.level > 0 && item.material_grade)
    expect(node).toBeDefined()
    const reference = nodes.find((item: { id: number, level: number }) => item.level === 0)
    expect(reference).toBeDefined()
    const expected = Number(node.unit_quantity)
    const nodeMedia = await (await req.get(`/api/v1/bom/versions/${bom.id}/nodes/${node.id}/media`)).json()
    expect(nodeMedia.length).toBeGreaterThan(0)

    const routeResponse = await req.post('/api/v1/routing/routes', { headers, data: {
      product_model_id: model.id, bom_version_id: bom.id, code: 'M4', version_code: 'V1', name: '装配验收工艺',
    } })
    expect(routeResponse.ok()).toBeTruthy()
    const route = await routeResponse.json()
    const firstKey = randomUUID()
    const operations = await req.put(`/api/v1/routing/routes/${route.id}`, { headers, data: {
      revision: route.revision, name: route.name, operations: [
        { key: firstKey, code: 'FIRST', name: '预装零件', sequence: 10, instruction: '按装配位置预装并拍照。',
          role_code: 'assembler', photo_required: true, min_photos: 1, quantity_confirmation: true, inspection_required: true,
          materials: [{ bom_item_id: node.id, purpose: 'install', quantity: '1', critical: true, photo_required: true,
            instruction: '平面朝外，先试装定位。' },
            { bom_item_id: reference.id, purpose: 'reference' }],
          media: [{ source: 'bom', id: nodeMedia[0].id }] },
        { key: randomUUID(), code: 'NEXT', name: '后续装配', sequence: 20, depends_on: [firstKey], role_code: 'assembler',
          materials: [{ bom_item_id: node.id, purpose: 'install', quantity: String(expected - 1),
            instruction: '复核方向后确认余量。' }] },
      ],
    } })
    expect(operations.ok()).toBeTruthy()
    expect((await req.post(`/api/v1/routing/routes/${route.id}/publish`, {
      headers, data: { revision: (await operations.json()).revision },
    })).ok()).toBeTruthy()
    const createOrder = await req.post(`${production}/orders`, { headers, data: {
      code, name: '手机端十台验收', planned_count: 10, product_model_id: model.id, bom_version_id: bom.id, route_id: route.id,
    } })
    expect(createOrder.ok()).toBeTruthy()
    let order = await createOrder.json()
    const transition = async (action: string) => {
      const res = await req.post(`${production}/orders/${order.id}/${action}`, { headers, data: { revision: order.revision } })
      expect(res.ok()).toBeTruthy()
      order = await res.json()
    }
    await transition('issue')
    const units = await (await req.get(`${production}/orders/${order.id}/units`)).json()
    expect(units).toHaveLength(10)
    const unitUrl = `${production}/units/${units[0].id}`
    const details = await (await req.get(unitUrl)).json()
    const requirement = details.materials.find((item: { bom_item_id: number }) => item.bom_item_id === node.id)
    const account = { username: `m4-assembler-${suffix}`, password: 'temporary', name: '现场装配员' }
    const created = await req.post('/api/v1/users', { headers, data: {
      username: account.username, display_name: account.name, password: account.password, roles: ['assembler'], team_id: null,
    } })
    expect(created.ok()).toBeTruthy()
    const worker = { ...account, id: (await created.json()).id }
    expect(details.tasks.every((task: { assigned_user_id: number | null }) => task.assigned_user_id === null)).toBeTruthy()
    const proposed = await req.post(`${unitUrl}/changes`, { headers, data: {
      requirement_id: requirement.id, quantity: String(expected + 1), reason: '仅首台配置增加',
    } })
    expect(proposed.ok()).toBeTruthy()
    await transition('pause')
    expect((await req.post(`${unitUrl}/changes/${(await proposed.json()).id}/review`, { headers, data: {
      decision: 'approve', note: '首台定制',
    } })).ok()).toBeTruthy()
    const added = await req.post(`${assembly}/devices/${units[0].id}/allocations`, { headers, data: {
      task_id: details.tasks[1].id, requirement_id: requirement.id, quantity: '1', reason: '后续装配新增需求',
    } })
    expect(added.ok()).toBeTruthy()
    await transition('resume')

    async function login(phone: Page, user: typeof worker) {
      await phone.goto('/mobile/')
      await phone.getByRole('textbox', { name: '用户名' }).fill(user.username)
      await phone.getByLabel('密码', { exact: true }).fill(user.password)
      await phone.getByRole('button', { name: '登录', exact: true }).click()
      await expect(phone.getByRole('heading', { name: '移动工作台' })).toBeVisible()
      await expect(phone.getByText(user.name)).toBeVisible()
    }
    const keeper = await req.post('/api/v1/users', { headers, data: {
      username: 'keeper-' + suffix, display_name: '同行库管', password: 'temporary', roles: ['warehouse'], team_id: null,
    } })
    expect(keeper.ok()).toBeTruthy()
    await login(page, worker)
    await page.getByRole('button', { name: '工单领料' }).click()
    await page.getByLabel('选择领料工单').selectOption(String(order.id))
    await page.getByLabel('领料设备').selectOption(code + '-001')
    await page.locator('.picks summary').first().click()
    await page.locator('.picks .entry').first().click()
    await page.getByLabel('同行人员').selectOption(String((await keeper.json()).id))
    await page.getByLabel('本次数量').fill('1')
    await page.getByPlaceholder('备注（选填）').fill('仓库验收')
    await page.getByRole('button', { name: '确认领料' }).click()
    await expect(page.getByText('已登记', { exact: true })).toBeVisible()
    await expect(page.locator('.picks summary').first()).toContainText('已领 1 /')
    await expect(page.getByText('已登记', { exact: true })).toBeHidden()
    await expect(page.locator('.picks summary')).toHaveCount(56)
    await page.screenshot({ path: testInfo.outputPath('mobile-picking.png') })
    const desktop = await apiContext.newPage()
    await desktop.setViewportSize({ width: 1440, height: 900 })
    await desktop.goto('/#/picking')
    await expect(desktop.getByRole('heading', { name: '领料管理' })).toBeVisible()
    await desktop.locator('.el-table__expand-icon').first().click()
    await expect(desktop.getByText(/仓库验收/).first()).toBeVisible()
    await expect.poll(() => desktop.locator('.el-table img').first().evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
    await desktop.screenshot({ path: testInfo.outputPath('admin-picking.png') })
    await desktop.close()
    await page.getByRole('button', { name: '装配工作台' }).click()
    await expect(page.locator('header.mobile-topbar').getByRole('button', { name: '退出登录' })).toBeVisible()
    await expect(page.getByRole('button', { name: '退出登录' })).toHaveCount(1)
    await expect(page.getByRole('button', { name: /扫码/ })).toHaveCount(0)
    await page.getByRole('button', { name: '我的任务' }).click()
    await page.getByRole('textbox', { name: '设备编号' }).fill(`${code}-001`)
    await page.getByRole('button', { name: '查找', exact: true }).click()
    const orderTasks = page.getByRole('region', { name: '工序列表' })
    await expect(orderTasks.getByRole('button', { name: /预装零件/ })).toBeVisible()
    await expect(orderTasks).not.toContainText(`${code}-002`)
    await page.screenshot({ path: testInfo.outputPath('modern-mobile-tasks.png'), animations: 'disabled' })
    await page.getByRole('button', { name: /后续装配/ }).click()
    await expect(page.getByText('前置工序尚未全部完成')).toBeVisible()
    await expect(page.getByRole('list', { name: '前置工序' })).toContainText('FIRST · 预装零件 · 未开始')
    await page.getByRole('button', { name: `${code}-001` }).click()
    await page.getByRole('button', { name: /预装零件/ }).click()
    const guidance = page.getByText('装配指导', { exact: true })
    const guideText = page.getByText('按装配位置预装并拍照。', { exact: true })
    await expect(guideText).toBeVisible()
    await guidance.click()
    await expect(guideText).toBeHidden()
    await guidance.click()
    await expect(page.getByRole('button', { name: '查看工序图 1' })).toBeVisible()
    const usage = page.getByRole('region', { name: '工序用料' })
    const operationPhotos = page.getByRole('heading', { name: '工序整体照片' })
    const finish = page.getByRole('button', { name: '完成工序' })
    await expect(operationPhotos).toHaveCount(0)
    await expect(finish).toBeDisabled()
    await expect(usage.getByRole('heading', { level: 3 })).toHaveCount(2)
    const partButton = usage.getByRole('button', { name: /需装 1/ })
    await expect(partButton).toContainText('已装 0 · 剩余 1')
    await expect(partButton).toContainText('关键零件')
    await expect(partButton.locator('img')).toHaveAttribute('src', /^\/api\/v1\/bom/)
    const parentGroup = usage.getByRole('button', { name: /已装齐 0\/1/ })
    await parentGroup.click()
    await expect(parentGroup).toHaveAttribute('aria-expanded', 'false')
    await expect(partButton).toBeHidden()
    await page.getByRole('button', { name: '返回工作台' }).click()
    await page.reload()
    await page.getByRole('button', { name: '继续上次任务' }).click()
    await expect(parentGroup).toHaveAttribute('aria-expanded', 'false')
    await expect(partButton).toBeHidden()
    await parentGroup.click()
    await expect(partButton).toBeVisible()
    await page.screenshot({ path: testInfo.outputPath('mobile-operation-materials.png'), animations: 'disabled' })
    await page.getByRole('button', { name: new RegExp(node.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).click()
    await expect(page.getByRole('region', { name: '零件详情' }).getByText(node.material_grade, { exact: true })).toBeVisible()
    await expect(page.getByRole('region', { name: '零件详情' }).getByText('关键零件', { exact: true })).toBeVisible()
    await expect(page.getByRole('region', { name: '零件详情' }).getByText('平面朝外，先试装定位。', { exact: true })).toBeVisible()
    await expect(guideText).toBeHidden()
    await expect(page.getByText('拍照或选择照片', { exact: true })).toHaveCount(0)
    await expect(operationPhotos).toHaveCount(0)
    await expect(finish).toHaveCount(0)
    await expect(page.getByRole('row', { name: /整张工单/ })).toContainText(String(expected * 10 + 1))
    for (const width of [320, 390, 430]) {
      await page.setViewportSize({ width, height: 844 })
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    }
    await page.setViewportSize({ width: 390, height: 844 })
    await page.getByLabel('拍照或选择照片').scrollIntoViewIfNeeded()
    await expect(page.getByLabel('当前设备和工序')).toBeInViewport()
    await expect(page.getByRole('button', { name: '确认安装' })).toBeInViewport()
    await page.getByRole('button', { name: '查看三维截图 1' }).click()
    await expect(page.locator('.van-image-preview')).toBeVisible()
    await page.locator('.van-image-preview__close-icon').click()
    await expect(page.locator('.van-image-preview')).toBeHidden()

    const requestPath = `**${assembly}/devices/${units[0].id}/tasks/${details.tasks[0].id}/commands`
    const response = page.waitForResponse(res => res.url().endsWith('/commands') && res.request().method() === 'POST')
    await page.getByRole('button', { name: '确认安装' }).click()
    expect((await response).ok()).toBeTruthy()
    await expect(page.getByText('安装已保存，数量 1')).toBeVisible()
    await expect(page.getByText('本工序此零件已装齐')).toBeVisible()
    await expect(page.getByRole('button', { name: '确认安装' })).toBeDisabled()
    await expect(page.getByText('本工序此零件已装齐 · 待拍照')).toBeVisible()
    const note = page.getByRole('textbox', { name: '安装备注' })
    await note.fill('贴合正常，等待补拍。')
    await page.getByRole('button', { name: '保存安装备注', exact: true }).click()
    await expect(page.getByText('安装备注已保存', { exact: true })).toBeVisible()
    await expect(page.getByText('贴合正常，等待补拍。', { exact: true })).toBeVisible()
    await expect(page.getByText('本工序此零件已装齐 · 待拍照')).toBeVisible()

    async function createPhoto(color: string) { return page.evaluate(color => {
      const canvas = document.createElement('canvas')
      canvas.width = 30
      canvas.height = 20
      const ctx = canvas.getContext('2d')!
      ctx.fillStyle = color
      ctx.fillRect(0, 0, 30, 20)
      return canvas.toDataURL().split(',')[1]
    }, color) }
    const photo = await createPhoto('#228855')
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'installed.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64'),
    })
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await expect(page.locator('.assembly-photo-strip > :last-child')).toHaveClass('photo-add')
    await page.getByRole('button', { name: '移除待上传照片 1' }).click()
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toHaveCount(0)
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'installed.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64'),
    })
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await page.getByRole('button', { name: /工序用料/ }).click()
    await expect(partButton).toContainText('1 张待上传照片')
    await expect(operationPhotos).toHaveCount(0)
    await expect(finish).toBeDisabled()
    await usage.getByRole('button', { name: /参考/ }).click()
    await expect(operationPhotos).toHaveCount(0)
    await expect(page.getByLabel('拍照或选择照片')).toHaveCount(0)
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toHaveCount(0)
    await page.getByRole('button', { name: /工序用料/ }).click()
    await partButton.click()
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await expect(page.getByRole('button', { name: '保存零件照片' })).toBeEnabled()
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: testInfo.outputPath('mobile-part-assembly.png'), fullPage: true, animations: 'disabled',
      style: '.assembly-actions { position: static !important }' })
    await page.getByRole('heading', { name: '零件安装照片' }).scrollIntoViewIfNeeded()
    await page.screenshot({ path: testInfo.outputPath('mobile-sticky-controls.png'), animations: 'disabled' })
    await page.route(requestPath, route => route.abort(), { times: 1 })
    await page.getByRole('button', { name: '保存零件照片' }).click()
    await expect(page.getByRole('button', { name: '使用原编号重试' })).toBeVisible()
    const localKey = await page.getByRole('region', { name: '提交状态' }).locator('code').innerText()
    await page.reload()
    await page.getByRole('button', { name: '继续上次任务' }).click()
    await expect(page.getByRole('button', { name: '使用原编号重试' })).toBeVisible()
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await expect(page.getByRole('region', { name: '提交状态' }).locator('code')).toHaveText(localKey)
    let submitted = ''
    await page.route(requestPath, async route => {
      const upstream = await route.fetch()
      expect(upstream.ok()).toBeTruthy()
      const recorded = await upstream.json()
      expect(recorded.actor_id).toBe(worker.id)
      expect(recorded.kind).toBe('evidence')
      expect(recorded.requirement_id).toBe(requirement.id)
      submitted = recorded.request_key
      await route.abort()
    }, { times: 1 })
    await page.getByRole('button', { name: '使用原编号重试' }).click()
    await expect(page.getByText('零件照片已保存', { exact: true })).toBeVisible()
    expect(submitted).toBe(localKey)
    await expect(usage).toBeVisible()
    await expect(partButton).not.toContainText('待上传照片')
    await expect(partButton).toContainText('已装齐 · 已拍照')
    await partButton.click()
    await expect(page.getByRole('button', { name: '查看已保存照片 1' })).toBeVisible()
    await page.getByRole('button', { name: '删除照片 1' }).click()
    await page.getByRole('button', { name: '删除', exact: true }).click()
    await expect(page.getByText('照片已删除', { exact: true })).toBeVisible()
    await expect(page.getByText('贴合正常，等待补拍。', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: '查看已保存照片 1' })).toHaveCount(0)
    await expect(page.getByText('本工序此零件已装齐 · 待拍照')).toBeVisible()
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'retaken-part.png', mimeType: 'image/png', buffer: Buffer.from(await createPhoto('#547cb4'), 'base64'),
    })
    await note.fill('安装位置复核完成。')
    await page.getByRole('button', { name: '保存照片与备注', exact: true }).click()
    await expect(page.getByText('照片与备注已保存', { exact: true })).toBeVisible()
    await expect(page.getByText('本工序此零件已装齐 · 已拍照')).toBeVisible()
    await page.getByRole('button', { name: /工序用料/ }).click()
    await expect(page.getByRole('button', { name: '查看已保存照片 1' })).toHaveCount(0)
    await expect(operationPhotos).toBeVisible()
    await expect(finish).toBeDisabled()
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'whole-operation.png', mimeType: 'image/png', buffer: Buffer.from(await createPhoto('#b45855'), 'base64'),
    })
    await page.getByRole('button', { name: '完成工序' }).click()
    await expect(page.getByText('工序已完成', { exact: true })).toBeVisible()
    await expect(operationPhotos).toBeVisible()
    await expect(page.getByRole('button', { name: '查看已保存照片 1' })).toBeVisible()
    await expect(page.getByRole('button', { name: '删除照片 1' })).toHaveCount(0)
    await page.getByLabel('重拍照片 1').setInputFiles({
      name: 'retaken-operation.png', mimeType: 'image/png', buffer: Buffer.from(await createPhoto('#d95c26'), 'base64'),
    })
    await expect(page.getByText('新照片已保存', { exact: true })).toBeVisible()
    await expect(page.getByLabel('当前设备和工序').getByText('已完成', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: '下一道工序' }).click()
    await expect(page.getByRole('heading', { name: '后续装配' })).toBeVisible()
    await page.getByRole('button', { name: /剩余/ }).click()
    await expect(page.getByText('复核方向后确认余量。', { exact: true })).toBeVisible()
    await expect(page.getByText('平面朝外，先试装定位。', { exact: true })).toHaveCount(0)
    const secondDevice = await page.request.get(`${assembly}/devices/resolve?identifier=${units[1].qr_id}`)
    expect(secondDevice.status()).toBe(200)
    await page.getByLabel('本次安装数量').fill(String(expected - 1))
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'optional-part.png', mimeType: 'image/png', buffer: Buffer.from(await createPhoto('#7656a2'), 'base64'),
    })
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await page.getByRole('button', { name: '确认安装' }).click()
    await expect(page.getByText(`安装已保存，数量 ${expected - 1}`)).toBeVisible()
    const result = await Promise.all([1, 2].map(() => page.request.post(
      `${assembly}/devices/${units[0].id}/tasks/${details.tasks[1].id}/commands`,
      { headers, form: { action: 'install', request_key: randomUUID(), requirement_id: String(requirement.id), quantity: '1' } },
    )))
    expect(result.map(x => x.status()).sort()).toEqual([200, 409])
    expect((await result.find(x => x.status() === 409)!.json()).detail.code).toBe('ASSEMBLY_OVER_QUANTITY')
    await page.getByRole('button', { name: '返回工作台' }).click()
    await page.getByRole('button', { name: '继续上次任务' }).click()
    await page.getByRole('button', { name: /工序用料/ }).click()
    await expect(operationPhotos).toBeVisible()
    await expect(finish).toBeDisabled()
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'finished.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64'),
    })
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await expect(page.getByRole('button', { name: '完成工序' })).toBeEnabled()
    await page.getByRole('button', { name: '完成工序' }).click()
    await expect(page.getByText('工序已完成', { exact: true })).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: testInfo.outputPath('mobile-assembly-complete.png'), fullPage: true, animations: 'disabled' })
    const stageUnit = await (await req.get(unitUrl)).json()
    expect(stageUnit.assembly_status).toBe('completed')
    expect(stageUnit.experiment_status).toBe('not_run')
    expect((await (await req.get(`${production}/units/${units[1].id}`)).json()).assembly_status).toBe('not_started')
    const adminPage = await apiContext.newPage()
    await adminPage.goto('/#/production')
    await adminPage.getByRole('row', { name: new RegExp(code) }).getByRole('button', { name: '打开' }).click()
    await adminPage.getByRole('row', { name: new RegExp(`${code}-001`) }).getByRole('button', { name: '查看任务' }).click()
    const trace = adminPage.getByRole('region', { name: '零件安装记录' })
    await expect(trace).toContainText('已拍照')
    await expect(trace.getByRole('img', { name: /安装照片 1/ })).toBeVisible()
    await expect(trace.getByText('贴合正常，等待补拍。', { exact: true })).toBeVisible()
    await expect(trace.getByText('安装位置复核完成。', { exact: true })).toBeVisible()
    await trace.screenshot({ path: testInfo.outputPath('admin-part-assembly-notes.png'), animations: 'disabled' })
    await adminPage.close()
    await page.locator('header.mobile-topbar').getByRole('button', { name: '退出登录' }).click()
    await expect(page.getByRole('heading', { name: '移动工作台登录' })).toBeVisible()
  } finally {
    await apiContext.close()
  }
})
