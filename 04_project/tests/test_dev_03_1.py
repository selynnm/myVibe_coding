"""DEV-03.1 소재 폴더 변환과 원본 보존을 확인합니다."""

from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from blog_core.drafts import BlogDraft
from blog_to_naver import (
    BLOG_STYLES,
    PERIOD_FOLDER,
    _DraftSource,
    _read_folder,
    _to_blog_draft,
    build_draft_from_folder,
    photo_sections,
    read_dated_folder,
    read_folder,
    read_period_folder,
)


class FolderConversionTests(unittest.TestCase):
    def setUp(self):
        output = Path(__file__).resolve().parents[1] / "output"
        output.mkdir(exist_ok=True)
        temporary = TemporaryDirectory(dir=output)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def make_folder(self, name, memo, *media):
        folder = self.root / name
        folder.mkdir()
        (folder / "메모.txt").write_bytes(memo.encode("utf-8"))
        for index, filename in enumerate(media):
            (folder / filename).write_bytes(bytes([index, 42]))
        return folder

    def general(self):
        return self.make_folder(
            "일반", "어디서: 가상전시관\n무엇을: 전시를 봤어요.\n",
            "가상 사진.jpg", "02.jpg", "03.jpg",
        )

    def dated(self):
        return self.make_folder(
            "20990116", "가상 전시를 봤어요.\n[02.jpg] 안내판을 읽었어요.\n",
            "01.jpg", "02.jpg", "03.jpg",
        )

    def period(self):
        return self.make_folder(
            "20990115~0116",
            "[이 기간에 한 일]\n가상 기록\n[2099-01-15]\n전시를 봤어요.\n"
            "[2099-01-16]\n안내판을 읽었어요.\n",
            "20990115_080000.mp4", "20990115_090000.jpg", "20990115_100000.mp4",
            "20990116_090000.jpg", "20990116_110000.mp4",
        )

    def test_t_03_01_일반형(self):
        folder = self.general()
        draft = build_draft_from_folder(folder)
        self.assertIsInstance(draft, BlogDraft)
        self.assertEqual((draft.writing_type, draft.memo_type), ("일반형", "육하원칙형"))
        self.assertEqual(draft.title, read_folder(folder)[0])
        self.assertEqual(draft.memo, (folder / "메모.txt").read_text(encoding="utf-8"))
        self.assertEqual([asset.kind for asset in draft.assets], ["photo"] * 3)
        self.assertEqual(draft.blocks[-3].kind, "photo")

    def test_t_03_02_날짜형_두_문체(self):
        folder = self.dated()
        for style in BLOG_STYLES:
            with self.subTest(style=style):
                draft = build_draft_from_folder(folder, style=style)
                self.assertEqual((draft.writing_type, draft.memo_type), ("날짜형", "자유형"))
                self.assertEqual(draft.memo, (folder / "메모.txt").read_text(encoding="utf-8"))
                self.assertEqual({asset.taken_date for asset in draft.assets}, {date(2099, 1, 16)})
                self.assertTrue(any(block.kind == "photo" and "안내판" in block.text for block in draft.blocks))

    def test_t_03_03_혼합_메모(self):
        folder = self.dated()
        (folder / "01.txt").write_bytes("어디서: 가상전시관\r\n".encode("cp949"))
        (folder / "02.txt").write_bytes("  가상 메모  \r\n[지도] 가상\r\n\r\n".encode("utf-8"))
        draft = build_draft_from_folder(folder)
        self.assertEqual(draft.memo_type, "혼합형")
        data = json.loads(draft.memo)
        self.assertEqual((data["format"], data["version"]), ("blog-memo-bundle", 1))
        self.assertEqual(data["files"], [
            {"name": "01.txt", "type": "육하원칙형", "text": "어디서: 가상전시관\r\n"},
            {"name": "02.txt", "type": "자유형", "text": "  가상 메모  \r\n[지도] 가상\r\n\r\n"},
            {"name": "메모.txt", "type": "자유형",
             "text": "가상 전시를 봤어요.\n[02.jpg] 안내판을 읽었어요.\n"},
        ])

    def test_t_03_04_기간형_가상_AI_결과_재사용(self):
        folder = self.period()
        draft = build_draft_from_folder(folder)
        self.assertEqual((draft.title, draft.memo_type), ("20990115~0116", "상세형"))
        self.assertEqual([b.text for b in draft.blocks if b.kind == "heading"],
                         ["0115~0116 가상 기록", "1월 15일", "1월 16일"])
        self.assertEqual(draft.memo, (folder / "메모.txt").read_text(encoding="utf-8"))
        source = _DraftSource(folder)
        with patch("blog_to_naver.rewrite_daily_notes", return_value={"2099-01-15": "가상 AI 문단"}) as rewrite:
            result = _read_folder(folder, style=BLOG_STYLES[0], use_llm=True, source=source)
            converted = _to_blog_draft(source, result, "기간형")
        rewrite.assert_called_once()
        self.assertIn("가상 AI 문단", [b.text for b in converted.blocks if b.kind == "paragraph"])

    def test_t_03_05_사진과_영상_ID(self):
        draft = build_draft_from_folder(self.period())
        assets = {asset.media_id: asset for asset in draft.assets}
        self.assertEqual(len(assets), 5)
        self.assertEqual(
            [(b.kind, assets[b.media_id].relative_path) for b in draft.blocks if b.media_id],
            [("video_placeholder", "20990115_080000.mp4"), ("photo", "20990115_090000.jpg"),
             ("video_placeholder", "20990115_100000.mp4"), ("photo", "20990116_090000.jpg"),
             ("video_placeholder", "20990116_110000.mp4")],
        )

    def test_t_03_06_블록과_기존_배치_순서(self):
        folder = self.period()
        draft = build_draft_from_folder(folder)
        assets = {asset.media_id: asset for asset in draft.assets}
        previous = []
        _, notes, media = read_folder(folder)
        for paragraph, photo in photo_sections(notes, media):
            previous.extend(paragraph.splitlines())
            if photo:
                previous.append(photo.path.name)
        current = [
            line for block in draft.blocks
            for line in ([assets[block.media_id].relative_path] if block.kind == "photo" else block.text.splitlines())
        ]
        self.assertEqual(current, previous)
        self.assertEqual([b.kind for b in draft.blocks if b.kind == "map_placeholder"], ["map_placeholder"])
        video_only = self.make_folder(
            "20990117~0117", "[2099-01-17]\n가상 기록\n",
            "20990117_100000.mp4",
        )
        self.assertEqual(
            [b.kind for b in build_draft_from_folder(video_only).blocks],
            ["heading", "heading", "paragraph", "video_placeholder"],
        )

    def test_t_03_07_한글과_공백_상대_경로(self):
        asset = next(a for a in build_draft_from_folder(self.general()).assets if "가상" in a.relative_path)
        self.assertEqual(PureWindowsPath(asset.relative_path), PureWindowsPath("가상 사진.jpg"))
        self.assertFalse(PureWindowsPath(asset.relative_path).anchor)

    def test_t_03_08_독립_SHA256(self):
        folder = self.period()
        for asset in build_draft_from_folder(folder).assets:
            with self.subTest(path=asset.relative_path):
                expected = sha256((folder / asset.relative_path).read_bytes()).hexdigest()
                self.assertEqual(asset.sha256, expected)

    def test_t_03_09_변환_시점_파일_누락(self):
        folder = self.general()
        source = _DraftSource(folder)
        result = _read_folder(folder, style=BLOG_STYLES[0], use_llm=False, source=source)
        with patch("blog_to_naver.Path.resolve", side_effect=FileNotFoundError("가상 파일 누락")):
            with self.assertRaisesRegex(ValueError, "파일 경로를 확인할 수 없습니다"):
                _to_blog_draft(source, result, "일반형")

    def test_t_03_10_읽기_실패(self):
        folder = self.general()
        original_open = Path.open

        def fail_media(path, *args, **kwargs):
            if path.name == "02.jpg":
                raise PermissionError("가상 읽기 거부")
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", fail_media), self.assertRaisesRegex(ValueError, "02[.]jpg.*가상 읽기 거부"):
            build_draft_from_folder(folder)

    def test_t_03_11_외부_및_링크_차단(self):
        folder = self.general()
        outside = self.root / "외부.jpg"
        outside.write_bytes(b"outside")
        source = _DraftSource(folder)
        title, notes, media = _read_folder(folder, style=BLOG_STYLES[0], use_llm=False, source=source)
        for path in (outside, folder / ".." / outside.name):
            altered = (title, notes, [replace(media[0], path=path)])
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "소재 폴더 밖"):
                _to_blog_draft(source, altered, "일반형")
        link = folder / "외부링크.jpg"
        try:
            link.symlink_to(outside)
        except OSError:
            # 링크 생성 권한이 없으면 외부로 해석되는 링크를 모의합니다.
            link.touch()
            original_resolve = Path.resolve
            with (
                patch.object(Path, "is_symlink", lambda path: path == link),
                patch.object(
                    Path, "resolve",
                    lambda path, *args, **kwargs: outside if path == link else original_resolve(path, *args, **kwargs),
                ),
                self.assertRaisesRegex(ValueError, "소재 폴더 밖"),
            ):
                build_draft_from_folder(folder)
        else:
            with self.assertRaisesRegex(ValueError, "소재 폴더 밖"):
                build_draft_from_folder(folder)

    def test_t_03_12_잘못된_참조_거부(self):
        draft = build_draft_from_folder(self.period())
        index = next(i for i, b in enumerate(draft.blocks) if b.media_id)
        blocks = list(draft.blocks)
        blocks[index] = replace(blocks[index], media_id="없는 소재")
        with self.assertRaisesRegex(ValueError, "존재하지 않는 소재 ID"):
            replace(draft, blocks=tuple(blocks))

    def test_t_03_13_잘못된_메모(self):
        folder = self.make_folder("일반", "잘못된 항목\n", "01.jpg", "02.jpg", "03.jpg")
        with self.assertRaisesRegex(ValueError, "육하원칙|항목명"):
            build_draft_from_folder(folder)

    def assert_unchanged(self, paths, folder):
        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_size, p.stat().st_mtime_ns) for p in paths}
        previous = snapshot()
        build_draft_from_folder(folder)
        self.assertEqual(snapshot(), previous)

    def test_t_03_14_원본_메모_보존(self):
        folder = self.dated()
        (folder / "01.txt").write_bytes("다른 가상 메모\r\n".encode("cp949"))
        self.assert_unchanged(tuple(folder.glob("*.txt")), folder)

    def test_t_03_15_원본_사진과_영상_보존(self):
        folder = self.period()
        self.assert_unchanged(tuple(p for p in folder.iterdir() if p.suffix != ".txt"), folder)

    def test_t_03_16_기존_읽기_반환_호환(self):
        general, dated, period = self.general(), self.dated(), self.period()
        for folder in (general, dated, period):
            result = read_folder(folder)
            self.assertIsInstance(result, tuple)
            self.assertEqual(len(result), 3)
            self.assertIsInstance(result[0], str)
            self.assertIsInstance(result[1], list)
            self.assertIsInstance(result[2], list)
        self.assertEqual(read_folder(dated), read_dated_folder(dated))
        self.assertEqual(read_folder(period), read_period_folder(period, PERIOD_FOLDER.fullmatch(period.name)))
