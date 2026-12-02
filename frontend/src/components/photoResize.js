// Shrinks a photo in the browser before upload (rule 8): ≈10 KB list thumbnail (320 px)
// and ≈60 KB detail photo (960 px). WebP when the browser can make it, otherwise JPEG.
// `crop` = { x, y } in 0..1: where the square sits inside the photo (cashier "Check the photo").
import { API_URL, ApiError, tokenStore } from '../api/client'

export const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const isPhoto = (file) => PHOTO_TYPES.includes(file.type) || /\.(jpe?g|png|webp|heic)$/i.test(file.name)

export function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('not a photo'))
    img.src = src
  })
}

const toBlob = (canvas, type, q) => new Promise((resolve) => canvas.toBlob(resolve, type, q))

async function encode(img, side, target, crop) {
  const w = img.naturalWidth
  const h = img.naturalHeight
  let sx = 0, sy = 0, sw = w, sh = h
  if (crop) {                                   // square crop
    const s = Math.min(w, h)
    sx = (w - s) * crop.x; sy = (h - s) * crop.y; sw = sh = s
  }
  const scale = Math.min(1, side / Math.max(sw, sh))
  const c = document.createElement('canvas')
  c.width = Math.max(1, Math.round(sw * scale)); c.height = Math.max(1, Math.round(sh * scale))
  const ctx = c.getContext('2d')
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height)
  ctx.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height)
  let type = 'image/webp'
  let q = 0.8
  let blob = await toBlob(c, type, q)
  if (!blob || blob.type !== 'image/webp') { type = 'image/jpeg'; blob = await toBlob(c, type, q) }
  while (blob && blob.size > target && q > 0.35) { q -= 0.1; blob = await toBlob(c, type, q) }
  return blob
}

export async function shrinkPhoto(file, crop) {
  const url = URL.createObjectURL(file)
  try {
    const img = await loadImage(url)
    const detail = await encode(img, 960, 60_000, crop)
    const thumb = await encode(img, 320, 10_000, crop)
    return { detail, thumb, from: file.size, to: detail.size + thumb.size }
  } finally { URL.revokeObjectURL(url) }
}

export const mb = (bytes) => (bytes >= 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1000))} KB`)

// Upload with progress (fetch cannot report upload progress). Returns { promise, cancel }.
export function uploadPhoto(itemId, { detail, thumb }, onProgress) {
  const xhr = new XMLHttpRequest()
  const promise = new Promise((resolve, reject) => {
    const ext = detail.type === 'image/webp' ? 'webp' : 'jpg'
    const fd = new FormData()
    fd.append('photo', detail, `photo.${ext}`)
    fd.append('thumbnail', thumb, `thumb.${ext}`)
    xhr.open('POST', `${API_URL}/api/menu-items/${itemId}/photo`)
    const t = tokenStore.get()
    if (t) xhr.setRequestHeader('Authorization', `Bearer ${t}`)
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded, e.total) }
    xhr.onload = () => {
      let body = null
      try { body = JSON.parse(xhr.responseText) } catch { /* empty */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body)
      else reject(new ApiError(xhr.status, body))
    }
    xhr.onerror = () => reject(new ApiError(0, { message: 'No connection. Check the internet and try again.' }))
    xhr.onabort = () => reject(new ApiError(0, { error: 'CANCELLED', message: 'Upload cancelled.' }))
    xhr.send(fd)
  })
  return { promise, cancel: () => xhr.abort() }
}
