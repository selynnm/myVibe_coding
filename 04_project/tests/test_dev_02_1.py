"""DEV-02.1의 모델 계약과 기존 미리보기를 확인합니다."""

from dataclasses import replace
from datetime import date
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from blog_core.drafts import BlogDraft, ContentBlock, MediaAsset


ROOT = Path(__file__).resolve().parents[1]


class DraftModelTests(unittest.TestCase):
    def setUp(self):
        self.photo = MediaAsset("p1", "photo", "소재/가상사진.jpg", "a" * 64, date(2099, 1, 15))
        self.video = MediaAsset("v1", "video", "소재/가상영상.mp4", "b" * 64)
        self.blocks = (
            ContentBlock("b3", "paragraph", "가상 본문"),
            ContentBlock("b1", "photo", "가상 설명", "p1"),
            ContentBlock("b2", "video_placeholder", media_id="v1"),
        )
        self.draft = BlogDraft(
            "d1", "기간형", "자유형", "가상 메모", "가상 초안", self.blocks, (self.photo, self.video)
        )

    def test_t_02_01_필수_데이터_보존(self):
        draft = self.draft
        self.assertEqual(
            (draft.draft_id, draft.writing_type, draft.memo_type, draft.memo, draft.title),
            ("d1", "기간형", "자유형", "가상 메모", "가상 초안"),
        )
        self.assertEqual(draft.assets[0], self.photo)

    def test_t_02_02_블록_순서_유지(self):
        self.assertEqual(tuple(b.block_id for b in self.draft.blocks), ("b3", "b1", "b2"))

    def test_t_02_03_소재_참조_연결(self):
        assets = {asset.media_id: asset for asset in self.draft.assets}
        self.assertEqual(assets[self.draft.blocks[1].media_id], self.photo)
        self.assertEqual(assets[self.draft.blocks[2].media_id], self.video)

    def test_t_02_04_잘못된_데이터_거부(self):
        cases = (
            ("필수값 누락", TypeError, lambda: ContentBlock(kind="paragraph")),
            ("필수 소재 참조 누락", TypeError, lambda: ContentBlock("b", "photo")),
            ("빈 필수값", ValueError, lambda: replace(self.draft, title=" ")),
            ("데이터 유형", TypeError, lambda: replace(self.draft, memo=1)),
            ("잘못된 블록", TypeError, lambda: replace(self.draft, blocks=("본문",))),
            ("알 수 없는 종류", ValueError, lambda: ContentBlock("b", "unknown")),
            ("중복 소재 ID", ValueError, lambda: replace(self.draft, assets=(self.photo, self.photo))),
            ("중복 블록 ID", ValueError, lambda: replace(self.draft, blocks=(self.blocks[0],) * 2)),
            ("없는 소재 ID", ValueError, lambda: replace(self.draft, assets=(self.photo,))),
            ("해시 형식 오류", ValueError, lambda: replace(self.photo, sha256="잘못된 해시")),
            (
                "참조 종류 불일치", ValueError,
                lambda: replace(self.draft, assets=(replace(self.photo, kind="video"), self.video)),
            ),
            ("상위 경로", ValueError, lambda: replace(self.photo, relative_path="../사진.jpg")),
        )
        for name, error, create in cases:
            with self.subTest(name=name), self.assertRaises(error):
                create()


class LegacyPreviewTests(unittest.TestCase):
    def test_t_02_05_기존_미리보기_회귀(self):
        cases = (
            ("일반", "가상전시관에서의 기록", "어디서: 가상전시관\n무엇을: 전시를 봤어요.\n",
             ("01.jpg", "02.jpg", "03.jpg", "04.jpg"), (), False, None),
            ("20990116", "사진으로 남기는 기록", "전시를 봤어요.\n[02.jpg] 안내판을 읽었어요.\n",
             ("01.jpg", "02.jpg", "03.jpg"), ("--style", "개인 기록형"), True, None),
            ("20990116", "사진으로 남기는 기록", "전시를 봤어요.\n[02.jpg] 안내판을 읽었어요.\n",
             ("01.jpg", "02.jpg", "03.jpg"), ("--style", "정보 전달형"), True, None),
            ("20990115~0115", "20990115~0115", "[이 기간에 한 일]\n가상 기록\n[2099-01-15]\n전시를 봤어요.\n",
             ("20990115_090000.jpg", "20990115_110000.jpg"), (), True, "20990115_100000.mp4"),
        )
        output = ROOT / "output"
        output.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=output) as temp:
            for index, (name, title, memo, photos, options, map_expected, video) in enumerate(cases):
                with self.subTest(folder=name, options=options):
                    folder = Path(temp) / str(index) / name
                    folder.mkdir(parents=True)
                    (folder / "메모.txt").write_text(memo, encoding="utf-8")
                    for photo in photos:
                        Image.new("RGB", (8, 8), "blue").save(folder / photo)
                    if video:
                        (folder / video).touch()
                    result = subprocess.run(
                        [sys.executable, "-B", "-X", "utf8", str(ROOT / "blog_to_naver.py"),
                         str(folder), "--preview", *options],
                        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=20,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    lines = result.stdout.splitlines()
                    self.assertEqual(lines[0], title)
                    self.assertIn("전시", result.stdout)
                    if options:
                        self.assertIn("안내판", result.stdout)
                    markers = [f"[사진 — {photo}]" for photo in photos]
                    self.assertEqual([line for line in lines if line.startswith("[사진 — ")], markers)
                    self.assertEqual("[지도 링크를 넣으세요]" in lines, map_expected)
                    if video:
                        self.assertIn("가상 기록", result.stdout)
                        self.assertLess(lines.index(markers[0]), lines.index("[영상을 넣으세요]"))
                        self.assertLess(lines.index("[영상을 넣으세요]"), lines.index(markers[1]))
