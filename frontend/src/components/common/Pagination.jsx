import Button from './Button'

/** Phân trang cho DRF PageNumberPagination (PAGE_SIZE = 20). */
export default function Pagination({ page, count, pageSize = 20, onChange }) {
  const totalPages = Math.max(1, Math.ceil((count || 0) / pageSize))
  if (totalPages <= 1) return null
  return (
    <nav className="pagination" aria-label="Phân trang">
      <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        ← Trước
      </Button>
      <span className="muted">
        Trang {page}/{totalPages}
      </span>
      <Button variant="ghost" size="sm" disabled={page >= totalPages} onClick={() => onChange(page + 1)}>
        Sau →
      </Button>
    </nav>
  )
}
