import { expect, test } from '@playwright/test'
import { randomBytes } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'

const sample = process.env.MES_BOM_WORKBOOK ?? 'fixtures/电池BOM 20260715210216.xlsx'
const headers = { 'X-MES-Request': '1' }

test.use({ actionTimeout: 15000 })
const mapping = {
  sheet: 'Sheet1', header_row: 1, hierarchy: 'markers', marker_columns: ['B', 'C', 'D', 'E', 'F', 'G'], default_unit: '件',
  columns: { name: 'O', fallback_name: 'H', material_key: 'H', code: 'P', specification: 'M', quantity: 'U', position: 'A', source_total: 'K' },
}

test('从已发布 BOM 创建工艺，分配零件、配置并行依赖并发布', async ({ page }, testInfo) => {
  test.skip(!existsSync(sample), '需要 M1 验收工作簿')
  test.setTimeout(90000)
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置验收管理员账号和密码。')
  const productName = '工艺验收 ' + randomBytes(4).toString('hex')
  const productCode = 'ROUTING-' + randomBytes(4).toString('hex')
  const api = page.request
  const login = await api.post('/api/v1/auth/login', { headers, data: { username: admin, password } })
  expect(login.ok()).toBeTruthy()
  const created = await api.post('/api/v1/bom/models', { headers, data: { code: productCode, name: productName } })
  expect(created.ok()).toBeTruthy()
  const model = await created.json()
  const imported = await api.post('/api/v1/bom/versions/import', { headers, multipart: {
    model_id: String(model.id), version_code: 'BASE', configuration: JSON.stringify(mapping),
    file: { name: 'fixture.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: readFileSync(sample) },
  } })
  expect(imported.ok(), await imported.text()).toBeTruthy()
  const version = await imported.json()
  const published = await api.post(`/api/v1/bom/versions/${version.id}/publish`, { headers })
  expect(published.ok()).toBeTruthy()

  await page.goto('/#/routing')
  await page.getByRole('button', { name: '新建工艺路线' }).click()
  const create = page.getByRole('dialog', { name: '新建工艺路线' })
  await create.getByRole('combobox', { name: '选择产品型号' }).selectOption(String(model.id))
  await expect(create.getByRole('combobox', { name: '已发布 BOM' })).toHaveValue(String(version.id))
  await create.getByLabel('路线编号').fill('ASSEMBLY')
  await create.getByLabel('路线名称').fill('设备装配验收路线')
  await create.getByRole('button', { name: '创建草稿' }).click()
  await expect(page.getByText('草稿已创建', { exact: true })).toBeVisible()

  async function add(name: string) {
    await page.getByRole('button', { name: '添加工序' }).click()
    await page.getByLabel('工序名称').fill(name)
  }
  async function choosePart(dialog: string, action: string) {
    const picker = page.getByRole('dialog', { name: dialog })
    await picker.getByRole('textbox', { name: '搜索 BOM 安装位置' }).fill('外筒母扣接头')
    await picker.getByRole('tree').getByText(/外筒母扣接头/).first().click()
    await picker.getByRole('button', { name: action }).click()
  }
  await add('安装接头')
  await page.getByLabel('工位').fill('装配工位 A')
  await page.getByLabel('装配指导').fill('按位置检查配合面，确认安装量后拍照。')
  await page.getByText('数量确认', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '数量确认' })).toBeChecked()
  await page.getByText('必拍照片', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '必拍照片' })).toBeChecked()
  await page.getByLabel('最少照片').fill('2')
  await page.getByRole('button', { name: '关联 BOM 零件' }).click()
  await choosePart('选择 BOM 安装位置', '关联该位置')
  await page.getByRole('combobox', { name: '用途', exact: true }).selectOption('install')
  await page.getByLabel('安装分配量').fill('1')
  await page.getByText('关键零件', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '关键零件' })).toBeChecked()
  await page.getByRole('button', { name: '引用 BOM 截图' }).click()
  await choosePart('引用 BOM 截图', '引用截图')
  await page.getByLabel('上传工艺附件').setInputFiles({
    name: 'assembly-note.txt', mimeType: 'text/plain', buffer: Buffer.from('Workshop note'),
  })
  await expect(page.getByRole('link', { name: /assembly-note.txt/ })).toBeVisible()

  await add('并行准备工序')
  await add('装配质检')
  await page.getByRole('combobox', { name: '执行角色' }).selectOption('inspector')
  await page.getByText('要求质检', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '要求质检' })).toBeChecked()
  await page.getByText('选择需要先完成的工序', { exact: true }).click()
  await page.getByRole('option', { name: /安装接头/ }).click()
  await page.getByRole('option', { name: /并行准备工序/ }).click()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '关联 BOM 零件' }).click()
  await choosePart('选择 BOM 安装位置', '关联该位置')
  await page.getByRole('combobox', { name: '用途', exact: true }).selectOption('inspect')
  await page.getByRole('button', { name: '保存草稿' }).click()
  await expect(page.getByText('草稿已保存', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: '校验路线' }).click()
  await expect(page.getByRole('dialog', { name: '工艺校验报告' })).toContainText('0 项错误 · 0 项警告')
  await page.keyboard.press('Escape')
  await page.getByRole('region', { name: '工序列表' }).getByRole('button', { name: /安装接头/ }).click()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('routing-workbench.png'), fullPage: true })
  await page.getByRole('button', { name: '发布工艺版本' }).click()
  await page.getByRole('dialog', { name: '确认发布工艺版本' }).getByRole('button', { name: '确认发布' }).click()
  await expect(page.getByText('工艺版本已发布', { exact: true })).toBeVisible()
  await expect(page.getByLabel('工序名称')).toBeDisabled()
  await expect(page.getByRole('button', { name: '添加工序' })).toHaveCount(0)
  await page.getByRole('button', { name: '复制版本' }).click()
  await page.getByLabel('新版本号').fill('V2')
  await page.getByRole('button', { name: '复制为草稿' }).click()
  await expect(page.getByText('已复制为新草稿')).toBeVisible()
  await expect(page.getByRole('region', { name: '当前工艺版本' })).toContainText('V2')
  await expect(page.getByRole('region', { name: '工序列表' }).getByRole('button', { name: /装配质检.*2 项前置/ })).toBeVisible()
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await page.getByRole('textbox', { name: '搜索工艺路线' }).fill(productName)
  await expect(page.getByRole('row', { name: /设备装配验收路线.*V1.*已发布/ })).toBeVisible()
  await expect(page.getByRole('row', { name: /设备装配验收路线.*V2.*草稿/ })).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('routing-versions.png'), fullPage: true })
})
