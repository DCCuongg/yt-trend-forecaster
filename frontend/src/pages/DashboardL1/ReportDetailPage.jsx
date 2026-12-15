import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { Alert, EmptyState, LoadingBlock } from '../../components/common/Loading'
import StatusBadge from '../../components/common/StatusBadge'
import { ITEM_STATUS, REPORT_STATUS, modelInfo } from '../../constants'
import { useAuth } from '../../hooks/useAuth'
import { useFetchData } from '../../hooks/useFetchData'
import { useForecastPolling } from '../../hooks/useForecastPolling'
import { getErrorMessage, reportsApi } from '../../services/api'
import { formatDate, formatDateTime, formatNumber, formatPercent } from '../../utils/format'
import ForecastPanel from './ForecastPanel'
import NewForecastForm from './NewForecastForm'

const ACTIVE = new Set(['PENDING', 'PROCESSING'])

export default function ReportDetailPage() {
  const { reportId } = useParams()
  const { refreshProfile } = useAuth()
  const { data: report, loading, error, reload } = useFetchData(() => reportsApi.get(reportId), [reportId])
  const [selectedId, setSelectedId] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')

  const onFinished = useCallback(
    async (itemId, st) => {
      await reload()
      refreshProfile().catch(() => {})
      if (st.status !== 'FAILED') setSelectedId(itemId)
    },
    [reload, refreshProfile],
  )
  const { job, start, clear } = useForecastPolling({ onFinished })

  const items = report?.research_items || []
  const successItems = items.filter((i) => i.status === 'SUCCESS')
  const selected = items.find((i) => i.id === selectedId) || successItems[0]

  // Khi mở lại trang mà vẫn còn lệnh đang chạy: tự theo dõi tiếp.
  const pendingItem = items.find((i) => ACTIVE.has(i.status))
  useEffect(() => {
    if (pendingItem && !job) start(pendingItem.id, 0)
  }, [pendingItem, job, start])

  const onSubmit = async (payload) => {
    setSubmitting(true)
    setSubmitError('')
    try {
      const res = await reportsApi.createResearch(payload)
      if (res.httpStatus === 202) {
        start(res.data.id, res.pollIntervalMs)
        await reload()
      } else {
        await reload()
        setSelectedId(res.data.id)
      }
      refreshProfile().catch(() => {})
    } catch (err) {
      const data = err.response?.data
      if (err.response?.status === 500 && data?.item) {
        setSubmitError(`Dự báo thất bại: ${data.error || data.detail}`)
        reload()
      } else {
        setSubmitError(getErrorMessage(err))
      }
    } finally {
      setSubmitting(false)
    }
  }

  const onDeleteItem = async (item) => {
    if (!window.confirm(`Xóa kết quả dự báo "${item.topic_name}"?`)) return
    try {
      await reportsApi.removeResearch(item.id)
      if (selectedId === item.id) setSelectedId(null)
      if (job?.itemId === item.id) clear()
      reload()
    } catch (err) {
      setSubmitError(getErrorMessage(err))
    }
  }

  if (loading && !report) return <LoadingBlock />
  if (error && !report) {
    return (
      <EmptyState
        title="Không mở được báo cáo"
        description={error}
        action={<Link to="/reports" className="btn btn-secondary btn-md">← Về danh sách</Link>}
      />
    )
  }
  if (!report) return null

  const jobActive = job && ACTIVE.has(job.status)

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <Link to="/reports" className="back-link">← Tất cả báo cáo</Link>
          <h1>{report.title}</h1>
          {report.description && <p className="muted">{report.description}</p>}
        </div>
        <StatusBadge map={REPORT_STATUS} value={report.status} />
      </div>

      <div className="grid-sidebar">
        <Card title="Chạy dự báo mới" subtitle="LightGBM, N-BEATSx và TFT chạy độc lập để so sánh">
          {submitError && <Alert tone="critical" onClose={() => setSubmitError('')}>{submitError}</Alert>}
          {job && (
            <JobProgress job={job} onDismiss={clear} />
          )}
          <NewForecastForm reportId={reportId} onSubmit={onSubmit} submitting={submitting} disabled={jobActive} />
        </Card>

        <Card title="Các lần dự báo" subtitle={`${successItems.length}/${items.length} thành công`} padded={false}>
          {items.length === 0 ? (
            <EmptyState title="Chưa có lần dự báo nào" description="Chọn chủ đề ở khung bên cạnh để bắt đầu." />
          ) : (
            <DataTable
              caption="Các lần dự báo trong báo cáo"
              rows={items}
              activeKey={selected?.id}
              onRowClick={(r) => r.status === 'SUCCESS' && setSelectedId(r.id)}
              columns={[
                {
                  key: 'topic_name',
                  header: 'Chủ đề',
                  render: (r) => (
                    <div>
                      <strong>{r.topic_name}</strong>
                      <div className="muted small">
                        {modelInfo(r.model_type)?.short || r.model_type} · {formatDate(r.target_date)} · {r.horizon_days} ngày
                      </div>
                    </div>
                  ),
                },
                {
                  key: 'status',
                  header: 'Trạng thái',
                  render: (r) => (
                    <div>
                      <StatusBadge map={ITEM_STATUS} value={r.status} />
                      {r.status === 'FAILED' && r.error_message && (
                        <div className="muted small clamp-2" title={r.error_message}>{r.error_message}</div>
                      )}
                    </div>
                  ),
                },
                {
                  key: 'avg',
                  header: 'TB/ngày',
                  align: 'right',
                  render: (r) => formatNumber(r.summary_metrics?.average_daily_views, { compact: true }),
                },
                {
                  key: 'growth',
                  header: 'Tăng trưởng',
                  align: 'right',
                  render: (r) => formatPercent(r.summary_metrics?.growth_rate, { signed: true }),
                },
                {
                  key: 'created_at',
                  header: 'Lúc chạy',
                  render: (r) => <span className="small">{formatDateTime(r.created_at)}</span>,
                },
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
                        onDeleteItem(r)
                      }}
                      aria-label={`Xóa dự báo ${r.topic_name}`}
                    >
                      Xóa
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </Card>
      </div>

      {selected ? (
        <ForecastPanel key={selected.id} item={selected} />
      ) : (
        items.length > 0 && <EmptyState title="Chưa có kết quả thành công để hiển thị biểu đồ" />
      )}
    </div>
  )
}

function JobProgress({ job, onDismiss }) {
  const terminal = !ACTIVE.has(job.status)
  const tone =
    job.status === 'FAILED' || job.status === 'POLL_ERROR'
      ? 'critical'
      : job.status === 'STALLED'
        ? 'warning'
        : terminal
          ? 'good'
          : 'info'
  const title = {
    PENDING: 'Đang chờ trong hàng đợi…',
    PROCESSING: 'Model đang chạy…',
    COMPLETED: 'Dự báo hoàn tất',
    SUCCESS: 'Dự báo hoàn tất',
    FAILED: 'Dự báo thất bại (đã hoàn trả quota)',
    STALLED: 'Tác vụ chưa được xử lý',
    POLL_ERROR: 'Không đọc được trạng thái tác vụ',
  }[job.status]
  return (
    <Alert tone={tone} title={title} onClose={terminal ? onDismiss : undefined}>
      {!terminal && (
        <div
          className="progress"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={job.progress || 0}
          aria-label="Tiến độ dự báo"
        >
          <div className="progress-bar" style={{ width: `${job.progress || 5}%` }} />
        </div>
      )}
      {(job.error_message || job.stage_message) && (
        <div className="small">{job.error_message || job.stage_message}</div>
      )}
    </Alert>
  )
}
