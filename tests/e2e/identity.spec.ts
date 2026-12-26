import { expect, test } from '@playwright/test'
import { randomBytes } from 'node:crypto'

test('管理员创建人员，装配工直接登录后自主改密', async ({ page, browser, baseURL }) => {
  const admin = process.env.MES_E2E_ADMIN
  const adminPassword = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !adminPassword) {
    throw new Error('请设置 MES_E2E_ADMIN 和 MES_E2E_ADMIN_PASSWORD。')
  }
  const suffix = randomBytes(5).toString('hex')
  const username = `e2e-${suffix}`
  const password = randomBytes(16).toString('hex')
  const newPassword = randomBytes(16).toString('hex')
  const workerName = `装配工 ${suffix}`

  await page.goto('/')
  await page.getByLabel('用户名', { exact: true }).fill(admin)
  await page.getByLabel('密码', { exact: true }).fill(adminPassword)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('heading', { name: '生产进度' })).toBeVisible()
  const navigation = page.getByRole('navigation', { name: '后台功能' })
  await navigation.getByRole('button', { name: '系统管理' }).click()
  await navigation.getByRole('button', { name: '人员管理' }).click()
  await expect(page.getByRole('heading', { name: '人员管理' })).toBeVisible()
  await page.getByRole('button', { name: '新增人员' }).click()
  await page.getByLabel('用户名').fill(username)
  await page.getByLabel('姓名').fill(workerName)
  await page.getByLabel('初始密码').fill(password)
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByText('已保存')).toBeVisible()
  const people = page.getByRole('region', { name: '人员列表' })
  await people.getByRole('textbox', { name: '搜索人员' }).fill(username)
  await expect(people.getByRole('row', { name: new RegExp(username) })).toBeVisible()
  await people.getByRole('combobox', { name: '筛选状态' }).selectOption('inactive')
  await expect(people.getByText('没有匹配的人员')).toBeVisible()
  await people.getByRole('combobox', { name: '筛选状态' }).selectOption('active')
  await people.getByRole('button', { name: '编辑', exact: true }).click()
  const editor = page.getByRole('dialog', { name: '编辑人员' })
  await expect(editor.getByLabel('姓名')).toHaveValue(workerName)
  await editor.getByRole('button', { name: '取消', exact: true }).click()
  await expect(editor).toBeHidden()
  await navigation.getByRole('button', { name: '操作日志' }).click()
  await expect(page.getByRole('heading', { name: '操作日志' })).toBeVisible()
  await expect(page.getByRole('cell', { name: '新增人员', exact: true }).first()).toBeVisible()
  await page.getByRole('textbox', { name: '搜索操作记录' }).fill('新增人员')
  await page.getByRole('button', { name: '查看', exact: true }).first().click()
  await expect(page.getByRole('dialog', { name: '操作详情' }).getByText('记录内容')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByLabel('开始日期').fill('2000-01-01')
  await page.getByLabel('结束日期').fill('2000-01-01')
  await page.getByRole('button', { name: '按日期查询' }).click()
  await expect(page.getByText('所选日期暂无操作记录')).toBeVisible()
  await page.getByRole('button', { name: '清除日期' }).click()
  await expect(page.getByRole('cell', { name: '新增人员', exact: true }).first()).toBeVisible()


  const mobile = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  try {
    const phone = await mobile.newPage()
    await phone.goto('/mobile/')
    await phone.getByRole('textbox', { name: '用户名' }).fill(username)
    await phone.getByLabel('密码', { exact: true }).fill(password)
    await phone.getByRole('button', { name: '登录', exact: true }).click()
    await expect(phone.getByRole('heading', { name: '移动工作台', exact: true })).toBeVisible()
    await phone.getByRole('button', { name: '修改密码' }).click()
    await phone.getByLabel('当前密码', { exact: true }).fill(password)
    await phone.getByLabel('新密码', { exact: true }).fill(newPassword)
    await phone.getByRole('button', { name: '保存新密码' }).click()
    await expect(phone.getByText('密码已修改')).toBeVisible()
    await expect(phone.getByText(workerName, { exact: true })).toBeVisible()
    await phone.reload()
    await expect(phone.getByRole('heading', { name: '移动工作台', exact: true })).toBeVisible()
    const denied = await mobile.request.get('/api/v1/users')
    expect(denied.status()).toBe(403)
    await phone.getByRole('button', { name: '退出登录' }).click()
    await expect(phone.getByRole('heading', { name: '移动工作台登录' })).toBeVisible()
    const manifest = await mobile.request.get('/mobile/manifest.webmanifest')
    expect((await manifest.json()).display).toBe('standalone')

    await expect.poll(() => phone.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true)
    await mobile.setOffline(true)
    await phone.reload()
    await expect(phone.getByRole('heading', { name: '网络不可用' })).toBeVisible()
  } finally {
    await mobile.close()
  }
})
