import { useState } from 'react'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import StatTile from '../../components/common/StatTile'
import { advisorApi, getErrorMessage } from '../../services/api'
import { formatNumber, formatPercent } from '../../utils/format'
import NicheResults from './NicheResults'

const SOURCE_LABEL = {
  YOUTUBE_API_V3: { text: 'YouTube Data API v3', tone: 'good' },
  SIMULATED_FALLBACK: { text: 'Dữ liệu mô phỏng (chưa có API key)', tone: 'warning' },
  REDIS_CACHE: { text: 'Bộ nhớ đệm Redis', tone: 'info' },
}

export default function AnalyzeChannelTab({ initialResult }) {
  const [channelUrl, setChannelUrl] = useState('')
  const [topK, setTopK] = useState(5)
  const [forceRefresh, setForceRefresh] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(initialResult)

  const onSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const data = await advisorApi.analyzeChannel({ channel_url: channelUrl.trim(), top_k: topK, force_refresh: forceRefresh })
      setResult(data)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  const summary = result?.analysis_summary || {}
  const source = SOURCE_LABEL[result?.cache_hit ? 'REDIS_CACHE' : result?.data_source]

  return (
    <div className="stack">
      <Card title="Phân tích kênh YouTube">
        <form className="form form-inline" onSubmit={onSubmit}>
          <FormField id="channel-url" label="URL kênh, @handle hoặc Channel ID" hint="VD: https://www.youtube.com/@tenkenh hoặc UCxxxxxxxxxxxxxxxxxxxxxx">
            <input
              id="channel-url"
              className="input"
              value={channelUrl}
              onChange={(e) => setChannelUrl(e.target.value)}
              placeholder="https://www.youtube.com/@..."
              required
            />
          </FormField>
          <FormField id="channel-topk" label="Số ngách gợi ý">
            <input
              id="channel-topk"
              type="number"
              className="input input-narrow"
              min={1}
              max={20}
              value={topK}
              onChange={(e) => setTopK(Math.max(1, Math.min(20, Number(e.target.value) || 5)))}
            />
          </FormField>
          <div className="form-actions">
            <label className="checkbox">
              <input type="checkbox" checked={forceRefresh} onChange={(e) => setForceRefresh(e.target.checked)} />
              Bỏ qua cache
            </label>
            <Button type="submit" loading={loading} disabled={!channelUrl.trim()}>
              Phân tích
            </Button>
          </div>
        </form>
        {error && <Alert tone="critical">{error}</Alert>}
      </Card>

      {result && (
        <>
          <Card
            title={result.channel_title || result.channel_url}
            subtitle={result.channel_url}
            actions={source && <span className={`badge badge-${source.tone}`}>{source.text}</span>}
          >
            {result.description && <p className="muted clamp-2">{result.description}</p>}
            <div className="stat-grid">
              <StatTile label="Người đăng ký" value={formatNumber(result.subscriber_count, { compact: true })} />
              <StatTile label="Tổng lượt xem kênh" value={formatNumber(result.view_count, { compact: true })} />
              <StatTile label="Số video" value={formatNumber(result.video_count)} />
              <StatTile
                label="Tương tác TB video gần đây"
                value={formatPercent((summary.avg_engagement_rate || 0) * 100, { digits: 2 })}
                hint={`${summary.analyzed_videos_count ?? 0} video · danh mục chính: ${summary.dominant_category || '—'}`}
              />
            </div>

            {result.extracted_keywords?.length > 0 && (
              <div>
                <h3 className="section-title">Từ khóa trọng tâm của kênh</h3>
                <div className="chip-list">
                  {result.extracted_keywords.map((k) => (
                    <span key={k.keyword} className="chip" title={`Trọng số ${k.weight} · ${formatPercent(k.relevance_ratio * 100)}`}>
                      {k.keyword}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </Card>

          <NicheResults items={result.recommended_niches} />
        </>
      )}
    </div>
  )
}
