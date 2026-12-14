import { useState } from 'react'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import { USER_ROLES } from '../../constants'
import { useAuth } from '../../hooks/useAuth'
import { authApi, getErrorMessage, getFieldErrors } from '../../services/api'
import { formatNumber } from '../../utils/format'

export default function ProfilePage() {
  const { user, setUser } = useAuth()
  const [form, setForm] = useState({
    first_name: user?.first_name || '',
    last_name: user?.last_name || '',
    email: user?.email || '',
    avatar_url: user?.avatar_url || '',
  })
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})

  if (!user) return null
  const roleLabel = USER_ROLES.find((r) => r.value === user.role)?.label || user.role
  const usedPct = user.prediction_quota ? Math.round((user.used_quota / user.prediction_quota) * 100) : 0

  const onSubmit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setMessage(null)
    setFieldErrors({})
    try {
      const updated = await authApi.updateProfile({ ...form, avatar_url: form.avatar_url || null })
      setUser(updated)
      setMessage({ tone: 'good', text: 'Đã lưu thông tin tài khoản.' })
    } catch (err) {
      setFieldErrors(getFieldErrors(err))
      setMessage({ tone: 'critical', text: getErrorMessage(err) })
    } finally {
      setSaving(false)
    }
  }

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Tài khoản</h1>
          <p className="muted">
            {user.username} · {roleLabel}
          </p>
        </div>
      </div>

      <div className="stat-grid">
        <StatTile label="Hạn mức dự báo" value={formatNumber(user.prediction_quota)} />
        <StatTile label="Đã dùng" value={formatNumber(user.used_quota)} hint={`${usedPct}% hạn mức`} />
        <StatTile label="Còn lại" value={formatNumber(user.remaining_quota)} hint="Lượt lỗi sẽ được hoàn trả tự động" />
      </div>

      <Card title="Thông tin cá nhân">
        {message && <Alert tone={message.tone}>{message.text}</Alert>}
        <form className="form form-narrow" onSubmit={onSubmit}>
          <div className="form-row">
            <FormField id="last_name" label="Họ" error={fieldErrors.last_name}>
              <input id="last_name" className="input" value={form.last_name} onChange={set('last_name')} />
            </FormField>
            <FormField id="first_name" label="Tên" error={fieldErrors.first_name}>
              <input id="first_name" className="input" value={form.first_name} onChange={set('first_name')} />
            </FormField>
          </div>
          <FormField id="email" label="Email" error={fieldErrors.email}>
            <input id="email" type="email" className="input" value={form.email} onChange={set('email')} />
          </FormField>
          <FormField id="avatar_url" label="Ảnh đại diện (URL)" error={fieldErrors.avatar_url}>
            <input id="avatar_url" type="url" className="input" value={form.avatar_url} onChange={set('avatar_url')} />
          </FormField>
          <div>
            <Button type="submit" loading={saving}>
              Lưu thay đổi
            </Button>
          </div>
        </form>
      </Card>
    </div>
  )
}
