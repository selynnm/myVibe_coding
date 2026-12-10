"""실제 Windows 링크와 소재 경로의 검증 순서를 확인합니다."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from blog_to_naver import Media, _DraftSource, _resolve_source_file, _to_blog_draft, build_draft_from_folder


@unittest.skipUnless(os.name == "nt", "Windows 전용 검증입니다.")
class WindowsSourceLinkTests(unittest.TestCase):
    def setUp(self):
        output = Path(__file__).resolve().parents[1] / "output"
        output.mkdir(exist_ok=True)
        temporary = TemporaryDirectory(prefix="dev-03-1-links-", dir=output)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "materials"
        self.outside = self.root / "outside"
        self.source.mkdir()
        self.outside.mkdir()
        self.external_photo = self.outside / "외부사진.jpg"
        self.external_photo.write_bytes(b"outside fixture")
        for name in ("내부사진.jpg", "가상2.jpg", "가상3.jpg"):
            (self.source / name).write_bytes(b"inside fixture")
        (self.source / "메모.txt").write_text("어디서: 가상전시관\n", encoding="utf-8")

    def _make_link(self, name, target, *, directory=False):
        link = self.source / name
        try:
            os.symlink(target, link, target_is_directory=directory)
        except OSError as error:
            if error.winerror in (5, 1314):
                self.skipTest(f"실제 Windows 링크 생성 권한 없음 (WinError {error.winerror})")
            raise
        self.assertTrue(link.is_symlink())
        return link

    def _assert_material_blocked_before_read(self, path, message):
        result = ("가상 글", ["가상 문장"], [Media(path, "")])
        with patch.object(Path, "open") as opener, patch("blog_to_naver.file_digest") as digest:
            with self.assertRaisesRegex(ValueError, message):
                _to_blog_draft(_DraftSource(self.source), result, "일반형")
        opener.assert_not_called()
        digest.assert_not_called()

    def test_t_03_11_a_내부_일반_파일(self):
        photo = self.source / "내부사진.jpg"
        relative, resolved = _resolve_source_file(self.source, photo)
        self.assertEqual(relative, Path(photo.name))
        self.assertEqual(resolved.read_bytes(), b"inside fixture")

    def test_t_03_11_b_내부_일반_디렉터리(self):
        child = self.source / "하위자료"
        child.mkdir()
        self.assertEqual(_resolve_source_file(self.source, child), (Path(child.name), child))

    def test_t_03_11_c_외부_디렉터리_링크(self):
        link = self._make_link("외부자료", self.outside, directory=True)
        with self.assertRaisesRegex(ValueError, "소재 폴더 밖"):
            _resolve_source_file(self.source, link)

    def test_t_03_11_d_외부_파일_링크(self):
        link = self._make_link("외부링크.jpg", self.external_photo)
        with patch.object(Path, "open") as opener, patch("blog_to_naver.file_digest") as digest:
            with self.assertRaisesRegex(ValueError, "소재 폴더 밖"):
                build_draft_from_folder(self.source)
        opener.assert_not_called()
        digest.assert_not_called()

    def test_t_03_11_e_링크_하위_소재(self):
        link = self._make_link("외부자료", self.outside, directory=True)
        self._assert_material_blocked_before_read(link / self.external_photo.name, "소재 폴더 밖")

    def test_t_03_11_f_끊어진_링크(self):
        link = self._make_link("끊어진링크.jpg", self.outside / "없는사진.jpg")
        self._assert_material_blocked_before_read(link, "파일 경로를 확인할 수 없습니다")

    def test_t_03_11_g_다단계_링크(self):
        first = self._make_link("첫링크", self.outside, directory=True)
        second = self._make_link("둘째링크", first, directory=True)
        self._assert_material_blocked_before_read(second / self.external_photo.name, "소재 폴더 밖")

    def test_t_03_11_h_기존_내부_소재(self):
        draft = build_draft_from_folder(self.source)
        self.assertEqual(len(draft.assets), 3)
        self.assertEqual([block.kind for block in draft.blocks].count("photo"), 3)
