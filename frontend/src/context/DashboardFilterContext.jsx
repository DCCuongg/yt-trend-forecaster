import { useMemo, useState } from 'react'
import { DashboardFilterContext } from './contexts'

/**
 * Bộ lọc dùng chung giữa các trang Dashboard:
 * - topicType: lọc CATEGORY / TAG trong danh mục chủ đề
 * - historicalDays: số ngày lịch sử ghép trước mốc dự báo (Backend tối đa 90)
 * - granularity: auto | daily | weekly cho endpoint /series/
 */
export function DashboardFilterProvider({ children }) {
  const [topicType, setTopicType] = useState('')
  const [historicalDays, setHistoricalDays] = useState(90)
  const [granularity, setGranularity] = useState('auto')

  const value = useMemo(
    () => ({ topicType, setTopicType, historicalDays, setHistoricalDays, granularity, setGranularity }),
    [topicType, historicalDays, granularity],
  )
  return <DashboardFilterContext.Provider value={value}>{children}</DashboardFilterContext.Provider>
}
