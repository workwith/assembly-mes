import { expect, test } from '@playwright/test'

test('工作台以 API 数据呈现，页面搜索和浏览器历史可导航', async ({ page }) => {
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置验收管理员账号和密码。')
  await page.goto('/')
  await page.getByLabel('用户名', { exact: true }).fill(admin)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('heading', { name: '工作台' })).toBeVisible()
  const teams = await page.request.get('/api/v1/teams')
  expect(teams.ok()).toBe(true)
  await expect(page.locator('.overview-card').filter({ hasText: '生产班组' }).locator('strong')).toHaveText(String((await teams.json()).length))
  await page.getByRole('button', { name: '查找页面' }).click()
  const search = page.getByRole('dialog', { name: '查找页面' })
  await search.getByRole('textbox', { name: '页面名称' }).fill('人员')
  await expect(search.getByRole('button', { name: '人员管理' })).toBeVisible()
  await search.getByRole('textbox', { name: '页面名称' }).press('Enter')
  await expect(page.getByRole('heading', { name: '人员管理' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: '面包屑' })).toContainText('人员管理')
  await page.goBack()
  await expect(page.getByRole('heading', { name: '工作台' })).toBeVisible()
})

for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
  test(`后台登录视觉基线 ${viewport.width}px`, async ({ page }) => {
    test.skip(process.env.MES_E2E_VISUAL !== '1', '视觉基线需启用 MES_E2E_VISUAL 和中文字体')
    await page.setViewportSize(viewport)
    await page.goto('/')
    await expect(page.getByRole('heading', { name: '管理后台登录' })).toBeVisible()
    await expect(page).toHaveScreenshot(`admin-login-${viewport.width}.png`, {
      animations: 'disabled', maxDiffPixelRatio: 0.005,
    })
  })
}
