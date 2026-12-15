import { useMemo } from 'react'
import Card from '../../components/common/Card'
import DataTable from '../../components/common/DataTable'
import { Alert, LoadingBlock } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import { MODEL_TYPES } from '../../constants'
import { useFetchData } from '../../hooks/useFetchData'
import { reportsApi } from '../../services/api'
import { formatNumber, formatPercent } from '../../utils/format'

/** Thanh WAPE trên thang 0 → max, kèm vạch mốc LastValue. */
function WapeBar({ value, max, baseline, isBaseline }) {
  if (value == null) return <span className="muted small">—</span>
  const w = 120
  const x = (v) => (v / max) * w
  return (
    <svg className="wape-bar" width={w} height={14} role="img" aria-label={`WAPE ${value.toFixed(2)}%`}>
      <rect x={0} y={3} width={x(value)} height={8} rx={2} fill={isBaseline ? 'var(--text-secondary)' : 'var(--series-1)'} />
      {baseline != null && !isBaseline && (
        <line x1={x(baseline)} x2={x(baseline)} y1={0} y2={14} stroke="var(--series-2)" strokeWidth={2} />
      )}
    </svg>
  )
}

const diffBadge = (r, base) => {
  if (r.is_baseline) return <span className="badge badge-neutral">Mốc so sánh</span>
  if (r.wape == null || base == null) return <span className="muted small">—</span>
  const d = r.wape - base
  const better = d < 0
  return (
    <span className={`badge ${better ? 'badge-good' : 'badge-serious'}`}>
      <span aria-hidden="true">{better ? '▲ ' : '▼ '}</span>
      {better ? 'Tốt hơn' : 'Kém hơn'} {Math.abs(d).toFixed(2).replace('.', ',')} điểm %
    </span>
  )
}

/** So sánh sai số của ba model theo cùng một chuẩn đánh giá (notebook 05, 06, 07). */
export default function ModelsPage() {
  const { data, loading, error } = useFetchData(() => reportsApi.modelComparison(), [])
  const base = data?.baseline
  const rows = useMemo(() => {
    const ready = (data?.results || []).filter((r) => MODEL_TYPES.some((model) => model.value === r.model_type) && r.available)
    return [...ready, ...(base ? [base] : [])].sort((a, b) => a.wape - b.wape)
  }, [data, base])
  const missing = (data?.results || []).filter((r) => MODEL_TYPES.some((model) => model.value === r.model_type) && !r.available)
  const maxWape = Math.max(1, ...rows.map((r) => r.wape || 0)) * 1.05
  const best = rows.find((r) => !r.is_baseline)

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>So sánh mô hình</h1>
          <p className="muted">
            Mọi model được chấm trên cùng 5 kỳ dự báo 14 ngày (28/07 → 05/10/2026), cùng nhóm chủ đề, chỉ trên ngày có số
            liệu thật. Mỗi model chạy độc lập, không kết hợp.
          </p>
        </div>
      </div>

      {error && <Alert tone="critical">{error}</Alert>}
      {loading && !data ? (
        <LoadingBlock label="Đang đọc chỉ số đánh giá…" />
      ) : (
        <>
          <div className="stat-grid">
            <StatTile label="Model WAPE thấp nhất" value={best?.name || '—'} hint={best ? `WAPE ${formatPercent(best.wape, { digits: 2 })}` : null} />
            <StatTile label="Mốc LastValue" value={base ? formatPercent(base.wape, { digits: 2 }) : '—'} hint="Giữ nguyên lượt xem ngày cuối" />
            <StatTile
              label="Vượt mốc LastValue"
              value={`${rows.filter((r) => r.beats_last_value).length} / ${rows.filter((r) => !r.is_baseline).length}`}
              hint="Số model có WAPE thấp hơn"
            />
            <StatTile label="RMSE mốc LastValue" value={base ? formatNumber(base.rmse, { compact: true }) : '—'} hint="Lượt xem / ngày / chủ đề" />
          </div>

          <Card
            title="Sai số trên 5 kỳ rolling 14 ngày"
            subtitle="Thấp hơn là tốt hơn. Vạch cam trên thanh WAPE là mốc LastValue."
            padded={false}
          >
            <DataTable
              caption="Sai số của các model"
              rows={rows}
              rowKey={(r) => r.model_type}
              emptyText="Chưa có model nào được publish chỉ số đánh giá."
              columns={[
                {
                  key: 'name',
                  header: 'Model',
                  render: (r) => (
                    <>
                      <strong>{r.name}</strong>
                      {r.notebook && <div className="muted small">{r.notebook}</div>}
                    </>
                  ),
                },
                { key: 'wape', header: 'WAPE', align: 'right', render: (r) => formatPercent(r.wape, { digits: 2 }) },
                {
                  key: 'bar',
                  header: 'WAPE (thang 0 → max)',
                  render: (r) => <WapeBar value={r.wape} max={maxWape} baseline={base?.wape} isBaseline={r.is_baseline} />,
                },
                { key: 'mae', header: 'MAE', align: 'right', render: (r) => formatNumber(r.mae, { compact: true }) },
                { key: 'rmse', header: 'RMSE', align: 'right', render: (r) => formatNumber(r.rmse, { compact: true }) },
                { key: 'smape', header: 'sMAPE', align: 'right', render: (r) => formatPercent(r.smape, { digits: 2 }) },
                {
                  key: 'holdout',
                  header: 'WAPE 14 ngày cuối',
                  align: 'right',
                  render: (r) => formatPercent(r.final_holdout_wape, { digits: 2 }),
                },
                { key: 'vs', header: 'So với LastValue', render: (r) => diffBadge(r, base?.wape) },
              ]}
            />
          </Card>

          {missing.length > 0 && (
            <Alert tone="info">
              Chưa có chỉ số chung của: {missing.map((r) => r.name).join(', ')}. Chạy notebook tương ứng rồi publish bằng{' '}
              <code>python manage.py publish_deep_models</code>.
            </Alert>
          )}

          <p className="muted small">
            WAPE = tổng |sai số| / tổng lượt xem thật; MAE và RMSE tính theo lượt xem mỗi ngày của một chủ đề (RMSE phạt nặng
            các ngày sai lớn, thường là ngày bùng nổ); sMAPE thay cho MAPE vì vài chủ đề có lượt xem rất nhỏ làm MAPE tăng
            vô hạn. “WAPE 14 ngày cuối” là kỳ final_holdout (06/10 → 19/10/2026), không dùng để chọn tham số.
          </p>
        </>
      )}
    </div>
  )
}
