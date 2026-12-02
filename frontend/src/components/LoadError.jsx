// A page whose link is wrong or whose request failed says so instead of staying blank (QA #15).
// Same look as the board's "This split link has expired" state; the text is the server's message.
import { Tile } from './lib'

export function LinkError({ error }) {
  return (
    <div className="text-center d-flex flex-column align-items-center gap-2 py-5"><Tile icon="exclamation-circle" tone="gray" size="xl" />
      <h1 className="fs-4 mt-2">{error.message}</h1></div>
  )
}

// A bad id in the URL (e.g. /members/abc) answers 400; for the person it is the same as a missing one (#54)
export const idError = (error, notFound) => (error && (error.status === 400 || error.status === 404)
  ? { ...error, message: notFound } : error)
