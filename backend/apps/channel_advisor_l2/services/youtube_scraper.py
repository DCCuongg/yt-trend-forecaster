import ipaddress
import logging
import re
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from django.conf import settings
import requests

from core.policies.policy_loader import get_policies

logger = logging.getLogger(__name__)

ALLOWED_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
CHANNEL_ID_PATTERN = re.compile(r"^UC[a-zA-Z0-9_-]{22}$")
HANDLE_PATTERN = re.compile(r"^@[a-zA-Z0-9._-]{3,30}$")
CUSTOM_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{3,50}$")

# Bảng ánh xạ YouTube categoryId tiêu chuẩn sang tên Category trong Gold Dataset
YOUTUBE_CATEGORY_MAP: Dict[str, str] = {
    "1": "Film & Animation",
    "2": "Autos & Vehicles",
    "10": "Music",
    "15": "Pets & Animals",
    "17": "Sports",
    "19": "Travel & Events",
    "20": "Gaming",
    "22": "People & Blogs",
    "23": "Comedy",
    "24": "Entertainment",
    "25": "News & Politics",
    "26": "Howto & Style",
    "27": "Education",
    "28": "Science & Technology",
    "29": "Nonprofits & Activism",
}


class YouTubeScraperError(Exception):
    """Ngoại lệ nghiệp vụ khi validate URL/Channel ID hoặc gọi YouTube Data API v3."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def parse_and_validate_channel_input(raw_input: str) -> Tuple[str, str, str]:
    """
    Kiểm tra tính hợp lệ & chống SSRF nghiêm ngặt cho đầu vào kênh YouTube.
    Chấp nhận:
      - `https://www.youtube.com/@handle`
      - `https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx`
      - `https://www.youtube.com/c/CustomName` hoặc `/user/Username`
      - Trực tiếp `@handle` hoặc Channel ID `UCxxxxxxxxxxxxxxxxxxxxxx`
    Trả về `(identifier_type, identifier_value, canonical_url)`:
      - `identifier_type`: `"id"` | `"forHandle"` | `"forUsername"`
    """
    if not raw_input or not isinstance(raw_input, str):
        raise YouTubeScraperError("Đường dẫn hoặc mã kênh YouTube không được để trống.", status_code=400)

    cleaned = raw_input.strip()
    if len(cleaned) > 500:
        raise YouTubeScraperError("Đường dẫn kênh vượt quá độ dài tối đa 500 ký tự.", status_code=400)

    # Trường hợp 1: Người dùng truyền trực tiếp Channel ID (`UC...`)
    if CHANNEL_ID_PATTERN.match(cleaned):
        return "id", cleaned, f"https://www.youtube.com/channel/{cleaned}"

    # Trường hợp 2: Người dùng truyền trực tiếp Handle (`@tenkenh`)
    if HANDLE_PATTERN.match(cleaned):
        return "forHandle", cleaned, f"https://www.youtube.com/{cleaned}"

    # Trường hợp 3: Chuỗi URL đầy đủ -> kiểm tra chống SSRF
    candidate_url = cleaned if "://" in cleaned else f"https://{cleaned}"
    parsed = urlparse(candidate_url)

    if parsed.scheme not in {"http", "https"}:
        raise YouTubeScraperError("Giao thức URL không hợp lệ (chỉ chấp nhận HTTPS).", status_code=400)

    if parsed.username or parsed.password or parsed.port is not None:
        raise YouTubeScraperError("URL chứa thông tin xác thực hoặc cổng tùy chỉnh không hợp lệ.", status_code=400)

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost":
        raise YouTubeScraperError("Tên miền không hợp lệ. Chỉ chấp nhận URL từ youtube.com.", status_code=400)

    # Chặn tuyệt đối địa chỉ IP (IPv4 / IPv6 nội bộ hoặc công cộng) để chống SSRF
    try:
        ipaddress.ip_address(hostname)
        raise YouTubeScraperError("Không cho phép truy cập trực tiếp qua địa chỉ IP.", status_code=400)
    except ValueError:
        pass

    if hostname not in ALLOWED_YOUTUBE_HOSTS:
        raise YouTubeScraperError(
            "Tên miền không nằm trong danh sách cho phép (chỉ hỗ trợ youtube.com).",
            status_code=400,
        )

    path_parts = [seg for seg in parsed.path.split("/") if seg]
    if not path_parts:
        raise YouTubeScraperError(
            "URL thiếu định danh kênh (ví dụ: https://www.youtube.com/@handle hoặc /channel/UC...).",
            status_code=400,
        )

    first_seg = path_parts[0]

    # Dạng `/@handle`
    if first_seg.startswith("@"):
        if not HANDLE_PATTERN.match(first_seg):
            raise YouTubeScraperError("Định dạng @handle của kênh YouTube không hợp lệ.", status_code=400)
        return "forHandle", first_seg, f"https://www.youtube.com/{first_seg}"

    # Dạng `/channel/UC...`
    if first_seg == "channel" and len(path_parts) >= 2:
        ch_id = path_parts[1]
        if not CHANNEL_ID_PATTERN.match(ch_id):
            raise YouTubeScraperError("Channel ID phải bắt đầu bằng 'UC' và gồm 24 ký tự hợp lệ.", status_code=400)
        return "id", ch_id, f"https://www.youtube.com/channel/{ch_id}"

    # Dạng `/user/username` hoặc `/c/customname`
    if first_seg in {"user", "c"} and len(path_parts) >= 2:
        name_val = path_parts[1]
        if not CUSTOM_NAME_PATTERN.match(name_val):
            raise YouTubeScraperError("Tên kênh YouTube chứa ký tự không hợp lệ.", status_code=400)
        if first_seg == "c":
            handle_val = f"@{name_val}"
            return "forHandle", handle_val, f"https://www.youtube.com/{handle_val}"
        return "forUsername", name_val, f"https://www.youtube.com/user/{name_val}"

    # Dạng rút gọn `youtube.com/tenkenh`
    if len(path_parts) == 1 and CUSTOM_NAME_PATTERN.match(first_seg) and first_seg not in {
        "watch",
        "playlist",
        "shorts",
        "feed",
        "results",
    }:
        handle_val = f"@{first_seg}"
        return "forHandle", handle_val, f"https://www.youtube.com/{handle_val}"

    raise YouTubeScraperError(
        "Không nhận diện được định danh kênh YouTube từ URL đã cung cấp.",
        status_code=400,
    )


class YouTubeChannelScraper:
    """
    Dịch vụ gọi YouTube Data API v3 an toàn thông qua `YOUTUBE_API_KEY` ẩn trên server.
    Chỉ gửi request tới endpoint cố định `https://www.googleapis.com/youtube/v3/...`.
    """

    BASE_API_URL = "https://www.googleapis.com/youtube/v3"

    def __init__(self, api_key: str | None = None):
        self.api_key = (api_key if api_key is not None else getattr(settings, "YOUTUBE_API_KEY", "")).strip()
        self.policies = get_policies()
        self.max_recent_videos = int(self.policies.get("channel_advisor_policy.max_recent_videos", 15))

    def _safe_get(self, resource: str, params: Dict[str, Any]) -> Dict[str, Any]:
        query = {**params, "key": self.api_key}
        url = f"{self.BASE_API_URL}/{resource}"
        try:
            resp = requests.get(url, params=query, timeout=(3.0, 10.0))
        except requests.RequestException as exc:
            logger.error("Lỗi kết nối tới YouTube Data API v3 (%s): %s", resource, exc)
            raise YouTubeScraperError(
                "Không thể kết nối tới máy chủ YouTube Data API v3. Vui lòng thử lại sau.",
                status_code=502,
            )

        if resp.status_code == 403:
            raise YouTubeScraperError(
                "Hạn mức (Quota) YouTube Data API v3 trên hệ thống tạm thời đạt giới hạn hoặc API Key không hợp lệ.",
                status_code=503,
            )
        if resp.status_code == 400:
            raise YouTubeScraperError("Tham số truy vấn kênh YouTube không hợp lệ.", status_code=400)
        if not resp.ok:
            raise YouTubeScraperError(
                f"YouTube Data API v3 trả về mã lỗi HTTP {resp.status_code}.",
                status_code=502,
            )
        return resp.json()

    def _build_simulated_fallback(
        self,
        identifier_type: str,
        identifier_value: str,
        canonical_url: str,
    ) -> Dict[str, Any]:
        """
        Tạo hồ sơ kênh dự phòng có cấu trúc đồng nhất khi `YOUTUBE_API_KEY` chưa được cấu hình
        trong môi trường phát triển/kiểm thử offline.
        """
        clean_slug = identifier_value.lstrip("@").replace("_", " ").replace("-", " ").strip()
        tokens = [t for t in clean_slug.split() if len(t) >= 2] or ["gaming", "entertainment"]
        primary_kw = tokens[0].lower()

        sample_videos = [
            {
                "video_id": f"sim_vid_{i + 1}",
                "title": f"{clean_slug.title()} - Top Trending Highlights & Gameplay #{i + 1}",
                "tags": list(dict.fromkeys(tokens + ["trending", "highlights", "review", primary_kw])),
                "category_id": "20" if any(w in clean_slug.lower() for w in ["game", "gaming", "roblox", "minecraft"]) else "24",
                "category_name": "Gaming" if any(w in clean_slug.lower() for w in ["game", "gaming", "roblox", "minecraft"]) else "Entertainment",
                "views": 185000 + i * 24000,
                "likes": 9200 + i * 1100,
                "comments": 640 + i * 85,
                "published_at": f"2026-10-{18 - i:02d}T12:00:00Z",
            }
            for i in range(min(5, self.max_recent_videos))
        ]

        return {
            "channel_id": identifier_value if identifier_type == "id" else f"SIM_{identifier_value.lstrip('@')[:20]}",
            "channel_title": clean_slug.title() or "YouTube Creator Channel",
            "channel_url": canonical_url,
            "description": f"Hồ sơ phân tích xu hướng nội dung cho kênh {identifier_value}.",
            "thumbnail_url": "",
            "subscriber_count": 125000,
            "video_count": 340,
            "view_count": 28500000,
            "recent_videos": sample_videos,
            "data_source": "SIMULATED_FALLBACK",
        }

    def fetch_channel_profile(self, raw_channel_input: str) -> Dict[str, Any]:
        identifier_type, identifier_value, canonical_url = parse_and_validate_channel_input(raw_channel_input)

        if not self.api_key:
            logger.warning("YOUTUBE_API_KEY chưa được cấu hình -> sử dụng SIMULATED_FALLBACK cho %s", canonical_url)
            return self._build_simulated_fallback(identifier_type, identifier_value, canonical_url)

        # Bước 1: Lấy thông tin kênh + uploads playlist ID (1 quota unit)
        channel_params = {
            "part": "snippet,statistics,contentDetails",
            identifier_type: identifier_value,
        }
        channel_data = self._safe_get("channels", channel_params)
        items = channel_data.get("items") or []
        if not items:
            raise YouTubeScraperError(
                f"Không tìm thấy kênh YouTube khớp với '{identifier_value}'.",
                status_code=404,
            )

        ch = items[0]
        channel_id = ch.get("id", "")
        snippet = ch.get("snippet") or {}
        stats = ch.get("statistics") or {}
        related_playlists = (ch.get("contentDetails") or {}).get("relatedPlaylists") or {}
        uploads_playlist_id = related_playlists.get("uploads", "")

        thumbnails = snippet.get("thumbnails") or {}
        thumb_url = (
            (thumbnails.get("high") or {}).get("url")
            or (thumbnails.get("medium") or {}).get("url")
            or (thumbnails.get("default") or {}).get("url")
            or ""
        )

        # Bước 2: Lấy danh sách ID các video mới nhất từ playlist `uploads` (1 quota unit)
        video_ids: List[str] = []
        if uploads_playlist_id:
            pl_data = self._safe_get(
                "playlistItems",
                {
                    "part": "contentDetails",
                    "playlistId": uploads_playlist_id,
                    "maxResults": min(50, max(1, self.max_recent_videos)),
                },
            )
            for pl_item in pl_data.get("items") or []:
                vid_id = (pl_item.get("contentDetails") or {}).get("videoId")
                if vid_id:
                    video_ids.append(vid_id)

        # Bước 3: Lấy chi tiết tags, categoryId, views, likes, comments của các video (1 quota unit)
        recent_videos: List[Dict[str, Any]] = []
        if video_ids:
            vid_data = self._safe_get(
                "videos",
                {
                    "part": "snippet,statistics",
                    "id": ",".join(video_ids[: self.max_recent_videos]),
                },
            )
            for v in vid_data.get("items") or []:
                v_snip = v.get("snippet") or {}
                v_stat = v.get("statistics") or {}
                cat_id = str(v_snip.get("categoryId", ""))
                recent_videos.append(
                    {
                        "video_id": v.get("id", ""),
                        "title": v_snip.get("title", ""),
                        "tags": v_snip.get("tags") or [],
                        "category_id": cat_id,
                        "category_name": YOUTUBE_CATEGORY_MAP.get(cat_id, "Entertainment"),
                        "views": int(v_stat.get("viewCount", 0) or 0),
                        "likes": int(v_stat.get("likeCount", 0) or 0),
                        "comments": int(v_stat.get("commentCount", 0) or 0),
                        "published_at": v_snip.get("publishedAt", ""),
                    }
                )

        return {
            "channel_id": channel_id,
            "channel_title": snippet.get("title", ""),
            "channel_url": f"https://www.youtube.com/channel/{channel_id}" if channel_id else canonical_url,
            "description": (snippet.get("description") or "")[:1000],
            "thumbnail_url": thumb_url,
            "subscriber_count": int(stats.get("subscriberCount", 0) or 0),
            "video_count": int(stats.get("videoCount", 0) or 0),
            "view_count": int(stats.get("viewCount", 0) or 0),
            "recent_videos": recent_videos,
            "data_source": "YOUTUBE_API_V3",
        }