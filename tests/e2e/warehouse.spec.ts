import { expect, test } from '@playwright/test'
import { randomUUID } from 'node:crypto'

test('库存备件登记、分类、库位筛选及编辑', async ({ page }, testInfo) => {
  const username = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!username || !password) throw new Error('请设置验收管理员账号和密码。')
  const login = await page.request.post('/api/v1/auth/login', {
    headers: { 'X-MES-Request': '1' }, data: { username, password },
  })
  expect(login.ok()).toBeTruthy()
  await page.goto('/')
  const navigation = page.getByRole('navigation', { name: '后台功能' })
  await navigation.getByRole('button', { name: '库房管理' }).click()
  await navigation.getByRole('button', { name: '到货管理' }).click()
  await expect(page.getByRole('heading', { name: '到货管理' })).toBeVisible()
  await expect(page.getByLabel('搜索到货')).toBeVisible()
  await navigation.getByRole('button', { name: '库存管理' }).click()
  const partName = '密封轴承-' + randomUUID().slice(0, 8)
  await page.getByRole('button', { name: '新增备件' }).click()
  const form = page.getByRole('dialog', { name: '新增备件' })
  await form.getByLabel('备件名称').fill(partName)
  await form.getByLabel('规格', { exact: true }).fill('6203-2RS')
  await form.getByLabel('货架', { exact: true }).fill('A')
  await form.getByLabel('层号').fill('2')
  await form.getByLabel('位号').fill('03')
  await form.getByLabel('数量').fill('8')
  await form.getByLabel('新分类名称').fill(partName + '-分类')
  await form.getByRole('button', { name: '新建分类' }).click()
  await expect(form.getByText(partName + '-分类', { exact: true }).first()).toBeVisible()
  const photo = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 32
    const context = canvas.getContext('2d')!
    context.fillStyle = '#345e97'
    context.fillRect(0, 0, 32, 32)
    return canvas.toDataURL().split(',')[1]
  })
  await form.getByLabel('备件照片').setInputFiles({ name: 'stock.png', mimeType: 'image/png', buffer: Buffer.from(photo, 'base64') })
  await form.getByRole('button', { name: '保存备件' }).click()
  const row = page.getByRole('row', { name: new RegExp(partName) })
  await expect(row).toContainText('A 架 / 2 层 / 03 号')
  const image = row.getByRole('img', { name: partName })
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(32)
  await row.getByRole('button', { name: '编辑' }).click()
  const edit = page.getByRole('dialog', { name: '编辑备件' })
  await edit.getByLabel('数量').fill('5')
  await edit.getByRole('button', { name: '保存备件' }).click()
  await expect(row.getByRole('cell', { name: '5', exact: true })).toBeVisible()
  await page.getByLabel('搜索备件').fill(partName)
  await page.getByLabel('筛选货架').fill('B')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(page.getByText('暂无匹配的备件')).toBeVisible()
  await page.getByLabel('筛选货架').fill('A')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(row).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('warehouse-stock.png'), animations: 'disabled' })
  await page.reload()
  await expect(navigation.getByRole('button', { name: '库存管理' })).toHaveAttribute('aria-current', 'page')
})

