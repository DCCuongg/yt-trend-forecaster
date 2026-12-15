import { useMemo, useState } from 'react'
import Button from '../../components/common/Button'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import { MODEL_TYPES, modelInfo } from '../../constants'
import { useFetchData } from '../../hooks/useFetchData'
import { reportsApi } from '../../services/api'
import { addDays, formatDate } from '../../utils/format'

/**
 * Form tạo lệnh dự báo. Kiểm tra sớm ở giao diện theo luật của từng model (xem MODEL_TYPES);
 * Backend vẫn kiểm tra lại (độ phủ dữ liệu, chủ đề còn hoạt động...) và trả lỗi 400 theo từng trường.
 */
export default function NewForecastForm({ reportId, onSubmit, submitting, disabled }) {
  const { data: topicsData, loading: topicsLoading, error: topicsError } = useFetchData(() => reportsApi.listTopics(), [])
  const [topicInput, setTopicInput] = useState('')
  const [targetDate, setTargetDate] = useState('')
  const [modelType, setModelType] = useState('LGBM_14DAY')
  // Chỉ cho chọn model đã được publish cùng metadata đánh giá chung. LightGBM là model mặc định của backend.
  const { data: comparison, loading: modelsLoading, error: modelsError } = useFetchData(
    () => reportsApi.modelComparison(), [],
  )
  const deployed = (m) => {
    if (!m.available) return false
    if (m.value === 'LGBM_14DAY') return true
    return Boolean(comparison?.results?.find((r) => r.model_type === m.value)?.available)
  }
  const [horizon, setHorizon] = useState(14)
  const [forceRefresh, setForceRefresh] = useState(false)
  const [touched, setTouched] = useState(false)

  const topics = useMemo(() => topicsData?.results || [], [topicsData])
  const selectedTopic = useMemo(
    () => topics.find((t) => t.topic_name.toLowerCase() === topicInput.trim().toLowerCase()),
    [topics, topicInput],
  )
  // Ngày dữ liệu Gold cuối cùng (mọi chủ đề)
  const dataEnd = useMemo(() => topics.reduce((acc, t) => (t.max_date > acc ? t.max_date : acc), ''), [topics])
  const model = modelInfo(modelType)
  const direct = model?.kind === 'direct'

  const minDate = selectedTopic ? addDays(selectedTopic.min_date, model.minHistoryDays) : undefined
  // LightGBM: ngày ngay sau dữ liệu cuối của chủ đề. N-BEATSx/TFT: ngày sau dữ liệu Gold cuối.
  const nextDay = selectedTopic ? addDays(direct ? dataEnd : selectedTopic.max_date, 1) : undefined
  const maxDate = direct && dataEnd ? addDays(dataEnd, 1 + model.maxHorizon - Number(horizon)) : undefined
  const effectiveDate = targetDate || nextDay || ''
  const gapDays =
    selectedTopic && effectiveDate > nextDay
      ? Math.round((Date.parse(effectiveDate) - Date.parse(nextDay)) / 86400000)
      : 0

  const topicError = touched && topicInput && !selectedTopic ? 'Chủ đề không có trong dữ liệu Gold. Hãy chọn từ danh sách gợi ý.' : ''
  const dateError = selectedTopic && effectiveDate && effectiveDate < minDate
    ? `${model.short} cần ít nhất ${model.minHistoryDays} ngày lịch sử: chọn từ ${formatDate(minDate)} trở đi.`
    : ''
  let gapError = ''
  if (selectedTopic && direct) {
    const origin = effectiveDate < nextDay ? effectiveDate : nextDay
    if (maxDate && effectiveDate > maxDate) {
      gapError = `${model.short} dự báo trực tiếp ${model.maxHorizon} ngày từ ${formatDate(nextDay)} (sau dữ liệu cuối), không nối qua khoảng trống: với ${horizon} ngày, chọn đến ${formatDate(maxDate)}.`
    } else if (addDays(selectedTopic.max_date, 1) < origin) {
      gapError = `'${selectedTopic.topic_name}' ngừng có dữ liệu từ sau ${formatDate(selectedTopic.max_date)}; ${model.short} chỉ dự báo chủ đề còn hoạt động ở ngày trước mốc. Hãy chọn mốc sớm hơn hoặc dùng LightGBM.`
    }
  } else if (gapDays > model.maxGapDays) {
    gapError = `Mốc cách ngày dữ liệu cuối ${gapDays} ngày, vượt giới hạn ${model.maxGapDays} ngày.`
  }
  const canSubmit = Boolean(selectedTopic && effectiveDate && !dateError && !gapError && model && deployed(model) && !disabled)

  const handleSubmit = (e) => {
    e.preventDefault()
    setTouched(true)
    if (!canSubmit) return
    onSubmit({
      report: Number(reportId),
      topic_name: selectedTopic.topic_name,
      target_date: effectiveDate,
      model_type: modelType,
      horizon_days: Number(horizon),
      force_refresh: forceRefresh,
    })
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      {topicsError && <Alert tone="critical">Không tải được danh mục chủ đề: {topicsError}</Alert>}
      {modelsError && (
        <Alert tone="warning">
          Chưa kiểm tra được model nào đã publish. LightGBM vẫn dùng được; các model còn lại chỉ bật sau khi tải được
          trạng thái đánh giá từ Backend.
        </Alert>
      )}
      <FormField
        id="topic"
        label="Chủ đề / từ khóa"
        error={topicError}
        hint={
          selectedTopic
            ? `${selectedTopic.topic_type} · dữ liệu ${formatDate(selectedTopic.min_date)} → ${formatDate(selectedTopic.max_date)}`
            : topicsLoading
              ? 'Đang tải danh mục chủ đề…'
              : `${topics.length} chủ đề có sẵn`
        }
      >
        <input
          id="topic"
          className="input"
          list="topic-options"
          placeholder="Gõ để tìm: Gaming, roblox, music…"
          value={topicInput}
          onChange={(e) => {
            setTopicInput(e.target.value)
            setTargetDate('')
          }}
          onBlur={() => setTouched(true)}
          autoComplete="off"
          aria-invalid={Boolean(topicError) || undefined}
        />
        <datalist id="topic-options">
          {topics.map((t) => (
            <option key={`${t.topic_type}:${t.topic_name}`} value={t.topic_name}>
              {t.topic_type}
            </option>
          ))}
        </datalist>
      </FormField>

      <div className="form-row">
        <FormField
          id="target-date"
          label="Ngày bắt đầu dự báo"
          error={dateError || gapError}
          hint={nextDay ? `Mặc định: ngày ngay sau dữ liệu cuối (${formatDate(nextDay)})` : undefined}
        >
          <input
            id="target-date"
            type="date"
            className="input"
            value={effectiveDate}
            min={minDate}
            max={maxDate}
            onChange={(e) => setTargetDate(e.target.value)}
            disabled={!selectedTopic}
          />
        </FormField>
        <FormField id="horizon" label="Số ngày dự báo" hint={`Tối đa ${model?.maxHorizon} ngày với model này`}>
          <input
            id="horizon"
            type="number"
            className="input"
            min={1}
            max={model?.maxHorizon || 14}
            value={horizon}
            onChange={(e) => setHorizon(Math.max(1, Math.min(model?.maxHorizon || 14, Number(e.target.value) || 1)))}
          />
        </FormField>
      </div>

      <FormField id="model" label="Mô hình">
        <select
          id="model"
          className="input"
          value={modelType}
          onChange={(e) => {
            setModelType(e.target.value)
            setTargetDate('')
          }}
        >
          {MODEL_TYPES.map((m) => (
            <option key={m.value} value={m.value} disabled={!deployed(m)}>
              {m.label}
              {deployed(m) ? '' : modelsLoading ? ' (đang kiểm tra)' : ' (chưa publish)'}
            </option>
          ))}
        </select>
      </FormField>

      {direct && (
        <p className="muted small">
          {model.short} dự báo cả {model.maxHorizon} ngày trong một lần chạy từ ngày sau dữ liệu cuối, và chỉ nhận chủ đề có
          ≥ {model.minHistoryDays} ngày lịch sử, phủ ≥ 90% (như lúc đánh giá trong notebook {model.notebook}).
        </p>
      )}

      {direct && gapDays > 0 && !gapError && (
        <Alert tone="info">
          Model chạy từ {formatDate(nextDay)} và lấy {horizon} ngày từ {formatDate(effectiveDate)} (ngày thứ {gapDays + 1}–
          {gapDays + Number(horizon)} của lần dự báo 14 ngày).
        </Alert>
      )}

      {!direct && gapDays > 0 && !gapError && (
        <Alert tone="warning">
          Mốc dự báo cách ngày dữ liệu cuối {gapDays} ngày. Model sẽ dự báo đệ quy qua {gapDays} ngày trống này
          trước khi tới mốc bạn chọn, nên sai số lớn hơn dự báo ngay sau dữ liệu cuối.
        </Alert>
      )}

      <label className="checkbox">
        <input type="checkbox" checked={forceRefresh} onChange={(e) => setForceRefresh(e.target.checked)} />
        Bỏ qua cache, chạy lại model
      </label>

      <Button type="submit" loading={submitting} disabled={!canSubmit}>
        Chạy dự báo (dùng 1 lượt quota)
      </Button>
    </form>
  )
}
