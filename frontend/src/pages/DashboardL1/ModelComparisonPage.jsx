import { useMemo, useState } from 'react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import Card from '../../components/common/Card'
import Button from '../../components/common/Button'
import StatTile from '../../components/common/StatTile'
import { Alert } from '../../components/common/Loading'
import comparison from '../../data/model-comparison.json'

const COLORS = {
  actual: '#525b66',
  LightGBM: '#16a34a',
  'N-BEATSx': '#2878d0',
  TFT: '#ef7b27',
}

const number = (value, digits = 2) =>
  new Intl.NumberFormat('vi-VN', { maximumFractionDigits: digits }).format(value)

const compact = (value) =>
  new Intl.NumberFormat('vi-VN', { notation: 'compact', maximumFractionDigits: 2 }).format(value)

const dateLabel = (value) =>
  new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit' }).format(new Date(`${value}T00:00:00`))

const metricRows = [
  { key: 'mae', label: 'MAE', unit: 'lượt xem', best: 'min' },
  { key: 'rmse', label: 'RMSE', unit: 'lượt xem', best: 'min' },
  { key: 'mape', label: 'MAPE', unit: '%', best: 'min' },
  { key: 'wape', label: 'WAPE', unit: '%', best: 'min' },
  { key: 'directionAccuracy', label: 'Dự đoán đúng chiều', unit: '%', best: 'max' },
  { key: 'meanPeakDayError', label: 'Sai lệch ngày đỉnh trung bình', unit: 'ngày', best: 'min' },
  { key: 'peakWithinTwoDays', label: 'Đỉnh nằm trong ±2 ngày', unit: '%', best: 'max' },
]

function getWinner(values, direction) {
  const entries = Object.entries(values).filter(([, value]) => Number.isFinite(value))
  if (!entries.length) return []
  const target = direction === 'min'
    ? Math.min(...entries.map(([, value]) => value))
    : Math.max(...entries.map(([, value]) => value))
  return entries.filter(([, value]) => Math.abs(value - target) < 1e-9).map(([model]) => model)
}

