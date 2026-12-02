// A real, scannable QR code in the board's QR slot (class qs-qr; the board draws a placeholder).
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'

export default function QrImage({ value, size = 160, alt = 'QR code' }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    QRCode.toDataURL(value, { width: size * 2, margin: 1, errorCorrectionLevel: 'M' }).then(setSrc).catch(() => setSrc(null))
  }, [value, size])
  return src ? <img className="qs-qr mx-auto" src={src} width={size} height={size} alt={alt} />
    : <span className="qs-qr mx-auto d-block" style={{ width: size, height: size, background: '#fff' }} />
}
