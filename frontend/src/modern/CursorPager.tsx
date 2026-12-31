export const INCIDENT_PAGE_SIZE = 20

export function CursorPager({ page, hasNext, onPrevious, onNext }: {
  page: number
  hasNext: boolean
  onPrevious: () => void
  onNext: () => void
}) {
  if (page === 1 && !hasNext) return null

  return (
    <nav className="m-cursor-pager" aria-label="Phân trang">
      <button type="button" className="m-button secondary" disabled={page === 1} onClick={onPrevious}>
        Trang trước
      </button>
      <span aria-live="polite">Trang {page}</span>
      <button type="button" className="m-button secondary" disabled={!hasNext} onClick={onNext}>
        Trang sau
      </button>
    </nav>
  )
}
