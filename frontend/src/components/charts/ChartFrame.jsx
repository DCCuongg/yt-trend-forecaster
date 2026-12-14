import { useState } from 'react'
import DataTable from '../common/DataTable'

/**
 * Khung biểu đồ: tiêu đề, chú giải, và nút chuyển "Biểu đồ / Bảng"
 * (bảng là kênh thay thế khi màu không đủ phân biệt hoặc khi cần đọc số chính xác).
 */
export default function ChartFrame({ title, subtitle, legend, tableColumns, tableRows, height = 300, children, note }) {
  const [view, setView] = useState('chart')
  return (
    <figure className="chart-frame">
      <figcaption className="chart-head">
        <div>
          <div className="chart-title">{title}</div>
          {subtitle && <div className="chart-subtitle">{subtitle}</div>}
        </div>
        {tableColumns && (
          <div className="segmented" role="group" aria-label={`Chế độ xem ${title}`}>
            <button type="button" aria-pressed={view === 'chart'} onClick={() => setView('chart')}>
              Biểu đồ
            </button>
            <button type="button" aria-pressed={view === 'table'} onClick={() => setView('table')}>
              Bảng
            </button>
          </div>
        )}
      </figcaption>
      {legend && view === 'chart' && <div className="chart-legend">{legend}</div>}
      {view === 'chart' ? (
        <div className="chart-body" style={{ height }}>
          {children}
        </div>
      ) : (
        <div className="chart-table" style={{ maxHeight: Math.max(height, 260) }}>
          <DataTable columns={tableColumns} rows={tableRows} rowKey={(r, i) => r.ds || r.weekday || r.topic_name || i} caption={title} />
        </div>
      )}
      {note && <p className="chart-note">{note}</p>}
    </figure>
  )
}

export function LegendItem({ color, label, dashed = false, band = false }) {
  return (
    <span className="legend-item">
      {band ? (
        <span className="legend-band" style={{ background: color }} aria-hidden="true" />
      ) : (
        <svg width="22" height="10" aria-hidden="true">
          <line
            x1="1"
            y1="5"
            x2="21"
            y2="5"
            stroke={color}
            strokeWidth="2"
            strokeLinecap="round"
            strokeDasharray={dashed ? '5 4' : undefined}
          />
        </svg>
      )}
      {label}
    </span>
  )
}
