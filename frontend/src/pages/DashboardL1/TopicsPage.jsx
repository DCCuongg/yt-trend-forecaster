import { useMemo, useState } from 'react'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { Alert, LoadingBlock } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import TrendBadge from '../../components/common/TrendBadge'
import { useDashboardFilter } from '../../hooks/useAuth'
import { useDebounce } from '../../hooks/useDebounce'
import { useFetchData } from '../../hooks/useFetchData'
import { reportsApi } from '../../services/api'
import { formatDate, formatNumber, formatPercent } from '../../utils/format'

const SORTS = {
  latest_views: { label: 'Lượt xem gần nhất', fn: (a, b) => b.latest_views - a.latest_views },
  avg_daily_views: { label: 'Lượt xem TB/ngày', fn: (a, b) => b.avg_daily_views - a.avg_daily_views },
  total_days: { label: 'Số ngày có dữ liệu', fn: (a, b) => b.total_days - a.total_days },
  topic_name: { label: 'Tên A→Z', fn: (a, b) => a.topic_name.localeCompare(b.topic_name) },
}

/** Danh mục chủ đề Gold (CATEGORY & TAG) lấy từ In-Memory Parquet Index của Backend. */
export default function TopicsPage() {
  const { topicType, setTopicType } = useDashboardFilter()
  const [search, setSearch] = useState('')
  const [sortKey, setSortKey] = useState('latest_views')
  const debouncedSearch = useDebounce(search, 250)

  const { data, loading, error } = useFetchData(
    () => reportsApi.listTopics({ topic_type: topicType || undefined, search: debouncedSearch || undefined }),
    [topicType, debouncedSearch],
  )

  // Nhãn xu hướng tải riêng: bảng vẫn hiện ngay, cột xu hướng điền vào khi có.
  const { data: trends } = useFetchData(() => reportsApi.topicTrends(), [])
  const trendOf = useMemo(
    () => Object.fromEntries((trends?.results || []).map((t) => [`${t.topic_type}:${t.topic_name}`, t])),
    [trends],
  )

  const topics = useMemo(() => [...(data?.results || [])].sort(SORTS[sortKey].fn), [data, sortKey])
  const latestDate = topics.reduce((m, t) => (t.max_date && t.max_date > m ? t.max_date : m), '')

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Danh mục chủ đề</h1>
          <p className="muted">
            Dữ liệu Gold trên Hugging Face: lượt xem theo ngày của từng danh mục (CATEGORY) và từ khóa (TAG).
          </p>
        </div>
      </div>

      <div className="stat-grid">
        <StatTile label="Số chủ đề hiển thị" value={formatNumber(topics.length)} />
        <StatTile label="Ngày dữ liệu mới nhất" value={formatDate(latestDate)} />
        <StatTile
          label="CATEGORY / TAG"
          value={`${topics.filter((t) => t.topic_type === 'CATEGORY').length} / ${topics.filter((t) => t.topic_type === 'TAG').length}`}
        />
      </div>

      <div className="filter-bar" role="search">
        <input
          className="input"
          type="search"
          placeholder="Tìm chủ đề (vd: roblox, music)…"
          aria-label="Tìm chủ đề"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select className="input" aria-label="Loại chủ đề" value={topicType} onChange={(e) => setTopicType(e.target.value)}>
          <option value="">Tất cả loại</option>
          <option value="CATEGORY">CATEGORY</option>
          <option value="TAG">TAG</option>
        </select>
        <select className="input" aria-label="Sắp xếp" value={sortKey} onChange={(e) => setSortKey(e.target.value)}>
          {Object.entries(SORTS).map(([k, s]) => (
            <option key={k} value={k}>
              Sắp xếp: {s.label}
            </option>
          ))}
        </select>
      </div>

      {error && <Alert tone="critical">{error}</Alert>}
      <Card padded={false}>
        {loading && !data ? (
          <LoadingBlock label="Đang tải danh mục chủ đề…" />
        ) : (
          <DataTable
            caption="Danh mục chủ đề"
            rows={topics}
            rowKey={(r) => `${r.topic_type}:${r.topic_name}`}
            emptyText="Không có chủ đề khớp bộ lọc."
            columns={[
              { key: 'topic_name', header: 'Chủ đề', render: (r) => <strong>{r.topic_name}</strong> },
              { key: 'topic_type', header: 'Loại', render: (r) => <span className="tag">{r.topic_type}</span> },
              {
                key: 'trend',
                header: 'Xu hướng tuần',
                render: (r) => {
                  const t = trendOf[`${r.topic_type}:${r.topic_name}`]
                  return t ? <TrendBadge label={t.label} text={t.label_text} /> : <span className="muted small">…</span>
                },
              },
              { key: 'range', header: 'Khoảng thời gian', render: (r) => `${formatDate(r.min_date)} → ${formatDate(r.max_date)}` },
              { key: 'total_days', header: 'Số ngày', align: 'right', render: (r) => formatNumber(r.total_days) },
              { key: 'latest_views', header: 'Lượt xem gần nhất', align: 'right', render: (r) => formatNumber(r.latest_views, { compact: true }) },
              { key: 'avg_daily_views', header: 'TB/ngày', align: 'right', render: (r) => formatNumber(r.avg_daily_views, { compact: true }) },
              { key: 'avg_engagement_rate', header: 'Tương tác TB', align: 'right', render: (r) => formatPercent(r.avg_engagement_rate * 100, { digits: 2 }) },
            ]}
          />
        )}
      </Card>
    </div>
  )
}
