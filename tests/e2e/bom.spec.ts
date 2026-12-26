import { expect, test } from '@playwright/test'
import { existsSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import type { BomNode, BomNodeDetail } from '@mes/shared-types'

const sample = process.env.MES_BOM_WORKBOOK ?? 'fixtures/电池BOM 20260715210216.xlsx'

test('真实 BOM 导入、预览、搜索、看图及发布', async ({ page }, testInfo) => {
  test.skip(!existsSync(sample), '需要真实 BOM 工作簿')
  const admin = process.env.MES_E2E_ADMIN
  const password = process.env.MES_E2E_ADMIN_PASSWORD
  if (!admin || !password) throw new Error('请设置测试管理员账号和密码。')

  await page.goto('/')
  await page.getByLabel('用户名', { exact: true }).fill(admin)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByRole('button', { name: '研发管理' }).click()
  await page.getByRole('navigation', { name: '后台功能' }).getByRole('button', { name: 'BOM 管理' }).click()
  await page.getByRole('button', { name: '新建型号' }).click()
  const modelCode = `BOM-e2e-${randomBytes(5).toString('hex')}`
  await page.getByLabel('型号编码').fill(modelCode)
  await page.getByLabel('型号名称').fill('M1 导入验收型号')
  await page.getByRole('button', { name: '保存型号' }).click()
  await expect(page.getByText('型号已创建')).toBeVisible()

  await page.getByRole('button', { name: '导入 Excel' }).click()
  const upload = page.getByLabel('Excel 工作簿')
  await upload.setInputFiles({
    name: 'invalid.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('invalid workbook'),
  })
  await expect(page.getByRole('dialog', { name: '导入工作簿' }).getByRole('alert')).toContainText('无法读取 Excel 工作簿')
  await expect(page.getByRole('button', { name: '创建草稿并校验' })).toBeDisabled()
  await upload.setInputFiles(sample)
  await expect(page.getByText('已识别标准 BOM 格式', { exact: false })).toBeVisible()
  await expect(page.getByLabel('名称列', { exact: true })).toBeHidden()
  await page.getByRole('button', { name: '查看导入设置' }).click()
  await expect(page.getByLabel('标记列（从根到叶）')).toHaveValue('B,C,D,E,F,G')
  await expect(page.getByLabel('本级数量列', { exact: true })).toHaveValue('U')
  await page.getByRole('button', { name: '收起导入设置' }).click()
  await expect(page.getByText('材质（AF）')).toBeVisible()
  await page.getByRole('button', { name: '查看导入设置' }).click()
  await expect(page.getByLabel('名称列', { exact: true })).toHaveValue('S')
  await expect(page.getByLabel('物料编码列', { exact: true })).toHaveValue('R')
  await expect(page.getByLabel('材质列', { exact: true })).toHaveValue('AF')
  await page.getByLabel('版本号').fill('V1')
  await page.screenshot({ path: testInfo.outputPath('bom-import-standard.png') })
  await page.getByRole('button', { name: '创建草稿并校验' }).click()
  await expect(page.getByText('69 个安装位置 · 65 种物料 · 69/69 个图片引用已关联')).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: '版本列表' }).click()
  const versions = page.getByRole('dialog', { name: '版本列表' })
  await versions.getByRole('textbox', { name: '搜索版本' }).fill('不存在')
  await expect(versions.getByText('没有匹配的版本')).toBeVisible()
  await versions.getByRole('textbox', { name: '搜索版本' }).fill('V1')
  await versions.getByRole('button', { name: /^V1/ }).click()
  await page.getByRole('button', { name: '导入报告 · 0 项错误 · 18 项警告' }).click()
  const report = page.getByRole('dialog', { name: '导入报告' })
  await report.getByRole('button', { name: '警告 18' }).click()
  await expect(report.getByText('H7', { exact: true })).toBeVisible()
  await report.getByRole('button', { name: '错误 0' }).click()
  await expect(report.getByText('此类别暂无记录')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(report).toBeHidden()

  await page.getByRole('button', { name: '全部展开' }).click()
  await page.getByRole('tree').getByText('hex socket set screws with flat point gb1', { exact: true }).first().click()
  await expect(page.getByRole('heading', { name: 'hex socket set screws with flat point gb1' })).toBeVisible()
  await page.getByLabel('搜索零件').fill('外筒母扣接头')
  await page.getByRole('tree').getByText('外筒母扣接头', { exact: true }).click()
  await expect(page.getByText('累计数量', { exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: '零件属性' }).getByText('4145H', { exact: true })).toBeVisible()
  const picture = page.getByRole('img', { name: '外筒母扣接头 图片 1' })
  await expect.poll(() => picture.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0)
  await picture.click()
  await expect(page.locator('.el-image-viewer__wrapper')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.locator('.el-image-viewer__wrapper')).toHaveCount(0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('bom-management.png'), fullPage: true })

  const tree = page.getByRole('region', { name: 'BOM 结构树' })
  const part = page.getByRole('region', { name: '零件属性' })
  const media = page.getByRole('region', { name: '三维截图' })
  const desktop = await Promise.all([tree.boundingBox(), part.boundingBox(), media.boundingBox()])
  expect(desktop[0]!.x).toBeLessThan(desktop[1]!.x)
  expect(desktop[1]!.x).toBeLessThan(desktop[2]!.x)
  expect(desktop[0]!.y).toBe(desktop[2]!.y)
  await page.setViewportSize({ width: 390, height: 844 })
  const narrow = await Promise.all([tree.boundingBox(), part.boundingBox(), media.boundingBox()])
  expect(narrow[0]!.x).toBe(narrow[2]!.x)
  expect(narrow[0]!.y).toBeLessThan(narrow[1]!.y)
  expect(narrow[1]!.y).toBeLessThan(narrow[2]!.y)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.screenshot({ path: testInfo.outputPath('bom-mobile.png'), fullPage: true })
  await page.setViewportSize({ width: 1280, height: 720 })

  // The workbook has one image per node. Exercise gallery switching with two real image URLs in the test response.
  const nodeUrl = (await picture.getAttribute('src'))!.replace(/\/media\/[^/]+$/, '')
  const nodesUrl = nodeUrl.slice(0, nodeUrl.lastIndexOf('/'))
  const nodeList: BomNode[] = await (await page.request.get(nodesUrl)).json()
  const root = nodeList.find(node => node.parent_id == null)!
  const rootDetail: BomNodeDetail = await (await page.request.get(`${nodesUrl}/${root.id}`)).json()
  const nodeDetail: BomNodeDetail = await (await page.request.get(nodeUrl)).json()
  const routeMatch = (url: URL) => url.pathname === nodeUrl
  await page.route(routeMatch, route => route.fulfill({
    json: { ...nodeDetail, media: [...nodeDetail.media, rootDetail.media[0]] },
  }))
  await tree.getByText('外筒母扣接头', { exact: true }).click()
  await media.getByRole('button', { name: '下一张' }).click()
  await expect(media.getByRole('img', { name: '外筒母扣接头 图片 2' })).toHaveAttribute('src', rootDetail.media[0].url)
  await media.getByRole('button', { name: '查看图片 1' }).click()
  await expect(picture).toHaveAttribute('src', nodeDetail.media[0].url)
  await page.unroute(routeMatch)

  await page.getByRole('button', { name: '发布版本' }).click()
  const confirmation = page.getByRole('dialog', { name: '确认发布版本' })
  await expect(confirmation.getByText(/18 项警告/)).toBeVisible()
  await confirmation.getByRole('button', { name: '确认发布', exact: true }).click()
  await expect(page.getByText('版本已发布', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '发布版本' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '弃用草稿' })).toHaveCount(0)
})
