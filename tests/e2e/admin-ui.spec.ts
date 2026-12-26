import { expect, test } from '@playwright/test'

test('工作台以 API 数据呈现，页面搜索和浏览器历史可导航', async ({ page }) => {
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置验收管理员账号和密码。')
  await page.goto('/')
  await page.getByLabel('用户名', { exact: true }).fill(admin)
  await page.getByLabel('密码', { exact: true }).fill(password)
  const metricResponse = page.waitForResponse(response => response.url().endsWith('/production/overview') && response.ok())
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('heading', { name: '生产进度' })).toBeVisible()
  const metrics = await (await metricResponse).json()
  const chart = page.getByRole('article', { name: '工序进度' })
  const counts = new Intl.NumberFormat('zh-CN')
  const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 })
  const tasks = metrics.pending_tasks + metrics.active_tasks + metrics.completed_tasks
  const units = metrics.pending_units + metrics.active_units + metrics.completed_units
  const orders = metrics.draft_orders + metrics.issued_orders + metrics.paused_orders + metrics.closed_orders
  await expect(chart.getByRole('listitem').filter({ hasText: '已完成' }).locator('b')).toHaveText(counts.format(metrics.completed_tasks))
  await expect(chart.getByText(tasks ? percent.format(metrics.completed_tasks / tasks) : '—', { exact: true })).toBeVisible()
  await expect(page.getByRole('article', { name: '设备装配' })
    .getByText(units ? percent.format(metrics.completed_units / units) : '—', { exact: true })).toBeVisible()
  await expect(page.getByRole('article', { name: '工单状态' }).locator('.dial-content strong')).toHaveText(counts.format(orders))
  const refreshed = page.waitForResponse(response => response.url().endsWith('/production/overview') && response.ok())
  const refresh = page.getByRole('button', { name: '刷新', exact: true })
  await expect(refresh).toHaveText('')
  await refresh.click()
  await refreshed
  await expect(page.getByRole('region', { name: '问题排期' })).toBeVisible()
  await expect(page.getByRole('region', { name: '最近操作' })).toHaveCount(0)
  await page.getByRole('button', { name: '查找页面' }).click()
  const search = page.getByRole('dialog', { name: '查找页面' })
  await search.getByRole('textbox', { name: '页面名称' }).fill('人员')
  await expect(search.getByRole('button', { name: '人员管理' })).toBeVisible()
  await search.getByRole('textbox', { name: '页面名称' }).press('Enter')
  await expect(page.getByRole('heading', { name: '人员管理' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: '面包屑' })).toContainText('人员管理')
  await page.goBack()
  await expect(page.getByRole('heading', { name: '生产进度' })).toBeVisible()
  await page.getByRole('button', { name: '移动工作台', exact: true }).click()
  const mobile = page.getByRole('dialog', { name: '移动工作台' })
  const qr = mobile.getByRole('img', { name: '移动工作台访问二维码' })
  await expect(qr.or(mobile.getByText('请用手机可访问的局域网地址打开管理后台，再生成二维码。'))).toBeVisible()
  await expect(mobile.getByRole('link')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: '生产进度', exact: true })).toBeVisible()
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

test('菜单分组、折叠记忆和规划页', async ({ page }, info) => {
  await page.request.post('/api/v1/auth/login', {
    headers: { 'X-MES-Request': '1' },
    data: { username: process.env.MES_E2E_ADMIN, password: process.env.MES_E2E_ADMIN_PASSWORD },
  })
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '后台功能' })
  const group = nav.getByRole('button', { name: '采购管理' })
  await group.click()
  await nav.getByRole('button', { name: '采购订单' }).click()
  await expect(page.getByText('该功能正在建设中')).toBeVisible()
  await group.click()
  await expect(group).toHaveAttribute('aria-expanded', 'false')
  await page.getByRole('button', { name: '收起菜单' }).click()
  await page.reload()
  await expect(page.getByRole('button', { name: '展开菜单' })).toBeVisible()
  await nav.getByRole('button', { name: '生产管理' }).click()
  for (const name of ['设备实例', '装配追溯']) {
    await nav.getByRole('button', { name, exact: true }).click()
    await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()
  }
  await page.reload()
  await expect(nav.getByRole('button', { name: '装配追溯' })).toHaveAttribute('aria-current', 'page')
  await page.screenshot({path: info.outputPath('menu.png')})
})
