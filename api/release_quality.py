"""Quality labels used by discovery, before publisher cards lose their badges."""
import re
from unicodedata import normalize


# Match tags such as HD-TS, HD.TC, CAMRip and HDCAM, but never Camera or HDTV.
# Keep the same boundaries in discovery.js, including Arabic text beside a tag.
_CAMERA = re.compile(
    r"(?<![a-z])(?:(?:hd[\s._–—-]*)?cam(?:[\s._–—-]*rip)?|hd[\s._–—-]*t[\s._–—-]*[sc])(?![a-z])",
    re.I | re.ASCII,
)
_MARKS = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_FIELDS = ("name", "title", "slug", "quality", "quality_label", "video_quality", "label", "badge", "badges")


def camera_release(value):
    """Read only titles and quality fields. Plot text and image URLs are unrelated."""
    if isinstance(value, dict):
        return any(camera_release(value.get(key)) for key in _FIELDS)
    if isinstance(value, (tuple, list)):
        return any(camera_release(part) for part in value)
    return isinstance(value, str) and bool(_CAMERA.search(_MARKS.sub("", normalize("NFKC", value))))


def camera_badge(card):
    """A rating, quality ribbon and title can be adjacent tags without whitespace."""
    if camera_release(card.get_text(" ", strip=True)):
        return True
    attributes = ("data-quality", "data-label", "data-badge", "title", "aria-label", "alt")
    return any(camera_release(tag.get(key)) for tag in (card, *card.find_all(True))
               for key in attributes if tag.has_attr(key))
