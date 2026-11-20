import { expect, test, type Page } from '@playwright/test'
import { randomBytes, randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import qrcode from 'qrcode-generator'

const sample = process.env.MES_BOM_WORKBOOK ?? 'fixtures/电池BOM 20260715210216.xlsx'
const headers = { 'X-MES-Request': '1' }
const production = '/api/v1/production'
const assembly = '/api/v1/assembly'

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' })

test('手机扫码真实 BOM 工单，分次安装、照片、弱网回执和质检', async ({ page, browser, baseURL }, testInfo) => {
  test.skip(!existsSync(sample), '需要 M1 验收工作簿')
  test.setTimeout(120000)
  const suffix = randomBytes(4).toString('hex')
  const code = `M4-${suffix.toUpperCase()}`
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置隔离验收管理员')
  const apiContext = await browser.newContext({ baseURL })
  const req = apiContext.request
  const reviewContext = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  try {
    expect((await req.post('/api/v1/auth/login', { headers, data: { username: admin, password } })).ok()).toBeTruthy()
    const createModel = await req.post('/api/v1/bom/models', { headers, data: { code, name: '手机装配验收型号' } })
    expect(createModel.ok()).toBeTruthy()
    const model = await createModel.json()
    const imported = await req.post('/api/v1/bom/versions/import', { headers, multipart: {
      model_id: String(model.id), version_code: 'BASE',
      configuration: JSON.stringify({
        sheet: 'Sheet1', header_row: 1, hierarchy: 'markers', marker_columns: ['B', 'C', 'D', 'E', 'F', 'G'], default_unit: '件',
        columns: { name: 'O', fallback_name: 'H', material_key: 'H', code: 'P', specification: 'M', quantity: 'U', position: 'A', source_total: 'K' },
      }),
      file: { name: 'fixture.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: readFileSync(sample) },
    } })
    expect(imported.ok()).toBeTruthy()
    const bom = await imported.json()
    expect((await req.post(`/api/v1/bom/versions/${bom.id}/publish`, { headers })).ok()).toBeTruthy()
    const nodes = await (await req.get(`/api/v1/bom/versions/${bom.id}/nodes`)).json()
    expect(nodes).toHaveLength(69)
    const node = nodes.find((item: { unit_quantity: string, level: number }) => Number(item.unit_quantity) >= 2 && item.level > 0)
    expect(node).toBeDefined()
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
          materials: [{ bom_item_id: node.id, purpose: 'install', quantity: '1', critical: true }],
          media: [{ source: 'bom', id: nodeMedia[0].id }] },
        { key: randomUUID(), code: 'NEXT', name: '后续装配', sequence: 20, depends_on: [firstKey], role_code: 'assembler',
          materials: [{ bom_item_id: node.id, purpose: 'install', quantity: String(expected - 1) }] },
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
    const workers = []
    for (const role of ['assembler', 'inspector']) {
      const user = { username: `m4-${role}-${suffix}`, password: 'temporary', name: role === 'assembler' ? '现场装配员' : '现场质检员' }
      const created = await req.post('/api/v1/users', { headers, data: {
        username: user.username, display_name: user.name, password: user.password, roles: [role], team_id: null,
      } })
      expect(created.ok()).toBeTruthy()
      workers.push({ ...user, id: (await created.json()).id })
    }
    const [worker, inspector] = workers
    for (const task of details.tasks) {
      expect((await req.put(`${unitUrl}/tasks/${task.id}/assignment`, { headers, data: { user_id: worker.id } })).ok()).toBeTruthy()
    }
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
      await phone.getByLabel('当前密码').fill(user.password)
      await phone.getByLabel('新密码').fill('changed')
      await phone.getByRole('button', { name: '保存新密码' }).click()
      await expect(phone.getByRole('heading', { name: '移动工作台' })).toBeVisible()
      await expect(phone.getByText(user.name)).toBeVisible()
    }
    await login(page, worker)
    await page.getByRole('button', { name: '扫码装配' }).click()
    const qr = qrcode(0, 'M')
    qr.addData(units[0].qr_id)
    qr.make()
    await page.getByLabel('拍摄二维码照片').setInputFiles({
      name: 'equipment.gif', mimeType: 'image/gif', buffer: Buffer.from(qr.createDataURL(7).split(',')[1], 'base64'),
    })
    await expect(page.getByRole('heading', { name: `${code}-001` })).toBeVisible()
    await page.getByRole('button', { name: /后续装配/ }).click()
    await expect(page.getByText('前置工序尚未全部完成')).toBeVisible()
    await expect(page.getByRole('list', { name: '前置工序' })).toContainText('FIRST · 预装零件 · 未开始')
    await page.getByRole('button', { name: `${code}-001` }).click()
    await page.getByRole('button', { name: /预装零件/ }).click()
    await page.getByRole('button', { name: new RegExp(node.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).click()
    await expect(page.getByRole('row', { name: /整张工单/ })).toContainText(String(expected * 10 + 1))
    await page.getByRole('button', { name: '查看三维截图 1' }).click()
    await expect(page.locator('.van-image-preview')).toBeVisible()
    await page.locator('.van-image-preview__close-icon').click()
    await expect(page.locator('.van-image-preview')).toBeHidden()

    const requestPath = `**${assembly}/devices/${units[0].id}/tasks/${details.tasks[0].id}/commands`
    const response = page.waitForResponse(res => res.url().endsWith('/commands') && res.request().method() === 'POST')
    await page.getByRole('button', { name: '确认安装' }).click()
    expect((await response).ok()).toBeTruthy()
    await expect(page.getByText('安装已保存，数量 1')).toBeVisible()
    await page.getByRole('button', { name: '提交质检' }).click()
    await expect(page.getByRole('alert')).toContainText('照片数量不足')

    const photo = await page.evaluate(() => {
      const canvas = document.createElement('canvas')
      canvas.width = 30
      canvas.height = 20
      const ctx = canvas.getContext('2d')!
      ctx.fillStyle = '#228855'
      ctx.fillRect(0, 0, 30, 20)
      return canvas.toDataURL().split(',')[1]
    })
    await page.getByLabel('拍照或选择照片').setInputFiles({
      name: 'installed.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64'),
    })
    await expect(page.getByRole('button', { name: '预览待上传照片 1' })).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: testInfo.outputPath('mobile-part-assembly.png'), fullPage: true, animations: 'disabled' })
    await page.route(requestPath, route => route.abort(), { times: 1 })
    await page.getByRole('button', { name: '提交质检' }).click()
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
      submitted = recorded.request_key
      await route.abort()
    }, { times: 1 })
    await page.getByRole('button', { name: '使用原编号重试' }).click()
    await expect(page.getByText('已提交质检', { exact: true })).toBeVisible()
    expect(submitted).toBe(localKey)
    await expect(page.getByText('待质检', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: '返回工作台' }).click()
    await page.getByRole('button', { name: '继续上次任务' }).click()
    await expect(page.getByText('待质检', { exact: true })).toBeVisible()

    const reviewer = await reviewContext.newPage()
    await login(reviewer, inspector)
    await reviewer.getByRole('button', { name: '我的任务' }).click()
    await reviewer.getByRole('button', { name: new RegExp(`预装零件.*${code}`) }).click()
    await reviewer.getByLabel('质检意见').fill('现场照片及装配位置核对通过')
    await reviewer.getByRole('button', { name: '质检通过' }).click()
    await expect(reviewer.getByText('质检已通过')).toBeVisible()

    await page.getByRole('button', { name: `${code}-001` }).click()
    await page.getByRole('button', { name: /后续装配/ }).click()
    await page.getByRole('button', { name: /剩余/ }).click()
    const forbidden = await page.request.get(`${assembly}/devices/resolve?identifier=${units[1].qr_id}`)
    expect(forbidden.status()).toBe(404)
    await page.getByLabel('本次安装数量').fill(String(expected - 1))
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
    await expect(page.getByRole('button', { name: '完成工序' })).toBeEnabled()
    await page.getByRole('button', { name: '完成工序' }).click()
    await expect(page.getByText('工序已完成', { exact: true })).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: testInfo.outputPath('mobile-assembly-complete.png'), fullPage: true, animations: 'disabled' })
    const stageUnit = await (await req.get(unitUrl)).json()
    expect(stageUnit.assembly_status).toBe('completed')
    expect(stageUnit.experiment_status).toBe('not_run')
    expect((await (await req.get(`${production}/units/${units[1].id}`)).json()).assembly_status).toBe('not_started')
  } finally {
    await reviewContext.close()
    await apiContext.close()
  }
})
