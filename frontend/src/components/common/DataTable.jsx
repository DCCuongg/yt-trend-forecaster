/**
 * Bảng dữ liệu đơn giản.
 * columns: [{ key, header, render?(row), align?: 'left' | 'right' }]
 */
export default function DataTable({ columns, rows, rowKey = 'id', onRowClick, activeKey, caption, emptyText = 'Không có dữ liệu.' }) {
  if (!rows?.length) return <p className="muted table-empty">{emptyText}</p>
  return (
    <div className="table-wrap">
      <table className="table">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.align === 'right' ? 'num' : undefined} scope="col">
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => {
            const key = typeof rowKey === 'function' ? rowKey(row, idx) : row[rowKey] ?? idx
            return (
              <tr
                key={key}
                className={`${onRowClick ? 'clickable' : ''} ${activeKey === key ? 'active' : ''}`.trim() || undefined}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                tabIndex={onRowClick ? 0 : undefined}
                onKeyDown={
                  onRowClick
                    ? (e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          onRowClick(row)
                        }
                      }
                    : undefined
                }
              >
                {columns.map((c) => (
                  <td key={c.key} className={c.align === 'right' ? 'num' : undefined}>
                    {c.render ? c.render(row) : row[c.key]}
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
