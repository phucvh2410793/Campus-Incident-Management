import type { HistoryItem } from '../types/incident.ts'
import { decodeHtmlEntities } from './ui-helpers.ts'

export function HistoryDetails({ entry }: { entry: HistoryItem }) {
  const details = entry.details || {}
  const lines = ['text', 'body', 'reason', 'resolution'].flatMap((key) =>
    typeof details[key] === 'string' && details[key]
      ? [decodeHtmlEntities(details[key] as string)]
      : []
  )
  return (
    <>
      {entry.visibility === 'internal' && <small>Ghi chú nội bộ</small>}
      {lines.map((line, index) => (
        <p key={index} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
          {line}
        </p>
      ))}
    </>
  )
}
