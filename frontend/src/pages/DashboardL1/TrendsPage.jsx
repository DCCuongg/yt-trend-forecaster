import { useMemo, useState } from 'react'
import Sparkline from '../../components/charts/Sparkline'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { Alert, LoadingBlock } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import TrendBadge from '../../components/common/TrendBadge'
import { useFetchData } from '../../hooks/useFetchData'
import { reportsApi } from '../../services/api'
import { formatDate, formatNumber, formatPercent } from '../../utils/format'

const TYPES = [
  { value: '', label: 'Tất cả' },
  { value: 'CATEGORY', label: 'Danh mục' },
  { value: 'TAG', label: 'Từ khóa' },
]

/** Chủ đề nóng: xếp hạng tăng trưởng tuần, nhãn xu hướng, đợt bùng nổ và dự kiến bùng nổ kế tiếp (notebook 08). */
export default function TrendsPage() {
  const [topicType, setTopicType] = useState('')
  const { data, loading, error } = useFetchData(() => reportsApi.topicTrends(), [])

  const rows = useMemo(
    () => (data?.results || []).filter((r) => !topicType || r.topic_type === topicType),
    [data, topicType],
  )
  const ranked = useMemo(
    () =>
      rows
        .filter((r) => r.growth_7d_pct != null && r.label !== 'INACTIVE')
        .sort((a, b) => (a.label === 'BURST') === (b.label === 'BURST') ? b.growth_7d_pct - a.growth_7d_pct : a.label === 'BURST' ? -1 : 1),
    [rows],
  )
  const upcoming = useMemo(
    () => rows.filter((r) => r.next_burst).sort((a, b) => a.next_burst.expected_date.localeCompare(b.next_burst.expected_date)),
    [rows],
  )
  const count = (labels) => rows.filter((r) => labels.includes(r.label)).length

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Xu hướng nóng</h1>
          <p className="muted">
            Chủ đề đang tăng nhanh, đang bùng nổ hoặc hạ nhiệt, tính từ dữ liệu Gold đến {formatDate(data?.as_of)}.
          </p>
        </div>
        <div className="segmented" role="group" aria-label="Loại chủ đề">
          {TYPES.map((t) => (
            <button key={t.value} type="button" aria-pressed={topicType === t.value} onClick={() => setTopicType(t.value)}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {error && <Alert tone="critical">{error}</Alert>}
      {loading && !data ? (
        <LoadingBlock label="Đang tính tín hiệu xu hướng (lần đầu mất vài giây)…" />
      ) : (
        <>
          <div className="stat-grid">
            <StatTile label="Đang bùng nổ" value={formatNumber(count(['BURST']))} hint="Có đợt bùng nổ trong 7 ngày cuối" />
            <StatTile label="Đang nóng / tăng" value={`${count(['HOT'])} / ${count(['RISING'])}`} hint="Tăng ≥ 20% / 5–20% so với 4 tuần trước" />
            <StatTile label="Hạ nhiệt / giảm mạnh" value={`${count(['COOLING'])} / ${count(['FALLING'])}`} hint="Giảm 5–20% / > 20%" />
            <StatTile label="Dự kiến bùng nổ" value={formatNumber(upcoming.length)} hint="Chủ đề có nhịp bùng nổ đều" />
          </div>

          <Card
            title="Xếp hạng tăng trưởng tuần"
            subtitle="Lượt xem trung bình 7 ngày cuối so với 28 ngày liền trước. Chủ đề đang bùng nổ được đưa lên đầu."
            padded={false}
          >
            <DataTable
              caption="Xếp hạng tăng trưởng tuần"
              rows={ranked}
              rowKey={(r) => `${r.topic_type}:${r.topic_name}`}
              emptyText="Không có chủ đề đủ dữ liệu."
              columns={[
                { key: 'rank', header: '#', align: 'right', render: (r) => ranked.indexOf(r) + 1 },
                {
                  key: 'topic_name',
                  header: 'Chủ đề',
                  render: (r) => (
                    <>
                      <strong>{r.topic_name}</strong> <span className="tag">{r.topic_type}</span>
                    </>
                  ),
                },
                { key: 'label', header: 'Xu hướng', render: (r) => <TrendBadge label={r.label} text={r.label_text} /> },
                {
                  key: 'growth',
                  header: 'Tăng trưởng tuần',
                  align: 'right',
                  render: (r) => formatPercent(r.growth_7d_pct, { signed: true }),
                },
                { key: 'avg7', header: 'TB 7 ngày', align: 'right', render: (r) => formatNumber(r.avg_views_7d, { compact: true }) },
                {
                  key: 'spark',
                  header: '28 ngày',
                  render: (r) => <Sparkline values={r.sparkline} label={`Lượt xem 28 ngày của ${r.topic_name}`} />,
                },
                {
                  key: 'burst',
                  header: 'Bùng nổ gần nhất',
                  render: (r) =>
                    r.last_burst ? (
                      <span className="small">
                        {formatDate(r.last_burst.start)} · +{formatNumber(r.last_burst.jump_pct)}%
                      </span>
                    ) : (
                      <span className="muted small">—</span>
                    ),
                },
              ]}
            />
          </Card>

          <Card
            title="Dự kiến bùng nổ tiếp theo"
            subtitle="Chỉ với chủ đề có ≥ 4 đợt bùng nổ cách nhau khá đều (CV < 0.5). Ước lượng = đợt gần nhất + khoảng cách trung vị."
            padded={false}
          >
            <DataTable
              caption="Dự kiến bùng nổ tiếp theo"
              rows={upcoming}
              rowKey={(r) => `${r.topic_type}:${r.topic_name}`}
              emptyText="Không có chủ đề nào có nhịp bùng nổ đủ đều."
              columns={[
                { key: 'topic_name', header: 'Chủ đề', render: (r) => <strong>{r.topic_name}</strong> },
                { key: 'expected', header: 'Ngày dự kiến', render: (r) => <strong>{formatDate(r.next_burst.expected_date)}</strong> },
                {
                  key: 'window',
                  header: 'Khoảng khả dĩ',
                  render: (r) => `${formatDate(r.next_burst.window_start)} → ${formatDate(r.next_burst.window_end)}`,
                },
                { key: 'gap', header: 'Nhịp (ngày)', align: 'right', render: (r) => formatNumber(r.next_burst.gap_median_days) },
                { key: 'cv', header: 'CV', align: 'right', render: (r) => r.next_burst.gap_cv.toFixed(2) },
                { key: 'count', header: 'Số đợt', align: 'right', render: (r) => formatNumber(r.bursts_count) },
                { key: 'last', header: 'Đợt gần nhất', render: (r) => formatDate(r.last_burst?.start) },
              ]}
            />
          </Card>

          {data && (
            <p className="muted small">
              Phương pháp (notebook 08): đợt bùng nổ là ngày có phần dư STL vượt 3,5 độ lệch chuẩn bền và cao hơn mức kỳ
              vọng ≥ 20%. Chỉ dùng dữ liệu từ {formatDate(data.analysis_start)}: ngày {formatDate(data.break_date)} nguồn
              dữ liệu đổi cách thu thập (số video trending tăng gấp đôi, lượt xem giảm 5 lần) nên dữ liệu trước đó không so
              được. Phần lớn chủ đề bùng nổ không đều, nên ngày dự kiến chỉ là ước lượng theo nhịp lịch sử.
            </p>
          )}
        </>
      )}
    </div>
  )
}
