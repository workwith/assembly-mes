import { expect, test } from '@playwright/test'
import { randomBytes } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import type { BomNode } from '@mes/shared-types'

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
    const dialog = page.getByRole('dialog', { name: '添加工序' })
    await dialog.getByLabel('新工序名称').fill(name)
    await dialog.getByRole('button', { name: '确认添加' }).click()
    await expect(page.getByLabel('工序名称', { exact: true })).toHaveValue(name)
  }
  async function choosePart(dialog: string, action: string) {
    const picker = page.getByRole('dialog', { name: dialog })
    await picker.getByRole('textbox', { name: '搜索 BOM 安装位置' }).fill('外筒母扣接头')
    await picker.getByRole('tree').getByText(/外筒母扣接头/).first().click()
    const image = picker.getByRole('img', { name: /外筒母扣接头.*三维截图 1/ })
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0)
    if (action === '关联该位置') {
      await image.click()
      await expect(page.locator('.el-image-viewer__wrapper')).toBeVisible()
      await page.locator('.el-image-viewer__close').click()
    }
    await picker.getByRole('button', { name: action, exact: true }).click()
  }
  async function previewMaterial() {
    const thumb = page.getByRole('button', { name: /放大 .*外筒母扣接头 零件截图/ })
    await page.locator('.route-material').first().scrollIntoViewIfNeeded()
    await expect(thumb).toBeVisible()
    await expect.poll(() => thumb.locator('img').evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
    const url = await thumb.locator('img').getAttribute('src')
    await thumb.click()
    const viewer = page.locator('.el-image-viewer__wrapper')
    await expect(viewer).toBeVisible()
    await expect(viewer.locator('img').first()).toHaveAttribute('src', url!)
    await viewer.locator('.el-image-viewer__close').click()
    await expect(viewer).toBeHidden()
  }

  await add('安装接头')
  await page.getByLabel('工位').fill('装配工位 A')
  await page.getByLabel('装配指导', { exact: true }).fill('按位置检查配合面，确认安装量后拍照。')
  await page.getByText('数量确认', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '数量确认' })).toBeChecked()
  await page.getByText('提高工序照片要求', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '提高工序照片要求' })).toBeChecked()
  await page.getByLabel('最少照片').fill('2')
  await page.getByRole('button', { name: '关联 BOM 零件' }).click()
  await choosePart('选择 BOM 安装位置', '关联该位置')
  await expect(page.getByRole('combobox', { name: '用途', exact: true })).toHaveCount(0)
  await previewMaterial()
  await page.getByLabel('安装分配量').fill('1')
  await page.getByLabel('本零件装配指导', { exact: true }).fill('让接头标记朝向导轨。')
  await page.getByText('必须拍照', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '必须拍照' })).toBeChecked()
  await page.getByText('关键零件', { exact: true }).click()
  await expect(page.getByRole('checkbox', { name: '关键零件' })).toBeChecked()
  await page.getByRole('button', { name: '引用 BOM 截图' }).click()
  await choosePart('引用 BOM 截图', '引用截图')
  await page.getByLabel('上传工艺附件').setInputFiles({
    name: 'assembly-note.txt', mimeType: 'text/plain', buffer: Buffer.from('Workshop note'),
  })
  await expect(page.getByRole('link', { name: /assembly-note.txt/ })).toBeVisible()

  await add('并行准备工序')
  const bomNodes: BomNode[] = await (await api.get(`/api/v1/bom/versions/${version.id}/nodes`)).json()
  const root = bomNodes.find(node => node.parent_id === null)!
  const hasChildren = new Set(bomNodes.map(node => node.parent_id))
  const leafCount = bomNodes.filter(node => !hasChildren.has(node.id)).length
  const prior = bomNodes.find(node => node.name === '外筒母扣接头')!
  await page.getByRole('button', { name: '关联 BOM 零件' }).click()
  const groupPicker = page.getByRole('dialog', { name: '选择 BOM 安装位置' })
  await groupPicker.getByRole('checkbox', { name: `选择 ${root.position_key} · ${root.name}`, exact: true }).check()
  await expect(groupPicker.getByText(`已选 ${leafCount} 个零件`)).toBeVisible()
  await expect(groupPicker.getByRole('img', { name: /三维截图 1/ })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('routing-bom-group-picker.png'), animations: 'disabled' })
  await groupPicker.getByRole('textbox', { name: '搜索 BOM 安装位置' }).fill(prior.name)
  await groupPicker.getByRole('checkbox', { name: `选择 ${prior.position_key} · ${prior.name}`, exact: true }).uncheck()
  await expect(groupPicker.getByText(`已选 ${leafCount - 1} 个零件`)).toBeVisible()
  await expect(groupPicker.getByRole('combobox', { name: '关联用途' })).toHaveCount(0)
  await groupPicker.getByRole('button', { name: '关联所选零件' }).click()
  await expect(page.getByRole('textbox', { name: '安装分配量' })).toHaveCount(leafCount - 1)
  await add('装配收尾')
  await page.getByText('选择需要先完成的工序', { exact: true }).click()
  await page.getByRole('option', { name: /安装接头/ }).click()
  await page.getByRole('option', { name: /并行准备工序/ }).click()
  await page.keyboard.press('Escape')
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
  await expect(page.getByText('让接头标记朝向导轨。', { exact: true })).toBeVisible()
  await expect(page.getByRole('checkbox', { name: '必须拍照' })).toBeChecked()
  await expect(page.getByRole('checkbox', { name: '必须拍照' })).toBeDisabled()
  await expect(page.getByLabel('工序名称', { exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: '添加工序' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '删除草稿' })).toHaveCount(0)
  await previewMaterial()
  await page.locator('.route-material').first().screenshot({ path: testInfo.outputPath('published-material.png') })
  await page.getByRole('button', { name: '修订工艺' }).click()
  await expect(page.getByText('修订草稿已打开')).toBeVisible()
  await expect(page.getByRole('region', { name: '当前工艺版本' })).toContainText('V2')
  await expect(page.getByRole('region', { name: '工序列表' }).getByRole('button', { name: /装配收尾.*2 项前置/ })).toBeVisible()
  await page.getByLabel('工序名称', { exact: true }).fill('安装修订接头')
  await add('记录扭矩标识')
  await page.getByRole('button', { name: '保存草稿' }).click()
  await expect(page.getByText('草稿已保存', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await page.getByRole('textbox', { name: '搜索工艺路线' }).fill(productName)
  await expect(page.getByRole('row', { name: /设备装配验收路线.*V1.*已发布/ })).toBeVisible()
  await expect(page.getByRole('row', { name: /设备装配验收路线.*V2.*草稿/ })).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('routing-versions.png'), fullPage: true })
  await page.getByRole('row', { name: /设备装配验收路线.*V2.*草稿/ }).getByRole('button', { name: '打开' }).click()
  await page.getByRole('button', { name: '删除草稿' }).click()
  const deleteRoute = page.getByRole('dialog', { name: '删除工艺草稿' })
  await expect(deleteRoute).toContainText('V2')
  await deleteRoute.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByText('工艺草稿已删除')).toBeVisible()
  await expect(page.getByRole('row', { name: /设备装配验收路线.*V2.*草稿/ })).toHaveCount(0)
})
