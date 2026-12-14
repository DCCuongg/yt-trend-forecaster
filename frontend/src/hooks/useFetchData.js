import { useCallback, useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '../services/api'

/**
 * Gọi một hàm bất đồng bộ trả về dữ liệu, quản lý loading / error / reload.
 * `deps` (giá trị nguyên thủy: số, chuỗi) quyết định khi nào gọi lại; `enabled=false` để tạm hoãn.
 * Dữ liệu cũ được giữ trong lúc tải lại để giao diện không bị nháy.
 */
export function useFetchData(fetcher, deps = [], { enabled = true } = {}) {
  const key = JSON.stringify(deps)
  const [state, setState] = useState({ key: null, data: null, error: null })
  const fetcherRef = useRef(fetcher)
  const keyRef = useRef(key)

  useEffect(() => {
    fetcherRef.current = fetcher
    keyRef.current = key
  })

  useEffect(() => {
    if (!enabled) return undefined
    let cancelled = false
    fetcherRef
      .current()
      .then((data) => {
        if (!cancelled) setState({ key, data, error: null })
      })
      .catch((err) => {
        if (!cancelled) setState((s) => ({ ...s, key, error: getErrorMessage(err) }))
      })
    return () => {
      // Bỏ qua kết quả của request cũ khi deps đổi hoặc component unmount.
      cancelled = true
    }
  }, [key, enabled])

  /** Tải lại ngay với deps hiện tại; trả về Promise để có thể `await reload()`. */
  const reload = useCallback(async () => {
    try {
      const data = await fetcherRef.current()
      setState({ key: keyRef.current, data, error: null })
      return data
    } catch (err) {
      setState((s) => ({ ...s, key: keyRef.current, error: getErrorMessage(err) }))
      return null
    }
  }, [])

  const setData = useCallback((data) => setState((s) => ({ ...s, data })), [])

  return {
    data: state.data,
    error: state.key === key ? state.error : null,
    loading: enabled && state.key !== key,
    setData,
    reload,
  }
}