function exportCsv(rows, mode) {
  const header = ['Chỉ số', ...comparison.models].join(',')
  const body = rows.map(({ label, key }) => [
    label,
    ...comparison.models.map((model) => key === 'spikeF1'
      ? comparison.spikeF1_14day[model]
      : comparison.metrics[mode][model][key]),
  ].join(',')).join('\n')
  const blob = new Blob([`\uFEFF${header}\n${body}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `model-comparison-${mode.toLowerCase().replace('-', '')}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

export default function ModelComparisonPage() {
  const [mode, setMode] = useState('14-day')
  const [topic, setTopic] = useState('CATEGORY::Gaming')
  const [visible, setVisible] = useState({ LightGBM: true, 'N-BEATSx': true, TFT: true })
  const isOneStep = mode === 'One-step'
  const metricMode = mode === 'One-step' ? 'One-step' : '14-day'

  const topics = useMemo(() => {
    const ids = [...new Set(comparison.series.map((row) => row.topic))].sort((a, b) => a.localeCompare(b))
    return {
      CATEGORY: ids.filter((id) => id.startsWith('CATEGORY::')),
      TAG: ids.filter((id) => id.startsWith('TAG::')),
    }
  }, [])

  const chartData = useMemo(() => comparison.series
    .filter((row) => row.topic === topic)
    .map((row) => ({
      date: row.date,
      actual: row.actual,
      LightGBM: row.LightGBM[isOneStep ? 'oneStep' : 'fourteenDay'],
      'N-BEATSx': row['N-BEATSx'][isOneStep ? 'oneStep' : 'fourteenDay'],
      TFT: row.TFT[isOneStep ? 'oneStep' : 'fourteenDay'],
    })), [topic, isOneStep])

  const peaks = useMemo(() => {
    const findPeak = (key) => chartData.reduce((best, row) => row[key] > best[key] ? row : best, chartData[0] || {})
    return Object.fromEntries(['actual', ...comparison.models].map((key) => [key, findPeak(key)]))
  }, [chartData])

  const currentMetrics = comparison.metrics[metricMode]
  const bestBy = (key, direction) => comparison.models.reduce((best, model) => {
    if (!best) return model
    return direction === 'min'
      ? (currentMetrics[model][key] < currentMetrics[best][key] ? model : best)
      : (currentMetrics[model][key] > currentMetrics[best][key] ? model : best)
  }, '')
  const fastestModel = comparison.models.reduce((best, model) => {
    const key = isOneStep ? '1' : '14'
    return !best || comparison.speed[model][key].medianMs < comparison.speed[best][key].medianMs ? model : best
  }, '')
  const shownMetricRows = metricRows.map((row) => ({ ...row }))
  shownMetricRows.push({ key: 'spikeF1', label: 'F1 phát hiện đột biến (14 ngày)', unit: 'điểm', best: 'max' })

  const directionLabel = (row) => {
    if (!row || !chartData.length) return '—'
    const start = chartData[0][row]
    const end = chartData[chartData.length - 1][row]
    if (end > start * 1.02) return 'Tăng'
    if (end < start * 0.98) return 'Giảm'
    return 'Ổn định'
  }

  const f1Winners = getWinner(comparison.spikeF1_14day, 'max')
  const metricValue = (row, model) => row.key === 'spikeF1'
    ? comparison.spikeF1_14day[model]
    : currentMetrics[model][row.key]

  return (
    <div className="stack model-comparison-page">
      <div className="page-head comparison-head">
        <div>
          <h1>So sánh mô hình</h1>
          <p className="muted">Đối chiếu LightGBM, N-BEATSx và TFT trên cùng kỳ kiểm thử lịch sử.</p>
        </div>
        <Button variant="secondary" onClick={() => exportCsv(shownMetricRows, metricMode)}>Tải bảng CSV</Button>
      </div>

      <Alert tone="info">
        Kết quả kiểm thử từ Notebook 07: {number(comparison.evaluation.topicCount, 0)} chủ đề, {dateLabel(comparison.evaluation.start)}–{dateLabel(comparison.evaluation.end)} năm 2026. Đây là dữ liệu lịch sử đã xuất, không phải lượt dự báo mới. F1 chỉ được tính cho bài toán phát hiện đột biến 14 ngày.
      </Alert>

      <div className="comparison-controls">
        <div className="comparison-mode" role="tablist" aria-label="Kiểu dự báo">
          <button type="button" role="tab" aria-selected={isOneStep} className={isOneStep ? 'active' : ''} onClick={() => setMode('One-step')}>
            One-step
          </button>
          <button type="button" role="tab" aria-selected={!isOneStep} className={!isOneStep ? 'active' : ''} onClick={() => setMode('14-day')}>
            Dự báo 14 ngày
          </button>
        </div>
        <label className="comparison-topic-label">
          Chủ đề kiểm thử
          <select className="input" value={topic} onChange={(event) => setTopic(event.target.value)}>
            {Object.entries(topics).map(([group, values]) => (
              <optgroup key={group} label={group}>
                {values.map((value) => <option key={value} value={value}>{value.split('::')[1]}</option>)}
              </optgroup>
            ))}
          </select>
        </label>
      </div>

      <div className="stat-grid comparison-highlights">
        <StatTile
          label="WAPE thấp nhất"
          value={bestBy('wape', 'min')}
          delta={`${number(currentMetrics[bestBy('wape', 'min')].wape)}%`}
          deltaTone="good"
          hint="Tốt hơn khi thấp"
        />
        <StatTile
          label="Đúng chiều xu hướng"
          value={bestBy('directionAccuracy', 'max')}
          delta={`${number(currentMetrics[bestBy('directionAccuracy', 'max')].directionAccuracy)}%`}
          deltaTone="good"
          hint="Trên tập kiểm thử"
        />
        <StatTile
          label="Đỉnh trong ±2 ngày"
          value={bestBy('peakWithinTwoDays', 'max')}
          delta={`${number(currentMetrics[bestBy('peakWithinTwoDays', 'max')].peakWithinTwoDays)}%`}
          deltaTone="good"
          hint="Tỉ lệ dự báo đỉnh gần ngày thật"
        />
        <StatTile
          label="Suy luận nhanh nhất"
          value={fastestModel}
          delta={`${number(comparison.speed[fastestModel][isOneStep ? '1' : '14'].medianMs)} ms`}
          hint="Trung vị mỗi batch 114 chủ đề"
        />
      </div>

      <Card className="comparison-card" padded>
        <div className="comparison-section-head">
          <div>
            <h2>Chỉ số trên tập kiểm thử</h2>
            <p className="muted small">One-step cập nhật dữ liệu thực mỗi ngày; 14-day dự báo cả chân trời cùng lúc.</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="comparison-table">
            <thead><tr><th>Chỉ số</th>{comparison.models.map((model) => <th key={model}>{model}</th>)}</tr></thead>
            <tbody>
              {shownMetricRows.map((row) => {
                const vals = Object.fromEntries(comparison.models.map((model) => [model, metricValue(row, model)]))
                const winners = row.key === 'spikeF1' ? f1Winners : getWinner(vals, row.best)
                return (
                  <tr key={row.key}>
                    <th scope="row">{row.label}<small>{row.unit}</small></th>
                    {comparison.models.map((model) => (
                      <td key={model} className={winners.includes(model) ? 'best-cell' : ''}>
                        <span>{number(vals[model], row.key === 'mae' || row.key === 'rmse' ? 0 : 2)}{row.unit === '%' ? '%' : ''}</span>
                        {winners.includes(model) && <span className="best-badge">Tốt nhất</span>}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {isOneStep && <p className="muted small comparison-footnote">F1 hiển thị cùng số liệu phát hiện đột biến của bài đánh giá 14 ngày; bộ kết quả không có F1 riêng cho One-step.</p>}
        {!isOneStep && Object.values(comparison.spikeF1_14day).every((score) => score === 0) && (
          <p className="comparison-footnote comparison-warning">
            F1 bằng 0 ở cả ba mô hình: lần đánh giá này không mô hình nào phát hiện đúng đột biến. Nhãn “Tốt nhất” ở hàng F1 chỉ thể hiện đồng hạng, không có nghĩa là phát hiện tốt.
          </p>
        )}
      </Card>

      <Card className="comparison-card" padded>
        <div className="comparison-section-head comparison-chart-head">
          <div>
            <h2>Thực tế và dự báo</h2>
            <p className="muted small">{topic.replace('::', ' · ')} · {chartData.length} ngày trong tập kiểm thử</p>
          </div>
          <div className="comparison-toggles" aria-label="Bật tắt đường dự báo">
            {comparison.models.map((model) => (
              <label key={model} style={{ '--model-color': COLORS[model] }}>
                <input type="checkbox" checked={visible[model]} onChange={(event) => setVisible({ ...visible, [model]: event.target.checked })} />
                <span>{model}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="comparison-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 12, right: 18, bottom: 6, left: 8 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} stroke="var(--axis)" />
              <YAxis tickFormatter={compact} width={70} stroke="var(--axis)" />
              <Tooltip
                labelFormatter={(value) => dateLabel(value)}
                formatter={(value, name) => [compact(value), name === 'actual' ? 'Thực tế' : name]}
                contentStyle={{ background: 'var(--surface-1)', borderColor: 'var(--border)', borderRadius: 8 }}
              />
              <Legend formatter={(value) => value === 'actual' ? 'Thực tế' : value} />
              <ReferenceLine x={peaks.actual?.date} stroke={COLORS.actual} strokeDasharray="4 4" />
              <Line type="monotone" dataKey="actual" name="actual" stroke={COLORS.actual} strokeWidth={2.5} dot={false} activeDot={{ r: 4 }} />
              {comparison.models.map((model) => visible[model] && (
                <Line key={model} type="monotone" dataKey={model} name={model} stroke={COLORS[model]} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="peak-comparison-grid">
          {['actual', ...comparison.models.filter((model) => visible[model])].map((model) => {
            const peak = peaks[model]
            const label = model === 'actual' ? 'Thực tế' : model
            return (
              <div className="peak-chip" key={model} style={{ '--model-color': COLORS[model] }}>
                <span className="peak-dot" />
                <span>{label}</span>
                <strong>{peak?.date ? dateLabel(peak.date) : '—'}</strong>
                <small>{directionLabel(model)}</small>
              </div>
            )
          })}
        </div>
      </Card>

      <Card className="comparison-card" padded>
        <div className="comparison-section-head">
          <div>
            <h2>Tốc độ suy luận</h2>
            <p className="muted small">Thời gian trung vị mỗi batch 114 chủ đề, theo lần chạy được lưu trong Notebook 07.</p>
          </div>
        </div>
        <div className="speed-grid">
          {comparison.models.map((model) => {
            const key = isOneStep ? '1' : '14'
            const values = Object.fromEntries(comparison.models.map((name) => [name, comparison.speed[name][key].medianMs]))
            const winners = getWinner(values, 'min')
            return (
              <div key={model} className={`speed-tile ${winners.includes(model) ? 'speed-best' : ''}`} style={{ '--model-color': COLORS[model] }}>
                <span className="speed-model">{model}{winners.includes(model) && <span className="best-badge">Nhanh nhất</span>}</span>
                <strong>{number(comparison.speed[model][key].medianMs, 2)} <small>ms</small></strong>
                <span className="muted small">P95 {number(comparison.speed[model][key].p95Ms, 2)} ms</span>
              </div>
            )
          })}
        </div>
      </Card>

      <p className="comparison-source muted small">Nguồn: {comparison.source}. Số liệu tốc độ phụ thuộc phần cứng và môi trường của lần chạy gốc.</p>
    </div>
  )
}
