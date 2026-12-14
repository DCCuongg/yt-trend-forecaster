import { useState } from 'react'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { Alert, EmptyState, LoadingBlock } from '../../components/common/Loading'
import Pagination from '../../components/common/Pagination'
import { useFetchData } from '../../hooks/useFetchData'
import { advisorApi, getErrorMessage } from '../../services/api'
import { formatDateTime, formatDuration, formatNumber } from '../../utils/format'

export default function AuditHistoryTab({ onOpen }) {
  const [page, setPage] = useState(1)
  const { data, loading, error, reload } = useFetchData(() => advisorApi.listHistory(page), [page])
  const [actionError, setActionError] = useState('')
  const rows = data?.results || []

  const open = async (row) => {
    try {
      onOpen(await advisorApi.getHistory(row.id))
    } catch (err) {
      setActionError(getErrorMessage(err))
    }
  }

  const remove = async (row) => {
    if (!window.confirm(`Xóa lần phân tích kênh "${row.channel_title || row.channel_url}"?`)) return
    try {
      await advisorApi.removeHistory(row.id)
      reload()
    } catch (err) {
      setActionError(getErrorMessage(err))
    }
  }

  return (
    <div className="stack">
      {error && <Alert tone="critical">{error}</Alert>}
      {actionError && <Alert tone="critical" onClose={() => setActionError('')}>{actionError}</Alert>}
      <Card padded={false}>
        {loading && !data ? (
          <LoadingBlock />
        ) : rows.length === 0 ? (
          <EmptyState title="Chưa có lịch sử phân tích kênh" />
        ) : (
          <DataTable
            caption="Lịch sử phân tích kênh"
            rows={rows}
            onRowClick={open}
            columns={[
              {
                key: 'channel',
                header: 'Kênh',
                render: (r) => (
                  <div>
                    <strong>{r.channel_title || r.channel_id || '—'}</strong>
                    <div className="muted small">{r.channel_url}</div>
                  </div>
                ),
              },
              { key: 'subs', header: 'Người đăng ký', align: 'right', render: (r) => formatNumber(r.subscriber_count, { compact: true }) },
              { key: 'data_source', header: 'Nguồn', render: (r) => <span className="tag">{r.data_source}</span> },
              { key: 'dur', header: 'Thời gian', align: 'right', render: (r) => formatDuration(r.execution_duration_ms) },
              { key: 'created_at', header: 'Lúc phân tích', render: (r) => formatDateTime(r.created_at) },
              {
                key: 'actions',
                header: <span className="sr-only">Thao tác</span>,
                align: 'right',
                render: (r) => (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={(e) => {
                      e.stopPropagation()
                      remove(r)
                    }}
                  >
                    Xóa
                  </Button>
                ),
              },
            ]}
          />
        )}
      </Card>
      <Pagination page={page} count={data?.count} onChange={setPage} />
    </div>
  )
}
