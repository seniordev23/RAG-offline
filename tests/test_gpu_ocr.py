import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ingestion import gpu_ocr, ocr


class GPUOCRTests(unittest.TestCase):
    def test_selects_high_performance_adapter(self):
        ort = Mock()
        ort.get_available_providers.return_value = ["DmlExecutionProvider"]
        ort.get_ep_devices.return_value = [
            SimpleNamespace(
                ep_name="DmlExecutionProvider",
                ep_options={"device_id": str(i)},
                device=SimpleNamespace(metadata={"DxgiHighPerformanceIndex": str(1 - i)}),
            )
            for i in range(2)
        ]
        self.assertEqual(gpu_ocr._provider(ort)[1]["device_id"], "1")
        ort.get_available_providers.return_value = ["CPUExecutionProvider"]
        self.assertIsNone(gpu_ocr._provider(ort))

    def test_disabled(self):
        gpu_ocr.get_engine.cache_clear()
        self.addCleanup(gpu_ocr.get_engine.cache_clear)
        with patch.object(ocr.settings, "ocr_gpu", False):
            self.assertIsNone(gpu_ocr.get_engine())

    def run_page(self, engine, script="Han"):
        with (
            patch("fitz.open") as pdf,
            patch.object(ocr.settings, "ocr_languages", "auto"),
            patch.object(gpu_ocr, "get_engine", return_value=engine),
            patch.object(ocr, "tesseract_cmd", return_value="tesseract"),
            patch.object(ocr, "_detect_script", return_value=script),
            patch.object(ocr, "ocr_image", return_value=("CPU", None)),
        ):
            doc = pdf.return_value.__enter__.return_value
            doc.is_encrypted = False
            doc.page_count = 1
            return ocr.ocr_pdf_pages(Path("test.pdf"), [0])

    def test_gpu_and_language_routing(self):
        engine = Mock(return_value=SimpleNamespace(txts=("GPU",), scores=(0.98,)))
        self.assertEqual(self.run_page(engine), ({0: "GPU"}, []))
        self.assertEqual(self.run_page(engine, "Arabic"), ({0: "CPU"}, []))
        self.assertFalse(self.run_page(engine, "Hangul")[0])
        engine.assert_called_once()

    def test_cpu_fallback(self):
        for engine in (
            None,
            Mock(side_effect=RuntimeError("GPU unavailable")),
            Mock(return_value=SimpleNamespace(txts=("?",), scores=(0.55,))),
            Mock(return_value=SimpleNamespace(txts=None, scores=None)),
        ):
            self.assertEqual(self.run_page(engine), ({0: "CPU"}, []))
