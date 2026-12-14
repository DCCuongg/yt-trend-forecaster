/** Nhãn + control + lỗi/ghi chú, liên kết bằng id để trình đọc màn hình đọc đúng. */
export default function FormField({ id, label, error, hint, children }) {
  return (
    <div className={`field ${error ? 'field-error' : ''}`.trim()}>
      <label htmlFor={id}>{label}</label>
      {children}
      {error ? (
        <p className="field-msg error" id={`${id}-error`}>
          {error}
        </p>
      ) : (
        hint && <p className="field-msg">{hint}</p>
      )}
    </div>
  )
}
