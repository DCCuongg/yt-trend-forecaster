import { useMemo } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { CHART_COLORS } from '../../constants'
import { slopeSeries } from '../../utils/chartDataTransformer'
import { formatDate, formatNumber, formatPercent } from '../../utils/format'
import { EmptyState } from '../common/Loading'
import ChartFrame from './ChartFrame'
import ChartTooltip from './ChartTooltip'

/**
 * Độ dốc xu hướng: % thay đổi trung bình trượt 7 ngày so với 7 ngày liền trước.
 * Trên 0 = đang tăng tốc, dưới 0 = đang hạ nhiệt (phát hiện điểm đột biến).
 */
export default function SlopeChart({ points, height = 240 }) {
  const data = useMemo(() => slopeSeries(points), [points])
  if (!data.length) {
    return <EmptyState title="Chưa đủ dữ liệu lịch sử" description="Cần ít nhất 14 ngày thực tế để tính độ dốc." />
  }
  const last = data[data.length - 1]
  return (
    <ChartFrame
      title="Độ dốc xu hướng (7 ngày so với 7 ngày trước)"
      subtitle={`Gần nhất ${formatDate(last.ds)}: ${formatPercent(last.slope, { signed: true })}`}
      height={height}
      tableColumns={[
        { key: 'ds', header: 'Ngày', render: (r) => formatDate(r.ds) },
        { key: 'slope', header: 'Độ dốc', align: 'right', render: (r) => formatPercent(r.slope, { signed: true }) },
        { key: 'rolling7', header: 'TB 7 ngày', align: 'right', render: (r) => formatNumber(r.rolling7) },
      ]}
      tableRows={data}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 16, right: 16, bottom: 4, left: 4 }}>
          <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
          <XAxis
            dataKey="ds"
            tickFormatter={(v) => formatDate(v, { short: true })}
            stroke={CHART_COLORS.axis}
            tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }}
            tickLine={false}
            minTickGap={24}
          />
          <YAxis
            tickFormatter={(v) => `${v}%`}
            stroke={CHART_COLORS.axis}
            tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }}
            tickLine={false}
            axisLine={false}
            width={52}
          />
          <Tooltip
            cursor={{ stroke: CHART_COLORS.axis, strokeWidth: 1 }}
            content={
              <ChartTooltip
                labelFormatter={(l) => formatDate(l)}
                rows={(d) => [
                  { name: 'Độ dốc', color: CHART_COLORS.historical, value: formatPercent(d?.slope, { signed: true }) },
                  { name: 'TB 7 ngày', value: formatNumber(d?.rolling7) },
                ]}
              />
            }
          />
          <ReferenceLine y={0} stroke={CHART_COLORS.textSecondary} strokeDasharray="6 4" strokeWidth={1.5} />
          <Line
            type="monotone"
            dataKey="slope"
            name="Độ dốc"
            stroke={CHART_COLORS.historical}
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--surface-1)' }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </ChartFrame>
  )
}
