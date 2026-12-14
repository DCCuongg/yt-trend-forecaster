import { useCallback, useEffect, useRef, useState } from 'react'
import { getErrorMessage, reportsApi } from '../services/api'

const TERMINAL = new Set(['COMPLETED', 'SUCCESS', 'FAILED'])
const MAX_WAIT_MS = 3 * 60 * 1000 // Celery hard limit 120s + biên an toàn

/**
 * Theo dõi tiến độ một MarketResearchItem qua `GET /items/{id}/status/`
 * với chu kỳ do Backend gợi ý (`next_poll_interval_ms`: 1s -> 2s -> 4s).
 */
export function useForecastPolling({ onFinished } = {}) {
  const [job, setJob] = useState(null) // { itemId, status, progress, stage_message, error_message }
  const timerRef = useRef(null)
  const startedAtRef = useRef(0)
  const onFinishedRef = useRef(onFinished)

  useEffect(() => {
    onFinishedRef.current = onFinished
  })

  const stop = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current)
    timerRef.current = null
  }, [])

  useEffect(() => stop, [stop])

  const poll = useCallback(
    async (itemId) => {
      try {
        const st = await reportsApi.getItemStatus(itemId)
        setJob({ itemId, ...st })
        if (TERMINAL.has(st.status)) {
          stop()
          onFinishedRef.current?.(itemId, st)
          return
        }
        if (Date.now() - startedAtRef.current > MAX_WAIT_MS) {
          setJob({
            itemId,
            status: 'STALLED',
            progress: st.progress,
            stage_message:
              'Tác vụ vẫn ở trạng thái chờ sau 3 phút. Có thể Celery worker hoặc Redis chưa chạy.',
          })
          stop()
          return
        }
        const delay = Number(st.next_poll_interval_ms) || 2000
        timerRef.current = setTimeout(() => poll(itemId), delay)
      } catch (err) {
        setJob((prev) => ({ ...prev, itemId, status: 'POLL_ERROR', stage_message: getErrorMessage(err) }))
        stop()
      }
    },
    [stop],
  )

  const start = useCallback(
    (itemId, initialDelayMs = 1000) => {
      stop()
      startedAtRef.current = Date.now()
      setJob({ itemId, status: 'PENDING', progress: 5, stage_message: 'Đã gửi yêu cầu vào hàng đợi…' })
      timerRef.current = setTimeout(() => poll(itemId), initialDelayMs)
    },
    [poll, stop],
  )

  const clear = useCallback(() => {
    stop()
    setJob(null)
  }, [stop])

  return { job, start, clear }
}
