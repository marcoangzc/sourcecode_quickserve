// A dish photo in the board's photo box; without a photo, the category icon (tile, tea tone).
// While the photo loads the box shows the category icon ("Photos still loading"), then it fades in.
import { useState } from 'react'
import { I, Tile } from './lib'
import { dishIcon } from './format'

export default function DishPhoto({ src, category, name, cls = 'qs-ph', size }) {
  const [ok, setOk] = useState(false)
  const icon = dishIcon(category, name)
  if (!src) return <Tile icon={icon} tone="tea" size={size} />
  return (
    <span className={`${cls}${ok ? '' : ' loading'}`} style={{ position: 'relative' }} aria-label={ok ? undefined : 'Photo loading'}>
      {!ok && <I n={icon} />}
      <img src={src} alt={`Photo of ${name}`} loading="lazy" decoding="async" className={`qs-img${ok ? ' ok' : ''}`}
        style={{ position: 'absolute', inset: 0 }} onLoad={() => setOk(true)} />
    </span>
  )
}
