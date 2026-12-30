import { useEffect, useState } from 'react'
import { Download, ExternalLink, FileText } from 'lucide-react'
import { fetchAttachmentContent } from '../api/attachment-content.ts'
import { demoClient } from '../api/demo-client.ts'
import type { AttachmentSummary } from '../types/incident.ts'

function Attachment({ incidentId, file }: { incidentId: string; file: AttachmentSummary }) {
  const token = demoClient.currentSession()?.accessToken ?? ''
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let objectUrl = ''
    fetchAttachmentContent(incidentId, { id: file.id }, token, controller.signal)
      .then(blob => {
        if (controller.signal.aborted) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : 'Không thể tải tệp.')
        }
      })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [incidentId, file.id, token, attempt])

  const isImage =
    file.content_type === 'image/png' ||
    file.content_type === 'image/jpeg' ||
    file.content_type === 'image/webp'
  return <div className="m-attachment">
    <div className="m-attachment-name"><FileText size={18} /><span>{file.original_name}</span></div>
    {url && isImage && <a href={url} target="_blank" rel="noopener noreferrer" aria-label={`Mở ảnh ${file.original_name}`}>
      <img src={url} alt={file.original_name} className="m-attachment-image" />
    </a>}
    {!url && !error && <p className="m-muted" role="status">Đang tải nội dung tệp…</p>}
    {error && <div><p className="m-error" role="alert">{error}</p>
      {!token.startsWith('mock-bearer-') && <button className="m-button secondary" onClick={() => { setUrl(''); setError(''); setAttempt(value => value + 1) }}>Thử lại</button>}
    </div>}
    {url && <div className="m-attachment-actions">
      <a className="m-button secondary" href={url} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} />{isImage ? 'Mở ảnh' : 'Mở PDF'}</a>
      <a className="m-button secondary" href={url} download={file.original_name}><Download size={16} />Tải xuống</a>
    </div>}
  </div>
}

export function AttachmentList({ incidentId, files }: { incidentId: string; files: AttachmentSummary[] }) {
  const token = demoClient.currentSession()?.accessToken ?? ''
  return <div className="m-attachments">{files.map(file => <Attachment key={`${incidentId}:${file.id}:${token}`} incidentId={incidentId} file={file} />)}</div>
}
