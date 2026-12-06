"""DEV-02.2의 초안 JSON 변환과 복원을 검증합니다."""

from datetime import date
import json
import unittest

from blog_core.drafts import BlogDraft, ContentBlock, MediaAsset, draft_from_json, draft_to_json


class DraftJsonTests(unittest.TestCase):
    def setUp(self):
        self.special_text = '가상 "전시" · ☕ \\ 경로\n두 번째 줄 & <안내>'
        self.draft = BlogDraft(
            draft_id="d1",
            writing_type="기간형",
            memo_type="자유형",
            memo=self.special_text,
            title="가상 초안 ☕",
            blocks=(
                ContentBlock("b3", "paragraph", self.special_text),
                ContentBlock("b1", "photo", "가상 사진 설명", "p1"),
                ContentBlock("b2", "video_placeholder", media_id="v1"),
            ),
            assets=(
                MediaAsset("p1", "photo", "가상/사진.jpg", "a" * 64, date(2099, 1, 15)),
                MediaAsset("v1", "video", "가상/영상.mp4", "b" * 64),
            ),
        )
        self.encoded = draft_to_json(self.draft)

    def test_t_02_06_스키마와_필수_데이터(self):
        data = json.loads(self.encoded)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(
            (data["draft_id"], data["writing_type"], data["memo_type"], data["memo"], data["title"]),
            ("d1", "기간형", "자유형", self.special_text, "가상 초안 ☕"),
        )
        self.assertEqual(data["blocks"][1]["media_id"], "p1")
        self.assertEqual(data["assets"][0]["relative_path"], "가상/사진.jpg")
        self.assertEqual(data["assets"][0]["sha256"], "a" * 64)
        self.assertEqual(data["assets"][0]["taken_date"], "2099-01-15")
        self.assertIsNone(data["assets"][1]["taken_date"])

    def test_t_02_07_객체_왕복(self):
        restored = draft_from_json(self.encoded)
        self.assertEqual(restored, self.draft)
        self.assertIsInstance(restored.blocks[0], ContentBlock)
        self.assertIsInstance(restored.assets[0], MediaAsset)
        self.assertIsInstance(restored.assets[0].taken_date, date)

    def test_t_02_08_블록_순서와_문자_보존(self):
        restored = draft_from_json(self.encoded)
        self.assertIn("가상 초안 ☕", self.encoded)
        self.assertEqual(tuple(block.block_id for block in restored.blocks), ("b3", "b1", "b2"))
        self.assertEqual(restored.blocks[0].text, self.special_text)

    def test_t_02_09_미지원_스키마와_구조_거부(self):
        for version in (2, True, 1.0, "1"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                draft_from_json(json.dumps(dict(json.loads(self.encoded), schema_version=version)))
        for field, error in (
            ("schema_version", ValueError), ("blocks", ValueError),
            ("assets", ValueError), ("title", TypeError),
        ):
            with self.subTest(field=field), self.assertRaises(error):
                data = json.loads(self.encoded)
                del data[field]
                draft_from_json(json.dumps(data))
        with self.assertRaises(ValueError):
            draft_from_json("[]")

    def test_t_02_10_손상_JSON과_잘못된_참조_거부(self):
        with self.assertRaises(json.JSONDecodeError):
            draft_from_json(self.encoded[:-1])
        data = json.loads(self.encoded)
        data["blocks"][1]["media_id"] = "없는-소재"
        with self.assertRaisesRegex(ValueError, "존재하지 않는 소재 ID"):
            draft_from_json(json.dumps(data))
        data = json.loads(self.encoded)
        data["blocks"][1]["media_id"] = "v1"
        with self.assertRaisesRegex(ValueError, "소재 종류가 일치하지 않습니다"):
            draft_from_json(json.dumps(data))

    def test_t_02_16_최상위와_내부의_중복_키_거부(self):
        for key, fields in (
            ('"schema_version": 1', '"schema_version": 2, "schema_version": 1'),
            ('"block_id": "b3"', '"block_id": "다른 값", "block_id": "b3"'),
            ('"media_id": "v1", "kind": "video"', '"media_id": "v1", "kind": "photo", "kind": "video"'),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "중복 키"):
                draft_from_json(self.encoded.replace(key, fields, 1))

    def test_t_02_17_대체_데이터_스트림_거부(self):
        path = "가상/사진.jpg:stream"
        with self.assertRaisesRegex(ValueError, "콜론"):
            MediaAsset("p1", "photo", path, "a" * 64)
        data = json.loads(self.encoded)
        data["assets"][0]["relative_path"] = path
        with self.assertRaisesRegex(ValueError, "콜론"):
            draft_from_json(json.dumps(data))

    def test_t_02_18_NUL_포함_경로_거부(self):
        path = "가상/사진.jpg\x00"
        with self.assertRaisesRegex(ValueError, "NUL"):
            MediaAsset("p1", "photo", path, "a" * 64)
        data = json.loads(self.encoded)
        data["assets"][0]["relative_path"] = path
        with self.assertRaisesRegex(ValueError, "NUL"):
            draft_from_json(json.dumps(data))

    def test_t_02_19_한글_상대_경로_JSON_왕복(self):
        for path in ("가상 자료/한글 사진.jpg", r"가상 자료\하위 폴더\한글 사진.jpg"):
            with self.subTest(path=path):
                data = json.loads(self.encoded)
                data["assets"][0]["relative_path"] = path
                restored = draft_from_json(json.dumps(data, ensure_ascii=False))
                self.assertEqual(restored.assets[0].relative_path, path)
                self.assertEqual(draft_from_json(draft_to_json(restored)), restored)
