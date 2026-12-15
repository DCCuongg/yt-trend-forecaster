import { useState } from 'react'
import Button from '../../components/common/Button'
import Card from '../../components/common/Card'
import FormField from '../../components/common/FormField'
import { Alert } from '../../components/common/Loading'
import { advisorApi, getErrorMessage } from '../../services/api'
import NicheResults from './NicheResults'

const CATEGORIES = [
  'Film & Animation', 'Autos & Vehicles', 'Music', 'Pets & Animals', 'Sports', 'Travel & Events', 'Gaming',
  'People & Blogs', 'Comedy', 'Entertainment', 'News & Politics', 'Howto & Style', 'Education',
  'Science & Technology', 'Nonprofits & Activism',
]

export default function NicheRecommendTab() {
  const [keywords, setKeywords] = useState('')
  const [category, setCategory] = useState('')
  const [topK, setTopK] = useState(5)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  const keywordList = keywords.split(',').map((k) => k.trim()).filter(Boolean)

  const onSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      setResult(await advisorApi.nicheRecommend({ keywords: keywordList, category, top_k: topK }))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="stack">
      <Card title="Gợi ý ngách từ bộ từ khóa" subtitle="Không gọi YouTube API, chỉ so khớp với dữ liệu Gold.">
        <form className="form" onSubmit={onSubmit}>
          <FormField id="niche-keywords" label="Từ khóa (phân tách bằng dấu phẩy)" hint={`${keywordList.length} từ khóa`}>
            <input
              id="niche-keywords"
              className="input"
              value={keywords}
              onChange={(e) => setKeywords(e.target.value)}
              placeholder="minecraft, roblox, gameplay"
            />
          </FormField>
          <div className="form-row">
            <FormField id="niche-category" label="Danh mục ưu tiên">
              <select id="niche-category" className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Không chọn</option>
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </FormField>
            <FormField id="niche-topk" label="Số gợi ý">
              <input
                id="niche-topk"
                type="number"
                className="input"
                min={1}
                max={20}
                value={topK}
                onChange={(e) => setTopK(Math.max(1, Math.min(20, Number(e.target.value) || 5)))}
              />
            </FormField>
          </div>
          <div>
            <Button type="submit" loading={loading} disabled={!keywordList.length}>
              Gợi ý ngách
            </Button>
          </div>
        </form>
        {error && <Alert tone="critical">{error}</Alert>}
      </Card>
      {result && <NicheResults items={result.recommended_niches} />}
    </div>
  )
}
