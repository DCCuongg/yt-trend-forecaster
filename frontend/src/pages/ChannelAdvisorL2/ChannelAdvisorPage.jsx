import { useState } from 'react'
import Card from '../../components/common/Card'
import { Alert } from '../../components/common/Loading'
import AnalyzeChannelTab from './AnalyzeChannelTab'
import AuditHistoryTab from './AuditHistoryTab'
import NicheRecommendTab from './NicheRecommendTab'

const TABS = [
  { key: 'channel', label: 'Phân tích kênh' },
  { key: 'niche', label: 'Gợi ý ngách theo từ khóa' },
  { key: 'history', label: 'Lịch sử phân tích' },
]

export default function ChannelAdvisorPage() {
  const [tab, setTab] = useState('channel')
  const [openedAudit, setOpenedAudit] = useState(null)

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Tư vấn kênh & ngách chủ đề</h1>
          <p className="muted">
            Đối chiếu nội dung kênh hoặc bộ từ khóa của bạn với các chủ đề thịnh hành trong dữ liệu Gold (TF-IDF + đà tăng trưởng).
          </p>
        </div>
      </div>

      <div className="tabs" role="tablist" aria-label="Chức năng tư vấn">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            className="tab"
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'channel' && <AnalyzeChannelTab initialResult={openedAudit} />}
      {tab === 'niche' && <NicheRecommendTab />}
      {tab === 'history' && (
        <AuditHistoryTab
          onOpen={(audit) => {
            setOpenedAudit(audit)
            setTab('channel')
          }}
        />
      )}

      {tab !== 'history' && (
        <Card padded>
          <Alert tone="info" title="Lưu ý về dữ liệu">
            Khi Backend chưa cấu hình <code>YOUTUBE_API_KEY</code>, hồ sơ kênh là dữ liệu <strong>mô phỏng</strong>{' '}
            (nguồn SIMULATED_FALLBACK). Kết quả được cache 6 giờ; giới hạn 15 lượt/phút.
          </Alert>
        </Card>
      )}
    </div>
  )
}
