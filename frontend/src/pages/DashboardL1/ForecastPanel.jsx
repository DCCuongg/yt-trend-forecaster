import ForecastChart from '../../components/charts/ForecastChart'
import SeasonalityChart from '../../components/charts/SeasonalityChart'
import SlopeChart from '../../components/charts/SlopeChart'
import Card from '../../components/common/Card'
import { Alert, LoadingBlock } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import { HISTORICAL_WINDOW_OPTIONS, modelInfo } from '../../constants'
import { useDashboardFilter } from '../../hooks/useAuth'
import { useFetchData } from '../../hooks/useFetchData'
import { reportsApi } from '../../services/api'
import { formatDate, formatDuration, formatNumber, formatPercent } from '../../utils/format'

/** Kết quả chi tiết của 1 lần dự báo: KPI + biểu đồ dự báo + mùa vụ tuần + độ dốc. */
export default function ForecastPanel({ item }) {
  const { historicalDays, setHistoricalDays, granularity, setGranularity } = useDashboardFilter()
  const { data, loading, error } = useFetchData(
    () => reportsApi.getItemSeries(item.id, { historical_days: historicalDays, granularity }),
    [item.id, historicalDays, granularity],
  )

  const m = data?.summary_metrics || item.summary_metrics || {}
  const series = data?.series
  const growth = Number(m.growth_rate)
  const hasGrowth = m.growth_rate !== null && m.growth_rate !== undefined && Number.isFinite(growth)
  const info = modelInfo(item.model_type)
  const trend = growth > 2 ? 'tăng' : growth < -2 ? 'giảm' : 'tương đối ổn định'

  return (
    <Card
      title={`${item.topic_name} · dự báo ${item.horizon_days} ngày từ ${formatDate(item.target_date)}`}
      subtitle={`Model ${info?.label || m.model_name || item.model_type} · chạy trong ${formatDuration(data?.execution_duration_ms ?? item.execution_duration_ms)}`}
      actions={
        <div className="filter-inline">
          <label className="inline-label">
            Lịch sử
            <select className="input input-sm" value={historicalDays} onChange={(e) => setHistoricalDays(Number(e.target.value))}>
              {HISTORICAL_WINDOW_OPTIONS.map((d) => (
                <option key={d} value={d}>
                  {d} ngày
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Độ chi tiết
            <select className="input input-sm" value={granularity} onChange={(e) => setGranularity(e.target.value)}>
              <option value="auto">Tự động</option>
              <option value="daily">Ngày</option>
              <option value="weekly">Tuần</option>
            </select>
          </label>
        </div>
      }
    >
      <div className="badge-row">
        <span className="badge badge-neutral">Nguồn: {m.inference_source || 'LOCAL'}</span>
        {m.cache_hit && <span className="badge badge-info">↺ Lấy từ cache Redis</span>}
        {m.fallback_used && <span className="badge badge-warning">! Colab lỗi, đã chuyển về LOCAL</span>}
      </div>

      {m.in_sample && (
        <Alert tone="warning">
          Khoảng ngày này nằm trong dữ liệu model đã học (huấn luyện đến {formatDate(m.trained_through)}), nên đường dự
          báo khớp thực tế tốt hơn bình thường. Muốn so sánh công bằng giữa các model, xem sai số đánh giá bên dưới.
        </Alert>
      )}

      <div className="stat-grid">
        <StatTile label="Tổng lượt xem dự báo" value={formatNumber(m.total_predicted_views, { compact: true })} />
        <StatTile label="Trung bình mỗi ngày" value={formatNumber(m.average_daily_views, { compact: true })} />
        <StatTile label="Đỉnh dự báo" value={formatNumber(m.peak_views, { compact: true })} hint={formatDate(m.peak_date)} />
        <StatTile
          label="So với TB 30 ngày trước"
          value={formatPercent(m.growth_rate, { signed: true })}
          deltaTone={growth > 0 ? 'good' : growth < 0 ? 'critical' : 'neutral'}
          delta={Number.isFinite(growth) ? (growth > 0 ? 'Tăng' : growth < 0 ? 'Giảm' : 'Đi ngang') : null}
        />
      </div>

      {hasGrowth && (
        <Card className="forecast-explanation" title="Nhận xét tự động">
          <p>
            Với chủ đề <strong>{item.topic_name}</strong>, {info?.short || 'mô hình'} dự báo tổng khoảng{' '}
            <strong>{formatNumber(m.total_predicted_views, { compact: true })} lượt xem</strong> trong {item.horizon_days} ngày,
            xu hướng {trend} ({formatPercent(growth, { signed: true })}).
            {m.peak_date ? <> Mức cao nhất dự kiến là {formatNumber(m.peak_views, { compact: true })} lượt xem vào <strong>{formatDate(m.peak_date)}</strong>.</> : null}
          </p>
          {m.peak_date && <p className="muted small">Có thể cân nhắc đăng nội dung liên quan trước ngày đỉnh dự kiến 1–2 ngày.</p>}
        </Card>
      )}

      {error && <Alert tone="critical">{error}</Alert>}
      {loading && !series ? (
        <LoadingBlock label="Đang ghép chuỗi lịch sử + dự báo…" />
      ) : series ? (
        <div className="stack">
          <ForecastChart series={series} intervalKind={m.interval_kind} />
          <div className="grid-2">
            <SeasonalityChart points={series.points} />
            <SlopeChart points={series.points} />
          </div>
          {series.granularity === 'weekly' && (
            <p className="muted small">Mùa vụ và độ dốc cần dữ liệu theo ngày: hãy chọn “Ngày” ở mục Độ chi tiết.</p>
          )}
        </div>
      ) : null}

      {m.eval_wape != null ? (
        <p className="muted small">
          Sai số ngoài mẫu (notebook {info?.notebook}, 5 kỳ rolling 14 ngày chung cho N-BEATSx và TFT): WAPE{' '}
          {formatPercent(m.eval_wape, { digits: 2 })} · mốc LastValue (giữ nguyên ngày cuối) cùng kỳ:{' '}
          {formatPercent(m.baseline_last_value_wape, { digits: 2 })}. WAPE thấp hơn là tốt hơn.
        </p>
      ) : (
        <p className="muted small">
          Sai số lúc huấn luyện (notebook 02): MAE {formatNumber(m.trained_mae, { compact: true })} · MAPE{' '}
          {formatPercent(m.trained_mape)}. Đây là sai số 1 bước có teacher forcing; dự báo đệ quy 14 ngày thực tế lớn
          hơn.
        </p>
      )}
    </Card>
  )
}
