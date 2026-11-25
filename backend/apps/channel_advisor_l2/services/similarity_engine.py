from collections import Counter
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from core.policies.policy_loader import get_policies
from apps.reports_l1.services.model_registry import ModelRegistry

logger = logging.getLogger(__name__)

# Tập hư từ (stopwords) cơ bản tiếng Anh & tiếng Việt để lọc nhiễu khi trích xuất từ khóa tiêu đề
BASIC_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "your", "have", "are",
    "was", "were", "will", "what", "when", "where", "who", "why", "how", "all",
    "new", "best", "top", "full", "live", "official", "video", "videos", "hd",
    "4k", "2024", "2025", "2026", "episode", "part", "ep", "vs", "ft", "feat",
    "của", "và", "các", "những", "cho", "với", "trong", "khi", "này", "đó",
    "là", "có", "được", "một", "như", "tập", "phần", "mới", "nhất",
}

TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9\u00C0-\u1EF9]{2,}")


class NicheSimilarityEngine:
    """
    Bộ máy gợi ý ngách chủ đề thịnh hành (Level 2):
    - Dùng TF-IDF & Cosine Similarity đối chiếu nội dung kênh / từ khóa đầu vào
      với toàn bộ 116 chủ đề (CATEGORY & TAG) trong Gold Dataset trên RAM.
    - Kết hợp hệ số tăng trưởng thực tế (7-day vs 30-day momentum từ `ModelRegistry`)
      để đề xuất các ngách vừa khớp chuyên môn kênh vừa có đà bùng nổ lượt xem.
    """

    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()
        self.policies = get_policies()
        self.default_top_k = int(self.policies.get("channel_advisor_policy.top_niche_recommendations", 5))

    @staticmethod
    def _tokenize_clean(text: str) -> List[str]:
        if not text:
            return []
        raw_tokens = TOKEN_PATTERN.findall(text.lower())
        return [tok for tok in raw_tokens if tok not in BASIC_STOPWORDS and not tok.isdigit()]

    def extract_channel_keywords(
        self,
        channel_profile: Dict[str, Any],
        max_keywords: int = 12,
    ) -> List[Dict[str, Any]]:
        """
        Trích xuất danh sách từ khóa trọng tâm từ tags, tiêu đề video gần nhất và mô tả kênh.
        Ưu tiên trọng số cao cho `tags` gốc của video (x3), tiêu đề video (x2), và tên/mô tả kênh (x1).
        """
        weighted_counts: Counter = Counter()

        for token in self._tokenize_clean(channel_profile.get("channel_title", "")):
            weighted_counts[token] += 2
        for token in self._tokenize_clean(channel_profile.get("description", "")):
            weighted_counts[token] += 1

        for vid in channel_profile.get("recent_videos") or []:
            # Tags gốc của creator mang tín hiệu ngách rõ nhất
            for tag in vid.get("tags") or []:
                clean_tag = str(tag).strip().lower()
                if 2 <= len(clean_tag) <= 35 and clean_tag not in BASIC_STOPWORDS:
                    weighted_counts[clean_tag] += 3
                for sub_tok in self._tokenize_clean(clean_tag):
                    if sub_tok != clean_tag:
                        weighted_counts[sub_tok] += 1

            # Tiêu đề video
            for tok in self._tokenize_clean(vid.get("title", "")):
                weighted_counts[tok] += 2

            # Danh mục video
            cat_name = str(vid.get("category_name", "")).strip().lower()
            if cat_name:
                weighted_counts[cat_name] += 2

        total_score = sum(weighted_counts.values()) or 1
        results = []
        for kw, score in weighted_counts.most_common(max_keywords):
            results.append(
                {
                    "keyword": kw,
                    "weight": int(score),
                    "relevance_ratio": round(score / total_score, 4),
                }
            )
        return results

    def _compute_topic_momentum(self, topic_name: str) -> Dict[str, Any]:
        """
        Tính tốc độ tăng trưởng & trạng thái xu hướng từ In-Memory Gold Parquet Index (O(1)).
        """
        ts_idx = self.registry.get_topic_index(topic_name)
        if not ts_idx or not ts_idx.total_views:
            return {
                "momentum_pct": 0.0,
                "trend_direction": "STABLE",
                "recent_7d_avg_views": 0,
                "baseline_30d_avg_views": 0,
                "avg_engagement_rate": 0.0,
                "latest_date": None,
            }

        views = np.asarray(ts_idx.total_views, dtype=np.float64)
        r7 = float(np.mean(views[-7:])) if len(views) >= 7 else float(np.mean(views))
        r30 = float(np.mean(views[-30:])) if len(views) >= 30 else float(np.mean(views))
        momentum_pct = round(((r7 - r30) / r30) * 100.0, 2) if r30 > 0 else 0.0

        if momentum_pct >= 12.0:
            direction = "RISING"
        elif momentum_pct <= -12.0:
            direction = "COOLING"
        else:
            direction = "STABLE"

        avg_eng = round(float(np.mean(ts_idx.engagement_rate[-30:])), 6) if ts_idx.engagement_rate else 0.0

        return {
            "momentum_pct": momentum_pct,
            "trend_direction": direction,
            "recent_7d_avg_views": int(round(r7)),
            "baseline_30d_avg_views": int(round(r30)),
            "avg_engagement_rate": avg_eng,
            "latest_date": ts_idx.dates[-1] if ts_idx.dates else None,
        }

    def _build_corpus_documents(self, topics_catalog: List[Dict[str, Any]]) -> List[str]:
        docs: List[str] = []
        for item in topics_catalog:
            t_name = str(item["topic_name"])
            t_type = str(item.get("topic_type", ""))
            # Mở rộng từ đồng nghĩa/tách dấu `&` (vd: "Autos & Vehicles" -> "autos vehicles cars")
            normalized = t_name.replace("&", " ").replace("-", " ")
            docs.append(f"{t_name} {normalized} {t_type}".lower())
        return docs

    def recommend_from_query_text(
        self,
        query_text: str,
        preferred_categories: Optional[List[str]] = None,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        limit = max(1, min(int(top_k or self.default_top_k), 20))
        topics_catalog = self.registry.list_topics()
        if not topics_catalog:
            return []

        corpus_docs = self._build_corpus_documents(topics_catalog)
        clean_query = (query_text or "").strip().lower()
        if not clean_query:
            clean_query = "entertainment gaming music trending"

        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            analyzer="char_wb" if len(clean_query) < 5 else "word",
            min_df=1,
        )
        try:
            tfidf_matrix = vectorizer.fit_transform(corpus_docs + [clean_query])
            sim_scores = cosine_similarity(tfidf_matrix[-1], tfidf_matrix[:-1]).flatten()
        except ValueError:
            # Fallback khi chuỗi truy vấn chỉ chứa ký tự đặc biệt
            sim_scores = np.zeros(len(topics_catalog), dtype=np.float64)

        preferred_lower = {c.strip().lower() for c in (preferred_categories or []) if c}

        scored_candidates: List[Dict[str, Any]] = []
        for idx, topic_meta in enumerate(topics_catalog):
            t_name = topic_meta["topic_name"]
            t_type = topic_meta["topic_type"]
            cos_sim = float(sim_scores[idx])

            # Thưởng nhẹ nếu khớp trực tiếp tên chủ đề hoặc danh mục của kênh
            if t_name.lower() in clean_query:
                cos_sim = max(cos_sim, 0.85)
            elif t_name.lower() in preferred_lower:
                cos_sim = max(cos_sim, 0.65)

            momentum_info = self._compute_topic_momentum(t_name)
            # Chuẩn hóa momentum (-30%..+30%) về thang [0, 1] để kết hợp với Cosine Similarity
            norm_momentum = min(1.0, max(0.0, (momentum_info["momentum_pct"] + 30.0) / 60.0))

            # Điểm tổng hợp: 75% độ tương đồng nội dung TF-IDF + 25% đà tăng trưởng thị trường
            composite_score = round(((0.75 * cos_sim) + (0.25 * norm_momentum)) * 100.0, 2)

            scored_candidates.append(
                {
                    "topic_name": t_name,
                    "topic_type": t_type,
                    "similarity_score": round(cos_sim * 100.0, 2),
                    "match_score": composite_score,
                    "trend_direction": momentum_info["trend_direction"],
                    "momentum_pct": momentum_info["momentum_pct"],
                    "recent_7d_avg_views": momentum_info["recent_7d_avg_views"],
                    "baseline_30d_avg_views": momentum_info["baseline_30d_avg_views"],
                    "avg_engagement_rate": momentum_info["avg_engagement_rate"],
                    "latest_date": momentum_info["latest_date"],
                    "forecast_ready": True,
                }
            )

        scored_candidates.sort(
            key=lambda x: (x["similarity_score"] > 0, x["match_score"], x["recent_7d_avg_views"]),
            reverse=True,
        )
        return scored_candidates[:limit]

    def recommend_for_channel(
        self,
        channel_profile: Dict[str, Any],
        top_k: Optional[int] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
        """
        Phân tích toàn diện hồ sơ kênh YouTube:
        1. Trích xuất từ khóa TF-IDF từ tiêu đề, tags và mô tả kênh.
        2. Tìm Top N ngách chủ đề phù hợp nhất trong 116 chủ đề Gold.
        3. Tổng hợp các KPI hiệu suất hiện tại của kênh.
        """
        keywords = self.extract_channel_keywords(channel_profile, max_keywords=12)
        recent_videos = channel_profile.get("recent_videos") or []

        categories = [v.get("category_name", "") for v in recent_videos if v.get("category_name")]
        dominant_category = Counter(categories).most_common(1)[0][0] if categories else "Entertainment"

        query_parts = [channel_profile.get("channel_title", "")]
        query_parts.extend([kw["keyword"] for kw in keywords])
        query_parts.extend(categories)
        query_text = " ".join(query_parts)

        recommendations = self.recommend_from_query_text(
            query_text=query_text,
            preferred_categories=list(set(categories)),
            top_k=top_k,
        )

        # Tính toán chỉ số hiệu suất trung bình từ các video gần đây
        if recent_videos:
            avg_views = int(round(float(np.mean([v.get("views", 0) for v in recent_videos]))))
            avg_likes = int(round(float(np.mean([v.get("likes", 0) for v in recent_videos]))))
            avg_comments = int(round(float(np.mean([v.get("comments", 0) for v in recent_videos]))))
            eng_rates = [
                (v.get("likes", 0) + v.get("comments", 0)) / v["views"]
                for v in recent_videos
                if v.get("views", 0) > 0
            ]
            avg_eng_rate = round(float(np.mean(eng_rates)), 6) if eng_rates else 0.0
        else:
            avg_views = 0
            avg_likes = 0
            avg_comments = 0
            avg_eng_rate = 0.0

        summary = {
            "analyzed_videos_count": len(recent_videos),
            "dominant_category": dominant_category,
            "avg_recent_views": avg_views,
            "avg_recent_likes": avg_likes,
            "avg_recent_comments": avg_comments,
            "avg_engagement_rate": avg_eng_rate,
            "top_recommended_topic": recommendations[0]["topic_name"] if recommendations else None,
        }

        return keywords, recommendations, summary