"""공통 초안과 소재 참조의 구조를 검증합니다."""

from dataclasses import asdict, dataclass
from datetime import date
import json
from pathlib import PureWindowsPath
import re
from typing import Literal


BlockKind = Literal["heading", "paragraph", "photo", "video_placeholder", "map_placeholder"]
MediaKind = Literal["photo", "video"]
SCHEMA_VERSION = 1


def _require_text(value: object, field: str, *, allow_blank: bool = False) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field}은 문자열이어야 합니다.")
    if not allow_blank and not value.strip():
        raise ValueError(f"{field}은 비어 있을 수 없습니다.")


@dataclass(frozen=True)
class MediaAsset:
    media_id: str
    kind: MediaKind
    relative_path: str
    sha256: str
    taken_date: date | None = None

    def __post_init__(self) -> None:
        _require_text(self.media_id, "소재 ID")
        _require_text(self.kind, "소재 종류")
        if self.kind not in ("photo", "video"):
            raise ValueError("지원하지 않는 소재 종류입니다.")
        _require_text(self.relative_path, "소재 상대 경로")
        if ":" in self.relative_path or "\x00" in self.relative_path:
            raise ValueError("소재 경로에 콜론이나 NUL 문자를 사용할 수 없습니다.")
        path = PureWindowsPath(self.relative_path)
        if path.anchor or not path.parts or ".." in path.parts:
            raise ValueError("소재 경로는 기준 폴더 안의 상대 경로여야 합니다.")
        _require_text(self.sha256, "소재 SHA-256")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", self.sha256):
            raise ValueError("소재 SHA-256은 64자리 16진수여야 합니다.")
        if self.taken_date is not None and type(self.taken_date) is not date:
            raise TypeError("촬영일은 날짜 또는 None이어야 합니다.")


@dataclass(frozen=True)
class ContentBlock:
    block_id: str
    kind: BlockKind
    text: str = ""
    media_id: str | None = None

    def __post_init__(self) -> None:
        _require_text(self.block_id, "블록 ID")
        _require_text(self.kind, "블록 종류")
        if self.kind not in ("heading", "paragraph", "photo", "video_placeholder", "map_placeholder"):
            raise ValueError("지원하지 않는 블록 종류입니다.")
        _require_text(self.text, "블록 텍스트", allow_blank=self.kind not in ("heading", "paragraph"))
        if self.kind in ("photo", "video_placeholder"):
            _require_text(self.media_id, "블록의 소재 ID")
        elif self.media_id is not None:
            raise ValueError("이 블록에는 소재 ID를 지정할 수 없습니다.")


@dataclass(frozen=True)
class BlogDraft:
    draft_id: str
    writing_type: str
    memo_type: str
    memo: str
    title: str
    blocks: tuple[ContentBlock, ...]
    assets: tuple[MediaAsset, ...]

    def __post_init__(self) -> None:
        _require_text(self.draft_id, "초안 ID")
        _require_text(self.writing_type, "작성 유형")
        _require_text(self.memo_type, "메모 유형")
        _require_text(self.memo, "입력 메모", allow_blank=True)
        _require_text(self.title, "제목")
        if not isinstance(self.blocks, tuple) or not all(
            isinstance(block, ContentBlock) for block in self.blocks
        ):
            raise TypeError("블록 모음에는 ContentBlock만 들어갈 수 있습니다.")
        if not isinstance(self.assets, tuple) or not all(
            isinstance(asset, MediaAsset) for asset in self.assets
        ):
            raise TypeError("소재 모음에는 MediaAsset만 들어갈 수 있습니다.")
        assets_by_id = {asset.media_id: asset for asset in self.assets}
        if len(assets_by_id) != len(self.assets):
            raise ValueError("중복된 소재 ID가 있습니다.")
        if len({block.block_id for block in self.blocks}) != len(self.blocks):
            raise ValueError("중복된 블록 ID가 있습니다.")
        for block in self.blocks:
            if block.media_id is None:
                continue
            asset = assets_by_id.get(block.media_id)
            if asset is None:
                raise ValueError("블록이 존재하지 않는 소재 ID를 참조합니다.")
            expected_kind = "photo" if block.kind == "photo" else "video"
            if asset.kind != expected_kind:
                raise ValueError("블록 종류와 참조한 소재 종류가 일치하지 않습니다.")


def draft_to_json(draft: BlogDraft) -> str:
    """검증된 초안을 스키마 버전이 포함된 JSON 문자열로 변환합니다."""
    if not isinstance(draft, BlogDraft):
        raise TypeError("JSON으로 변환할 값은 BlogDraft여야 합니다.")
    payload = asdict(draft)
    for asset in payload["assets"]:
        if asset["taken_date"] is not None:
            asset["taken_date"] = asset["taken_date"].isoformat()
    return json.dumps({"schema_version": SCHEMA_VERSION, **payload}, ensure_ascii=False)


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("초안 JSON 객체에 중복 키가 있습니다.")
        result[key] = value
    return result


def draft_from_json(text: str) -> BlogDraft:
    """JSON 구조를 확인하고 기존 모델 생성자로 초안을 복원합니다."""
    if not isinstance(text, str):
        raise TypeError("복원할 값은 JSON 문자열이어야 합니다.")
    payload = json.loads(text, object_pairs_hook=_unique_json_object)
    if not isinstance(payload, dict):
        raise ValueError("초안 JSON의 최상위 값은 객체여야 합니다.")
    version = payload.pop("schema_version", None)
    if type(version) is not int or version != SCHEMA_VERSION:
        raise ValueError("지원하지 않는 초안 스키마 버전입니다.")

    for field in ("blocks", "assets"):
        items = payload.get(field)
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError(f"{field}은 JSON 객체의 배열이어야 합니다.")

    blocks = tuple(ContentBlock(**block) for block in payload.pop("blocks"))
    assets = []
    for asset in payload.pop("assets"):
        taken_date = asset.get("taken_date")
        if taken_date is not None:
            if not isinstance(taken_date, str):
                raise TypeError("JSON 촬영일은 날짜 문자열 또는 null이어야 합니다.")
            asset["taken_date"] = date.fromisoformat(taken_date)
        assets.append(MediaAsset(**asset))
    return BlogDraft(**payload, blocks=blocks, assets=tuple(assets))
