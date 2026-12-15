import { Link } from 'react-router-dom'
import ForecastChart from '../../components/charts/ForecastChart'
import SeasonalityChart from '../../components/charts/SeasonalityChart'
import SlopeChart from '../../components/charts/SlopeChart'
import Card from '../../components/common/Card'
import { Alert, LoadingBlock } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import TrendBadge from '../../components/common/TrendBadge'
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
  const info = modelInfo(item.model_type)
  // Nhãn xu hướng và nhịp bùng nổ lịch sử của chủ đề (cùng nguồn với trang Xu hướng nóng, Backend có cache).
  const { data: trends } = useFetchData(() => reportsApi.topicTrends(), [])
  const found = trends?.results?.find((r) => r.topic_name === item.topic_name)
  const signal = found && { ...found, analysis_start: trends.analysis_start }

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

      <BurstOutlook outlook={m.burst_outlook} signal={signal} />

      <Accuracy m={m} info={info} />
    </Card>
  )
}

/** Thời điểm có thể bùng nổ: theo đường dự báo (vượt +20% so với TB 30 ngày) và theo nhịp lịch sử (notebook 08). */
function BurstOutlook({ outlook, signal }) {
  if (!outlook && !signal) return null
  const next = signal?.next_burst
  return (
    <div className="burst-outlook">
      <h3 className="small-heading">Thời điểm bùng nổ</h3>
      <ul className="plain-list">
        {outlook && (
          <li>
            <strong>Theo dự báo:</strong>{' '}
            {outlook.expected_date ? (
              <>
                lượt xem dự kiến vượt mức +{outlook.threshold_pct}% so với TB 30 ngày trước (
                {formatNumber(outlook.threshold_views, { compact: true })}/ngày) từ{' '}
                <strong>{formatDate(outlook.expected_date)}</strong>, kéo dài {outlook.days_above_threshold} ngày.
              </>
            ) : outlook.possible_date ? (
              <>
                đường dự báo chính không vượt +{outlook.threshold_pct}%, nhưng cận trên có thể vượt từ{' '}
                <strong>{formatDate(outlook.possible_date)}</strong> (khả năng thấp).
              </>
            ) : (
              <>
                không thấy dấu hiệu bùng nổ trong khoảng dự báo (ngày cao nhất{' '}
                {formatPercent(outlook.max_ratio_pct, { signed: true })} so với TB 30 ngày; ngưỡng +{outlook.threshold_pct}%).
              </>
            )}
          </li>
        )}
        {signal && (
          <li>
            <strong>Theo nhịp lịch sử:</strong> <TrendBadge label={signal.label} text={signal.label_text} />{' '}
            {next ? (
              <>
                {signal.bursts_count} đợt bùng nổ, cách nhau khoảng {next.gap_median_days} ngày → đợt kế tiếp dự kiến{' '}
                <strong>{formatDate(next.expected_date)}</strong> ({formatDate(next.window_start)} →{' '}
                {formatDate(next.window_end)}).
              </>
            ) : signal.last_burst ? (
              <>
                đợt gần nhất {formatDate(signal.last_burst.start)}; các đợt không đều nên không ước lượng ngày kế tiếp.
              </>
            ) : (
              <>chưa ghi nhận đợt bùng nổ nào từ {formatDate(signal.analysis_start)}.</>
            )}
          </li>
        )}
      </ul>
    </div>
  )
}

/** Sai số ngoài mẫu của model so với mốc LastValue, cùng 5 kỳ rolling 14 ngày. */
function Accuracy({ m, info }) {
  if (m.eval_wape == null) {
    return (
      <p className="muted small">
        Sai số lúc huấn luyện (notebook {m.notebook || info?.notebook}): MAE {formatNumber(m.trained_mae, { compact: true })}
        {m.trained_rmse != null && <> · RMSE {formatNumber(m.trained_rmse, { compact: true })}</>} · MAPE{' '}
        {formatPercent(m.trained_mape)}. Chưa có chỉ số đánh giá chung cho model này.
      </p>
    )
  }
  const rows = [
    { name: info?.short || m.model_name, wape: m.eval_wape, mae: m.eval_mae, rmse: m.eval_rmse, smape: m.eval_smape },
    { name: 'LastValue (mốc)', wape: m.baseline_last_value_wape, mae: m.baseline_last_value_mae, rmse: m.baseline_last_value_rmse, smape: m.baseline_last_value_smape },
  ]
  return (
    <div className="accuracy">
      <h3 className="small-heading">Độ chính xác ngoài mẫu</h3>
      <table className="mini-table">
        <caption className="sr-only">Sai số của model và mốc LastValue</caption>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col">WAPE</th>
            <th scope="col">MAE</th>
            <th scope="col">RMSE</th>
            <th scope="col">sMAPE</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <th scope="row">{r.name}</th>
              <td>{formatPercent(r.wape, { digits: 2 })}</td>
              <td>{formatNumber(r.mae, { compact: true })}</td>
              <td>{formatNumber(r.rmse, { compact: true })}</td>
              <td>{r.smape != null ? formatPercent(r.smape, { digits: 2 }) : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        5 kỳ dự báo 14 ngày (28/07 → 05/10/2026), chấm theo notebook {m.eval_notebook}; WAPE kỳ 14 ngày cuối:{' '}
        {formatPercent(m.eval_final_holdout_wape, { digits: 2 })}. Thấp hơn là tốt hơn; xem ba model ở trang{' '}
        <Link to="/models">So sánh mô hình</Link>.
        {m.trained_rmse != null && (
          <> Sai số lúc huấn luyện (notebook 02, 1 bước): RMSE {formatNumber(m.trained_rmse, { compact: true })}.</>
        )}
      </p>
    </div>
  )
}
