import type { groupPicks } from '@mes/api-client'
import writeExcelFile, { type Image as ExcelImage, type Row } from 'write-excel-file/browser'

async function thumbnail(url: string, row: number): Promise<ExcelImage> {
  const response = await fetch(url, { signal: AbortSignal.timeout(30000) })
  if (!response.ok) throw new Error('三维图读取失败')
  const bitmap = await createImageBitmap(await response.blob())
  const canvas = document.createElement('canvas')
  try {
    // 保留两倍显示分辨率，统一转换为 Excel 支持的 PNG。
    const scale = Math.min(288 / bitmap.width, 192 / bitmap.height, 1)
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('无法生成缩略图')
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  } finally {
    bitmap.close()
  }
  const content = await new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('无法生成 PNG')))
  })
  const scale = Math.min(144 / canvas.width, 96 / canvas.height, 1)
  const width = Math.max(1, Math.round(canvas.width * scale))
  const height = Math.max(1, Math.round(canvas.height * scale))
  return {
    content, contentType: 'image/png', width, height, dpi: 96,
    anchor: { row, column: 5 },
    offsetX: Math.round((168 - width) / 2),
    offsetY: Math.round((112 - height) / 2),
  }
}

export async function downloadPickingBom(groups: ReturnType<typeof groupPicks>, filename: string) {
  const data: Row[] = [
    ['名称', '图号', '规格', '数量', '三维图'].map(value => ({ value, fontWeight: 'bold' as const })),
  ]
  const images: ExcelImage[] = []
  // 分批读取，限制同时解码的原图数量，按原始汇总顺序写入。
  const batchSize = 4
  for (let start = 0; start < groups.length; start += batchSize) {
    const batch = groups.slice(start, start + batchSize)
    const results = await Promise.allSettled(batch.map(async ({ lines }, index) => {
      const url = lines.find(line => line.image)?.image
      return url ? thumbnail(url, start + index + 2) : null
    }))
    batch.forEach(({ part, required }, index) => {
      const result = results[index]
      const image = result.status === 'fulfilled' ? result.value : null
      if (image) images.push(image)
      // Excel 仅保留 15 位有效数字，超长数量以文本保存。
      const digits = required.replace('.', '').replace(/^0+|0+$/g, '')
      const quantity = digits.length > 15 ? required : Number(required)
      const style = { alignVertical: 'center' as const }
      data.push([
        { ...style, value: part.name ?? '', height: image ? 84 : 20 },
        { ...style, value: part.code ?? '' },
        { ...style, value: part.spec || part.config },
        { ...style, value: quantity },
        result.status === 'rejected' ? '图片读取失败' : null,
      ])
    })
  }
  await writeExcelFile(data, {
    sheet: '领料BOM',
    columns: [32, 32, 40, 18, 25].map(width => ({ width })),
    images: images.length ? images : undefined,
  }).toFile(filename + '.xlsx')
}
