import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import llm
from backend.language import get_language_validation_error
from backend.search import SearchResult
from ingestion import ocr
from ingestion.parser import parse_file


class LanguageTests(unittest.TestCase):
    def test_questions(self):
        for question in ("中文", "日本語です", "नमस्ते", "مرحبا", "שלום", "Привет", "¿Qué?", "ไทย"):
            self.assertIsNone(get_language_validation_error(question))
        for question in ("조선어", "Mixed 조선어", "ᄀ", "ㄱ", "ﾡ", "㉠"):
            self.assertTrue(get_language_validation_error(question))

    def test_parsing(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "example.txt"
            path.write_text("日本語\n조선어\nمرحبا", encoding="utf-8")
            self.assertEqual(parse_file(path).text, "日本語\nمرحبا")
            path.write_text("조선어", encoding="utf-8")
            self.assertFalse(parse_file(path).ok)
            path = path.with_suffix(".html")
            path.write_text("<p>汉字</p><p>조선글</p>", encoding="utf-8")
            self.assertEqual(parse_file(path).text, "汉字")

    @patch.object(ocr, "installed_languages", return_value={"kor", "jpn", "script/Korean"})
    def test_ocr(self, installed):
        self.assertEqual(ocr._filter_installed(list(installed.return_value)), ["jpn"])
        with patch.object(ocr.settings, "ocr_languages", "auto"), patch.object(
            ocr, "_detect_script", return_value="Korean"
        ):
            self.assertEqual(ocr.ocr_image(b"")[0], "")

    def test_model_output(self):
        result = SearchResult("Blue", "a.txt", "a.txt", 0, 1, 0.9)
        for answer in ("青い", "파란색"):
            response = {"message": {"content": answer}}
            with patch.object(llm, "post_json", return_value=response):
                reply, _ = llm.generate_answer("何色？", [result])
            with patch.object(llm, "stream_post", return_value=[json.dumps(response)]):
                tokens, _ = llm.stream_answer("何色？", [result])
                self.assertEqual("".join(tokens), reply)
            self.assertEqual(reply, "青い" if answer == "青い" else llm._BLOCKED_REPLY)
