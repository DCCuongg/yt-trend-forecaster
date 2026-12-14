import { useMemo } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { CHART_COLORS } from '../../constants'
import { toForecastChartData } from '../../utils/chartDataTransformer'
import { formatAxisNumber, formatDate, formatNumber } from '../../utils/format'
import ChartFrame, { LegendItem } from './ChartFrame'
import ChartTooltip from './ChartTooltip'

/**
 * Biểu đồ dự báo tương lai: đường lịch sử thực tế (Gold Parquet) nối liền đường dự báo (JSONB),
 * kèm dải tin cậy lower/upper và vạch mốc ngày bắt đầu dự báo.
 */
export default function ForecastChart({ series, intervalKind, height = 340 }) {
  const data = useMemo(() => toForecastChartData(series?.points || []), [series])
  const firstForecast = data.find((d) => d.segment === 'forecast')
  const weekly = series?.granularity === 'weekly'
  const quantile = intervalKind === 'quantile'

  const tableRows = useMemo(
    () => (series?.points || []).map((p) => ({ ...p, key: p.ds })),
    [series],
  )

  return (
    <ChartFrame
      title={`Lượt xem theo ${weekly ? 'tuần (trung bình ngày)' : 'ngày'}: ${series?.topic_name || ''}`}
      subtitle={`${series?.historical_points_count ?? 0} điểm lịch sử · ${series?.forecast_points_count ?? 0} điểm dự báo`}
      height={height}
      legend={
        <>
          <LegendItem color={CHART_COLORS.historical} label="Thực tế (Gold)" />
          <LegendItem color={CHART_COLORS.forecast} label="Dự báo" dashed />
          <LegendItem color={CHART_COLORS.band} label={quantile ? 'Khoảng P10–P90' : 'Khoảng tin cậy'} band />
        </>
      }
      tableColumns={[
        { key: 'ds', header: 'Ngày', render: (r) => formatDate(r.ds) },
        { key: 'segment', header: 'Loại', render: (r) => (r.segment === 'forecast' ? 'Dự báo' : 'Thực tế') },
        { key: 'views', header: 'Lượt xem', align: 'right', render: (r) => formatNumber(r.views) },
        { key: 'lower_bound', header: 'Cận dưới', align: 'right', render: (r) => formatNumber(r.lower_bound) },
        { key: 'upper_bound', header: 'Cận trên', align: 'right', render: (r) => formatNumber(r.upper_bound) },
      ]}
      tableRows={tableRows}
      note={
        quantile
          ? 'Dải P10–P90 là phân vị model dự báo trực tiếp (mỗi ngày ~80% khả năng rơi vào dải nếu model hiệu chỉnh tốt).'
          : 'Dải tin cậy do Backend ước lượng từ MAPE lúc huấn luyện, không phải khoảng dự báo thống kê.'
      }
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 12, right: 16, bottom: 4, left: 4 }}>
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
            tickFormatter={formatAxisNumber}
            stroke={CHART_COLORS.axis}
            tick={{ fill: CHART_COLORS.textSecondary, fontSize: 12 }}
            tickLine={false}
            axisLine={false}
            width={64}
          />
          <Tooltip
            cursor={{ stroke: CHART_COLORS.axis, strokeWidth: 1 }}
            content={
              <ChartTooltip
                labelFormatter={(label, d) =>
                  `${formatDate(label)}${d?.segment === 'forecast' ? ' · dự báo' : ''}`
                }
                rows={(d) => [
                  d?.segment === 'historical'
                    ? { name: 'Thực tế', color: CHART_COLORS.historical, value: formatNumber(d.historical) }
                    : null,
                  d?.segment === 'forecast'
                    ? { name: 'Dự báo', color: CHART_COLORS.forecast, value: formatNumber(d.forecast) }
                    : null,
                  d?.segment === 'forecast' && d.lower != null
                    ? { name: 'Khoảng tin cậy', value: `${formatNumber(d.lower, { compact: true })} – ${formatNumber(d.upper, { compact: true })}` }
                    : null,
                ]}
              />
            }
          />
          <Area
            type="monotone"
            dataKey="band"
            stroke="none"
            fill={CHART_COLORS.band}
            fillOpacity={0.12}
            isAnimationActive={false}
            connectNulls={false}
            activeDot={false}
          />
          {firstForecast && (
            <ReferenceLine
              x={firstForecast.ds}
              stroke={CHART_COLORS.textSecondary}
              strokeDasharray="6 4"
              strokeWidth={1.5}
              label={{
                value: `Bắt đầu dự báo ${formatDate(firstForecast.ds, { short: true })}`,
                position: 'insideTopRight',
                fill: CHART_COLORS.textSecondary,
                fontSize: 12,
              }}
            />
          )}
          <Line
            type="monotone"
            dataKey="historical"
            name="Thực tế"
            stroke={CHART_COLORS.historical}
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--surface-1)' }}
            connectNulls={false}
            isAnimationActive={false}
          />
          <Line
            type="monotone"
            dataKey="forecast"
            name="Dự báo"
            stroke={CHART_COLORS.forecast}
            strokeWidth={2}
            strokeDasharray="6 4"
            dot={false}
            activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--surface-1)' }}
            connectNulls={false}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </ChartFrame>
  )
}
