import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CHART_COLORS, TREND_DIRECTION } from '../../constants'
import { formatNumber, formatPercent } from '../../utils/format'
import ChartFrame from './ChartFrame'
import ChartTooltip from './ChartTooltip'

/** Thanh ngang xếp hạng điểm phù hợp (75% TF-IDF + 25% đà tăng trưởng) của các ngách gợi ý. */
export default function NicheScoreChart({ items }) {
  const data = (items || []).map((it) => ({ ...it, label: it.topic_name }))
  const height = Math.max(160, data.length * 40 + 40)
  return (
    <ChartFrame
      title="Điểm phù hợp của ngách gợi ý"
      subtitle="Điểm = 75% độ tương đồng nội dung (TF-IDF) + 25% đà tăng 7 ngày so với 30 ngày"
      height={height}
      tableColumns={[
        { key: 'topic_name', header: 'Chủ đề' },
        { key: 'topic_type', header: 'Loại' },
        { key: 'match_score', header: 'Điểm', align: 'right' },
        { key: 'similarity_score', header: 'Tương đồng', align: 'right' },
        { key: 'momentum_pct', header: 'Đà tăng', align: 'right', render: (r) => formatPercent(r.momentum_pct, { signed: true }) },
        { key: 'trend_direction', header: 'Xu hướng', render: (r) => TREND_DIRECTION[r.trend_direction]?.label || r.trend_direction },
      ]}
      tableRows={data}
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 48, bottom: 4, left: 4 }} barCategoryGap="30%">
          <CartesianGrid stroke={CHART_COLORS.grid} horizontal={false} />
          <XAxis type="number" domain={[0, 100]} stroke={CHART_COLORS.axis} tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }} tickLine={false} />
          <YAxis
            type="category"
            dataKey="label"
            width={150}
            stroke={CHART_COLORS.axis}
            tick={{ fill: 'var(--text-primary)', fontSize: 12 }}
            tickLine={false}
            axisLine={false}
          />
          <Tooltip
            cursor={{ fill: 'var(--hover-wash)' }}
            content={
              <ChartTooltip
                rows={(d) => [
                  { name: 'Điểm phù hợp', color: CHART_COLORS.historical, value: d?.match_score },
                  { name: 'Tương đồng', value: d?.similarity_score },
                  { name: 'Đà tăng', value: formatPercent(d?.momentum_pct, { signed: true }) },
                  { name: 'TB 7 ngày', value: formatNumber(d?.recent_7d_avg_views, { compact: true }) },
                ]}
              />
            }
          />
          <Bar dataKey="match_score" name="Điểm" fill={CHART_COLORS.historical} radius={[0, 4, 4, 0]} maxBarSize={24} isAnimationActive={false}>
            <LabelList dataKey="match_score" position="right" fill="var(--text-secondary)" fontSize={12} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartFrame>
  )
}