test('库房账号手机拍照登记与库存编辑相互独立', async ({ page, browser, baseURL }, testInfo) => {
  test.setTimeout(60000)
  const username = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!username || !password) throw new Error('请设置验收管理员账号和密码。')
  const suffix = randomUUID().slice(0, 8)
  const worker = 'store-' + suffix
  const name = '阀门-' + suffix
  const headers = { 'X-MES-Request': '1' }
  expect((await page.request.post('/api/v1/auth/login', { headers, data: { username, password } })).ok()).toBeTruthy()
  await page.goto('/#/personnel')
  await page.getByRole('button', { name: '新增人员' }).click()
  await page.getByLabel('用户名').fill(worker)
  await page.getByLabel('姓名').fill(worker)
  await page.getByLabel('初始密码').fill(suffix)
  await page.getByText('装配员', { exact: true }).last().click()
  await page.getByText('库房人员', { exact: true }).last().click()
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByText('已保存')).toBeVisible()
  await page.goto('/#/inventory')
  await page.getByRole('button', { name: '新增备件' }).click()
  const dialog = page.getByRole('dialog', { name: '新增备件' })
  await dialog.getByLabel('备件名称').fill(name)
  await dialog.getByLabel('数量').fill('')
  await dialog.getByRole('button', { name: '保存备件' }).click()
  await expect(page.getByRole('row', { name: new RegExp(name) })).toContainText('未设置库位')

  const phone = await browser.newPage({ baseURL, viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true })
  try {
    await phone.goto('/mobile/')
    await phone.getByLabel('用户名').fill(worker)
    await phone.getByLabel('密码', { exact: true }).fill(suffix)
    await phone.getByRole('button', { name: '登录', exact: true }).click()
    await expect(phone.getByRole('heading', { name: '库房工作台' })).toBeVisible()
    await expect(phone.getByText('我的任务')).toHaveCount(0)
    await phone.getByText('到货登记', { exact: true }).click()
    await phone.getByLabel('到货名称').fill(name)
    await phone.getByLabel('数量').fill('5.5')
    await phone.getByLabel('单位').fill('米')
    const photo = { name: 'arrival.png', mimeType: 'image/png', buffer: await phone.screenshot() }
    await phone.getByLabel('拍照', { exact: true }).setInputFiles(photo)
    await phone.getByLabel('从相册选择').setInputFiles(photo)
    await phone.getByRole('button', { name: '移除照片 1' }).click()
    await phone.getByLabel('拍照', { exact: true }).setInputFiles(photo)
    await expect(phone.locator('img')).toHaveCount(2)
    expect(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
    await phone.getByRole('button', { name: '确认登记' }).click()
    await expect(phone.locator('article').first()).toContainText('5.5 米')
    await expect(phone.locator('article').first().locator('img')).toHaveCount(2)
    await phone.screenshot({ path: testInfo.outputPath('arrivals.png') })
    await phone.getByText('返回库房工作台', { exact: false }).click()
    await phone.getByText('库存查询', { exact: true }).click()
    const item = phone.locator('article').filter({ hasText: name })
    await expect(item).toContainText('库存 0')
    await item.getByRole('button', { name: '编辑' }).click()
    await phone.getByLabel('数量').fill('9')
    await phone.getByLabel('货架').fill('A')
    await phone.getByLabel('拍照', { exact: true }).setInputFiles(photo)
    await phone.getByRole('button', { name: '保存备件' }).click()
    await expect(item).toContainText('库存 9')
    await expect(item).toContainText('A 架')
    await expect(item.locator('img')).toBeVisible()
    await page.goto('/#/receiving')
    await page.getByLabel('搜索到货').fill(name)
    await page.getByRole('button', { name: '查询', exact: true }).click()
    const row = page.getByRole('row', { name: new RegExp(name) })
    await expect(row).toContainText(worker)
    await expect(row).toContainText('5.5 米')
    await row.locator('img').click()
    await expect(page.locator('.el-image-viewer__wrapper')).toBeVisible()
  } finally {
    await phone.close()
  }
})

test('手机仅拍照新增备件，后台通过编号补录名称', async ({ page, browser, baseURL }) => {
  const username = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!username || !password) throw new Error('请设置验收管理员账号和密码。')
  const phone = await browser.newPage({ baseURL, viewport: { width: 320, height: 640 }, isMobile: true, hasTouch: true })
  try {
    await phone.goto('/mobile/')
    await phone.getByLabel('用户名', { exact: true }).fill(username)
    const field = phone.getByLabel('密码', { exact: true })
    await field.fill(password)
    await phone.getByRole('button', { name: '显示密码' }).click()
    await expect(field).toHaveAttribute('type', 'text')
    await phone.getByRole('button', { name: '隐藏密码' }).click()
    await expect(field).toHaveAttribute('type', 'password')
    await field.press('Enter')
    await phone.getByRole('button', { name: '库房工作台' }).click()
    await phone.getByRole('button', { name: '新增备件' }).click()
    const save = phone.getByRole('button', { name: '保存备件' })
    await save.click()
    await expect(phone.getByRole('alert')).toContainText('请填写任意一项')
    await phone.getByLabel('拍照', { exact: true }).setInputFiles({
      name: 'stock.png', mimeType: 'image/png', buffer: await phone.screenshot(),
    })
    await save.click()
    const record = phone.locator('article').first()
    await expect(record).toContainText('未命名备件 #')
    const label = await record.locator('h2').innerText()
    expect((await page.request.post('/api/v1/auth/login', {
      headers: { 'X-MES-Request': '1' }, data: { username, password },
    })).ok()).toBeTruthy()
    await page.goto('/#/inventory')
    await page.getByLabel('搜索备件').fill(label)
    await page.getByRole('button', { name: '查询', exact: true }).click()
    await page.getByRole('row').filter({ hasText: label }).getByRole('button', { name: '编辑' }).click()
    const dialog = page.getByRole('dialog', { name: '编辑备件' })
    const name = '补录-' + randomUUID().slice(0, 8)
    await dialog.getByLabel('备件名称').fill(name)
    await dialog.getByRole('button', { name: '保存备件' }).click()
    await expect(page.getByRole('row').filter({ hasText: name }).locator('img')).toBeVisible()
  } finally {
    await phone.close()
  }
})
