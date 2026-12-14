import NicheScoreChart from '../../components/charts/NicheScoreChart'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { EmptyState } from '../../components/common/Loading'
import StatusBadge from '../../components/common/StatusBadge'
import { TREND_DIRECTION } from '../../constants'
import { formatDate, formatNumber, formatPercent } from '../../utils/format'

export default function NicheResults({ items }) {
  if (!items?.length) {
    return <EmptyState title="Không có ngách phù hợp" description="Thử thêm từ khóa cụ thể hơn." />
  }
  return (
    <Card title="Ngách chủ đề gợi ý" subtitle="Xếp theo điểm phù hợp; đà tăng = TB 7 ngày gần nhất so với TB 30 ngày">
      <div className="stack">
        <NicheScoreChart items={items} />
        <DataTable
          caption="Chi tiết ngách gợi ý"
          rows={items}
          rowKey={(r) => `${r.topic_type}:${r.topic_name}`}
          columns={[
            { key: 'topic_name', header: 'Chủ đề', render: (r) => <strong>{r.topic_name}</strong> },
            { key: 'topic_type', header: 'Loại', render: (r) => <span className="tag">{r.topic_type}</span> },
            { key: 'trend', header: 'Xu hướng', render: (r) => <StatusBadge map={TREND_DIRECTION} value={r.trend_direction} /> },
            { key: 'momentum_pct', header: 'Đà tăng', align: 'right', render: (r) => formatPercent(r.momentum_pct, { signed: true }) },
            { key: 'recent', header: 'TB 7 ngày', align: 'right', render: (r) => formatNumber(r.recent_7d_avg_views, { compact: true }) },
            { key: 'eng', header: 'Tương tác', align: 'right', render: (r) => formatPercent(r.avg_engagement_rate * 100, { digits: 2 }) },
            { key: 'latest_date', header: 'Dữ liệu đến', render: (r) => formatDate(r.latest_date) },
          ]}
        />
      </div>
    </Card>
  )
}
