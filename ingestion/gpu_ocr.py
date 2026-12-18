"""Offline RapidOCR sessions, created only for scanned pages."""

from functools import lru_cache
from pathlib import Path

from ingestion.config import settings
from ingestion.logging_setup import get_logger

log = get_logger("indexing")


def _provider(ort):
    if "DmlExecutionProvider" in ort.get_available_providers():
        devices = [d for d in ort.get_ep_devices() if d.ep_name == "DmlExecutionProvider"]
        if devices:
            # Adapter zero is often the integrated GPU on laptops.
            best = min(devices, key=lambda d: int(d.device.metadata.get("DxgiHighPerformanceIndex", 99)))
            return best.ep_name, dict(best.ep_options), best.device.metadata.get("Description")
    if "CUDAExecutionProvider" in ort.get_available_providers():
        return "CUDAExecutionProvider", {"device_id": 0}, "CUDA device 0"
    return None


@lru_cache(maxsize=1)
def get_engine():
    if not settings.ocr_gpu:
        return None
    try:
        import onnxruntime as ort

        provider = _provider(ort)
        if not provider:
            log.info("No GPU OCR provider found. Using Tesseract.")
            return None

        import rapidocr
        from omegaconf import flag_override

        name, options, device = provider
        engine = rapidocr.RapidOCR(params={"Rec.rec_batch_num": 16, "Global.log_level": "warning"})
        opts = ort.SessionOptions()
        opts.enable_mem_pattern = False
        opts.intra_op_num_threads = 2
        opts.log_severity_level = 3
        models = Path(rapidocr.__file__).parent / "models"
        # Use the bundled weights only. Explicit sessions let us verify that
        # ONNX Runtime didn't silently switch to a CPU-only provider.
        for stage, filename in (
            ("Det", "PP-OCRv6_det_small.onnx"),
            ("Cls", "ch_ppocr_mobile_v2.0_cls_mobile.onnx"),
            ("Rec", "PP-OCRv6_rec_small.onnx"),
        ):
            session = ort.InferenceSession(
                str(models / filename), sess_options=opts, providers=[(name, options)]
            )
            if session.get_providers()[0] != name:
                raise RuntimeError(f"{stage} did not activate {name}")
            with flag_override(engine.cfg[stage], "allow_objects", True):
                engine.cfg[stage].session = session
        log.info("GPU OCR ready: {} on {}", name, device)
        return engine
    except Exception as exc:
        log.warning("GPU OCR unavailable, using Tesseract: {}", exc)
        return None


def recognize(engine, png: bytes) -> str:
    output = engine(png)
    if not output.txts or not output.scores:
        return ""
    if sum(output.scores) / len(output.scores) < 0.8:
        return ""
    return "\n".join(output.txts).strip()
