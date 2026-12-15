import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import FormField from '../../components/common/FormField'
import { Alert, EmptyState, LoadingBlock } from '../../components/common/Loading'
import Modal from '../../components/common/Modal'
import Pagination from '../../components/common/Pagination'
import StatusBadge from '../../components/common/StatusBadge'
import { REPORT_STATUS } from '../../constants'
import { useFetchData } from '../../hooks/useFetchData'
import { getErrorMessage, reportsApi } from '../../services/api'
import { formatDateTime } from '../../utils/format'

export default function ReportsPage() {
  const navigate = useNavigate()
  const [page, setPage] = useState(1)
  const { data, loading, error, reload } = useFetchData(() => reportsApi.list(page), [page])
  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({ title: '', description: '' })
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')
  const [actionError, setActionError] = useState('')

  const reports = data?.results || []

  const onCreate = async (e) => {
    e.preventDefault()
    setCreating(true)
    setCreateError('')
    try {
      const report = await reportsApi.create({ title: form.title.trim(), description: form.description.trim() })
      setCreateOpen(false)
      setForm({ title: '', description: '' })
      navigate(`/reports/${report.id}`)
    } catch (err) {
      setCreateError(getErrorMessage(err))
    } finally {
      setCreating(false)
    }
  }

  const onDelete = async (report) => {
    if (!window.confirm(`Xóa báo cáo "${report.title}" cùng toàn bộ kết quả dự báo bên trong?`)) return
    setActionError('')
    try {
      await reportsApi.remove(report.id)
      if (reports.length === 1 && page > 1) setPage(page - 1)
      else reload()
    } catch (err) {
      setActionError(getErrorMessage(err))
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Báo cáo dự báo</h1>
          <p className="muted">Mỗi báo cáo gom nhiều lần chạy dự báo 14 ngày cho các chủ đề bạn quan tâm.</p>
        </div>
        <Button onClick={() => setCreateOpen(true)}>+ Báo cáo mới</Button>
      </div>

      {error && <Alert tone="critical">{error}</Alert>}
      {actionError && <Alert tone="critical" onClose={() => setActionError('')}>{actionError}</Alert>}

      <Card padded={false}>
        {loading && !data ? (
          <LoadingBlock />
        ) : reports.length === 0 ? (
          <EmptyState
            title="Chưa có báo cáo nào"
            description="Tạo báo cáo đầu tiên, sau đó thêm các chủ đề cần dự báo."
            action={<Button onClick={() => setCreateOpen(true)}>Tạo báo cáo</Button>}
          />
        ) : (
          <DataTable
            caption="Danh sách báo cáo"
            rows={reports}
            onRowClick={(r) => navigate(`/reports/${r.id}`)}
            columns={[
              {
                key: 'title',
                header: 'Tên báo cáo',
                render: (r) => (
                  <div>
                    <Link to={`/reports/${r.id}`} onClick={(e) => e.stopPropagation()} className="strong-link">
                      {r.title}
                    </Link>
                    {r.description && <div className="muted small clamp-1">{r.description}</div>}
                  </div>
                ),
              },
              { key: 'status', header: 'Trạng thái', render: (r) => <StatusBadge map={REPORT_STATUS} value={r.status} /> },
              {
                key: 'items',
                header: 'Dự báo thành công',
                align: 'right',
                render: (r) => `${r.success_count}/${r.item_count}`,
              },
              { key: 'created_at', header: 'Ngày tạo', render: (r) => formatDateTime(r.created_at) },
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
                      onDelete(r)
                    }}
                    aria-label={`Xóa báo cáo ${r.title}`}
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

      <Modal
        open={createOpen}
        title="Tạo báo cáo mới"
        onClose={() => setCreateOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Hủy
            </Button>
            <Button type="submit" form="create-report-form" loading={creating} disabled={!form.title.trim()}>
              Tạo báo cáo
            </Button>
          </>
        }
      >
        {createError && <Alert tone="critical">{createError}</Alert>}
        <form id="create-report-form" className="form" onSubmit={onCreate}>
          <FormField id="report-title" label="Tên báo cáo">
            <input
              id="report-title"
              className="input"
              maxLength={255}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="VD: Xu hướng Gaming cuối năm 2026"
              required
            />
          </FormField>
          <FormField id="report-desc" label="Mô tả (không bắt buộc)">
            <textarea
              id="report-desc"
              className="input"
              rows={3}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
            />
          </FormField>
        </form>
      </Modal>
    </div>
  )
}
