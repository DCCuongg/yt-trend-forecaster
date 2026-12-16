import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import FormField from '../../components/common/FormField'
import { Alert, EmptyState, LoadingBlock } from '../../components/common/Loading'
import Modal from '../../components/common/Modal'
import Pagination from '../../components/common/Pagination'
import StatTile from '../../components/common/StatTile'
import StatusBadge from '../../components/common/StatusBadge'
import { REPORT_STATUS } from '../../constants'
import { useFetchData } from '../../hooks/useFetchData'
import { getErrorMessage, reportsApi } from '../../services/api'
import { formatDateTime, formatNumber, formatPercent } from '../../utils/format'

const STATUS_COLORS = { READY: '#16a34a', DRAFT: '#64748b', ARCHIVED: '#2878d0' }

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
  const forecastCount = reports.reduce((total, report) => total + Number(report.item_count || 0), 0)
  const successCount = reports.reduce((total, report) => total + Number(report.success_count || 0), 0)
  const successRate = forecastCount ? (successCount / forecastCount) * 100 : 0
  const completionData = reports
    .filter((report) => Number(report.item_count) > 0)
    .slice(0, 7)
    .map((report) => ({
      id: report.id,
      title: report.title,
      shortTitle: report.title.length > 17 ? `${report.title.slice(0, 16)}…` : report.title,
      successful: Number(report.success_count || 0),
      remaining: Math.max(0, Number(report.item_count || 0) - Number(report.success_count || 0)),
    }))
  const statusData = Object.keys(REPORT_STATUS)
    .map((status) => ({ status, label: REPORT_STATUS[status].label, count: reports.filter((report) => report.status === status).length }))
    .filter((row) => row.count > 0)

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

      <div className="stat-grid report-stat-grid">
        <StatTile label="Tổng số báo cáo" value={formatNumber(data?.count ?? reports.length)} hint="Trong toàn bộ danh sách" />
        <StatTile label="Lượt dự báo thành công" value={formatNumber(successCount)} hint="Các báo cáo ở trang hiện tại" />
        <StatTile label="Lượt dự báo đã tạo" value={formatNumber(forecastCount)} hint="Các báo cáo ở trang hiện tại" />
        <StatTile
          label="Tỉ lệ thành công"
          value={formatPercent(successRate, { digits: 1 })}
          delta={forecastCount ? `${successCount}/${forecastCount} lượt` : 'Chưa có lượt chạy'}
          deltaTone={successRate >= 80 ? 'good' : successRate > 0 ? 'neutral' : 'critical'}
          hint="Tính trên trang hiện tại"
        />
      </div>

      {reports.length > 0 && (
        <div className="grid-2 report-visuals">
          <Card title="Tiến độ từng báo cáo" subtitle="Số lượt thành công và lượt chưa hoàn tất · tối đa 7 báo cáo">
            {completionData.length ? (
              <div className="report-progress-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={completionData} layout="vertical" margin={{ top: 4, right: 12, bottom: 4, left: 4 }}>
                    <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="shortTitle" width={120} axisLine={false} tickLine={false} />
                    <Tooltip
                      labelFormatter={(_, rows) => rows?.[0]?.payload?.title || ''}
                      formatter={(value, name) => [value, name === 'successful' ? 'Thành công' : 'Chưa thành công']}
                      contentStyle={{ background: 'var(--surface-1)', borderColor: 'var(--border)', borderRadius: 8 }}
                    />
                    <Bar dataKey="successful" name="Thành công" stackId="progress" fill="#16a34a" radius={[4, 0, 0, 4]} />
                    <Bar dataKey="remaining" name="Chưa hoàn tất" stackId="progress" fill="#cbd5e1" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <p className="muted report-chart-empty">Các báo cáo hiện tại chưa có lượt dự báo.</p>
            )}
            <div className="report-chart-legend">
              <span><i className="legend-square legend-success" /> Thành công</span>
              <span><i className="legend-square legend-pending" /> Chưa thành công</span>
            </div>
          </Card>

          <Card title="Trạng thái báo cáo" subtitle="Phân bố trên trang hiện tại">
            <div className="report-status-visual">
              <div className="report-status-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={statusData} dataKey="count" nameKey="label" innerRadius="58%" outerRadius="82%" paddingAngle={3} stroke="none">
                      {statusData.map((entry) => <Cell key={entry.status} fill={STATUS_COLORS[entry.status] || '#94a3b8'} />)}
                    </Pie>
                    <Tooltip formatter={(value, name) => [value, name]} contentStyle={{ background: 'var(--surface-1)', borderColor: 'var(--border)', borderRadius: 8 }} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="report-status-center"><strong>{formatNumber(reports.length)}</strong><span>báo cáo</span></div>
              </div>
              <div className="report-status-legend">
                {statusData.map((entry) => (
                  <div key={entry.status}>
                    <span><i className="legend-square" style={{ background: STATUS_COLORS[entry.status] }} />{entry.label}</span>
                    <strong>{formatNumber(entry.count)}</strong>
                  </div>
                ))}
              </div>
            </div>
          </Card>
        </div>
      )}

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
