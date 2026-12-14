import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import Button from '../../components/common/Button'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import AuthLayout from '../../components/layout/AuthLayout'
import { USER_ROLES } from '../../constants'
import { useAuth } from '../../hooks/useAuth'
import { getErrorMessage, getFieldErrors } from '../../services/api'

const EMPTY = {
  username: '',
  email: '',
  first_name: '',
  last_name: '',
  password: '',
  password_confirm: '',
  role: 'CREATOR',
}

export default function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState(EMPTY)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  const onSubmit = async (e) => {
    e.preventDefault()
    if (form.password !== form.password_confirm) {
      setFieldErrors({ password_confirm: 'Mật khẩu xác nhận không trùng khớp.' })
      return
    }
    setSubmitting(true)
    setError('')
    setFieldErrors({})
    try {
      await register({ ...form, username: form.username.trim(), email: form.email.trim() })
      navigate('/reports', { replace: true })
    } catch (err) {
      const fields = getFieldErrors(err)
      setFieldErrors(fields)
      if (!Object.keys(fields).length) setError(getErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  const input = (id, label, props = {}) => (
    <FormField id={id} label={label} error={fieldErrors[id]} hint={props.hint}>
      <input
        id={id}
        className="input"
        value={form[id]}
        onChange={set(id)}
        aria-invalid={Boolean(fieldErrors[id]) || undefined}
        aria-describedby={fieldErrors[id] ? `${id}-error` : undefined}
        {...props.inputProps}
      />
    </FormField>
  )

  return (
    <AuthLayout
      title="Tạo tài khoản"
      subtitle="Mỗi tài khoản có 100 lượt dự báo mặc định."
      footer={
        <>
          Đã có tài khoản? <Link to="/login">Đăng nhập</Link>
        </>
      }
    >
      {error && <Alert tone="critical">{error}</Alert>}
      <form className="form" onSubmit={onSubmit} noValidate>
        {input('username', 'Tên đăng nhập', { inputProps: { autoComplete: 'username', required: true, autoFocus: true } })}
        {input('email', 'Email', { inputProps: { type: 'email', autoComplete: 'email' } })}
        <div className="form-row">
          {input('last_name', 'Họ', { inputProps: { autoComplete: 'family-name' } })}
          {input('first_name', 'Tên', { inputProps: { autoComplete: 'given-name' } })}
        </div>
        <FormField id="role" label="Vai trò" error={fieldErrors.role}>
          <select id="role" className="input" value={form.role} onChange={set('role')}>
            {USER_ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </FormField>
        {input('password', 'Mật khẩu', {
          hint: 'Tối thiểu 8 ký tự, không quá phổ biến và không toàn số.',
          inputProps: { type: 'password', autoComplete: 'new-password', required: true },
        })}
        {input('password_confirm', 'Nhập lại mật khẩu', {
          inputProps: { type: 'password', autoComplete: 'new-password', required: true },
        })}
        <Button
          type="submit"
          loading={submitting}
          disabled={!form.username || !form.password || !form.password_confirm}
          className="btn-block"
        >
          Đăng ký
        </Button>
      </form>
    </AuthLayout>
  )
}
