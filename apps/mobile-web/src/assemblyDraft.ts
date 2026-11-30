import type { AssemblyReceipt } from '@mes/shared-types'

export type Action = Exclude<AssemblyReceipt['kind'], 'inspect'>
export type Draft = {
  key: string
  action: Action
  quantity: string
  photos: File[]
  requirement?: number
  evidenceFor?: number
  photoId?: number
  note?: string
  attempted: boolean
}
export type DraftInput = Pick<Draft, 'quantity' | 'photos' | 'note'>
export type TaskDraft = {
  positions: Record<string, DraftInput>
  requirement?: number
  pending?: Draft
}

function openDrafts() {
  return new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open('mes-assembly', 1)
    request.onupgradeneeded = () => request.result.createObjectStore('drafts')
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

export async function accessDraft(key: string, value?: TaskDraft | null): Promise<TaskDraft | Draft | undefined> {
  const database = await openDrafts()
  try {
    return await new Promise((resolve, reject) => {
      const tx = database.transaction('drafts', value === undefined ? 'readonly' : 'readwrite')
      const store = tx.objectStore('drafts')
      const request = value === undefined ? store.get(key) : value === null ? store.delete(key) : store.put(value, key)
      tx.oncomplete = () => resolve(value === undefined ? request.result : undefined)
      tx.onabort = () => reject(tx.error)
    })
  } finally {
    database.close()
  }
}

export function submissionKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 15) | 64
  bytes[8] = (bytes[8]! & 63) | 128
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}

export async function compactPhoto(file: File) {
  if (file.size <= 4 * 1024 * 1024 && ['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) return file
  const image = await createImageBitmap(file)
  try {
    const scale = Math.min(1, 1920 / Math.max(image.width, image.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(image.width * scale)
    canvas.height = Math.round(image.height * scale)
    canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', .85))
    if (blob && blob.size <= 4 * 1024 * 1024) return new File([blob], 'capture.jpg', { type: blob.type })
    throw new Error('照片处理失败，请缩小后重新拍摄。')
  } finally {
    image.close()
  }
}
