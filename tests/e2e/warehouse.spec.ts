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
  await expect(page.getByText('开发中', { exact: true })).toBeVisible()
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
