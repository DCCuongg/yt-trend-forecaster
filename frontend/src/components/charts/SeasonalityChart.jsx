import { useMemo } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CHART_COLORS } from '../../constants'
import { weekdayProfile } from '../../utils/chartDataTransformer'
import { formatNumber, formatPercent } from '../../utils/format'
import { EmptyState } from '../common/Loading'
import ChartFrame from './ChartFrame'
import ChartTooltip from './ChartTooltip'

/**
 * Phân rã mùa vụ theo tuần: lượt xem trung bình từng thứ chênh bao nhiêu % so với
 * trung bình chung, tính từ các điểm lịch sử thực tế của chuỗi. Cột mọc từ mốc 0%.
 */
export default function SeasonalityChart({ points, height = 240 }) {
  const data = useMemo(() => weekdayProfile(points), [points])
  if (!data.length) {
    return <EmptyState title="Chưa đủ dữ liệu lịch sử" description="Cần ít nhất 14 ngày thực tế để tính mùa vụ theo tuần." />
  }
  const n = data.reduce((a, d) => a + d.days, 0)
  const maxAbs = Math.max(2, ...data.map((d) => Math.abs(d.deviation ?? 0)))
  const bound = Math.ceil(maxAbs * 1.15)
  const peak = data.reduce((best, d) => ((d.deviation ?? -Infinity) > (best.deviation ?? -Infinity) ? d : best), data[0])

  return (
    <ChartFrame
      title="Mùa vụ theo thứ trong tuần"
      subtitle={`Chênh lệch lượt xem TB mỗi thứ so với TB chung (n = ${n} ngày) · cao nhất: ${peak.weekday} ${formatPercent(peak.deviation, { signed: true })}`}
      height={height}
      tableColumns={[
        { key: 'weekday', header: 'Thứ' },
        { key: 'deviation', header: 'Chênh lệch', align: 'right', render: (r) => formatPercent(r.deviation, { signed: true }) },
        { key: 'avgViews', header: 'Lượt xem TB', align: 'right', render: (r) => formatNumber(r.avgViews) },
        { key: 'days', header: 'Số ngày', align: 'right' },
      ]}
      tableRows={data}
    >
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 12, right: 16, bottom: 4, left: 4 }} barCategoryGap="30%">
          <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
          <XAxis dataKey="weekday" stroke={CHART_COLORS.axis} tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }} tickLine={false} />
          <YAxis
            tickFormatter={(v) => `${v}%`}
            stroke={CHART_COLORS.axis}
            tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }}
            tickLine={false}
            axisLine={false}
            width={48}
            domain={[-bound, bound]}
            allowDecimals={false}
          />
          <Tooltip
            cursor={{ fill: 'var(--hover-wash)' }}
            content={
              <ChartTooltip
                rows={(d) => [
                  { name: 'Chênh lệch', color: CHART_COLORS.historical, value: formatPercent(d?.deviation, { signed: true }) },
                  { name: 'Lượt xem TB', value: formatNumber(d?.avgViews) },
                  { name: 'Số ngày', value: d?.days },
                ]}
              />
            }
          />
          <ReferenceLine y={0} stroke={CHART_COLORS.axis} strokeWidth={1} />
          <Bar dataKey="deviation" name="Chênh lệch" maxBarSize={24} isAnimationActive={false}>
            {data.map((d) => (
              // Bo góc 4px ở đầu dữ liệu, vuông ở mốc 0 (cả cột âm lẫn dương)
              <Cell key={d.weekday} fill={CHART_COLORS.historical} radius={(d.deviation ?? 0) >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4]} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartFrame>
  )
}
