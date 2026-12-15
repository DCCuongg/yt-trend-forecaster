import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import Button from '../../components/common/Button'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import AuthLayout from '../../components/layout/AuthLayout'
import { useAuth } from '../../hooks/useAuth'
import { getErrorMessage } from '../../services/api'

export default function LoginPage() {
  const { login, sessionExpired } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form, setForm] = useState({ username: '', password: '' })
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const onSubmit = async (e) => {
    e.preventDefault()
    setSubmitting(true)
    setError('')
    try {
      await login(form.username.trim(), form.password)
      navigate(location.state?.from?.pathname || '/reports', { replace: true })
    } catch (err) {
      setError(
        err.response?.status === 401 ? 'Sai tên đăng nhập hoặc mật khẩu.' : getErrorMessage(err),
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Đăng nhập"
      subtitle="Theo dõi và dự báo lượt xem 14 ngày cho các chủ đề thịnh hành."
      footer={
        <>
          Chưa có tài khoản? <Link to="/register">Đăng ký</Link>
        </>
      }
    >
      {sessionExpired && <Alert tone="warning">Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.</Alert>}
      {error && <Alert tone="critical">{error}</Alert>}
      <form className="form" onSubmit={onSubmit} noValidate>
        <FormField id="username" label="Tên đăng nhập">
          <input
            id="username"
            className="input"
            autoComplete="username"
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
            required
            autoFocus
          />
        </FormField>
        <FormField id="password" label="Mật khẩu">
          <input
            id="password"
            type="password"
            className="input"
            autoComplete="current-password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
            required
          />
        </FormField>
        <Button type="submit" loading={submitting} disabled={!form.username || !form.password} className="btn-block">
          Đăng nhập
        </Button>
      </form>
    </AuthLayout>
  )
}
