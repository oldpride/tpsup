# Tesseract is not available in my company. therefore, I cannot use it for OCR.
# I will use Windows.Media.Ocr for OCR instead.

import asyncio
import os
import re
import tempfile
import time
import unittest
from unittest.mock import ANY, AsyncMock, patch

OCR_DEFAULTS = {
    "language": "en-US",
    "scale": 3.0,
    "contrast": 2.0,
    "threshold": None,
    "wait_timeout": 30.0,
    "wait_interval": 2.0,
}


def capture_window(window, image_path=None,
                   scale=OCR_DEFAULTS["scale"],
                   contrast=OCR_DEFAULTS["contrast"],
                   threshold=OCR_DEFAULTS["threshold"]):
    """Capture a pywinauto window and return a preprocessed PIL image."""
    from PIL import Image, ImageEnhance, ImageGrab, ImageOps

    try:
        wrapper = window.wrapper_object()
    except AttributeError:
        wrapper = window

    try:
        wrapper.set_focus()
    except Exception:
        pass

    try:
        image = wrapper.capture_as_bitmap()
    except Exception:
        rect = wrapper.rectangle()
        image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))

    if scale != 1.0:
        image = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
            Image.Resampling.LANCZOS,
        )

    image = ImageEnhance.Contrast(ImageOps.grayscale(image)).enhance(contrast)

    if threshold is not None:
        image = image.point(lambda pixel: 255 if pixel > threshold else 0)

    if image_path:
        image.save(image_path)

    return image


async def ocr_image_async(image, language="en-US"):
    """Run Windows.Media.Ocr on a PIL image asynchronously."""
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage import StorageFile
        from winrt.windows.graphics.imaging import BitmapDecoder
    except ImportError as exc:
        raise RuntimeError("Windows OCR WinRT bindings are not installed") from exc

    temp_file = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    temp_path = temp_file.name
    temp_file.close()

    try:
        image.save(temp_path, format="PNG")
        file = await StorageFile.get_file_from_path_async(temp_path)
        stream = await file.open_async(0)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()

        engine = OcrEngine.try_create_from_language(Language(language))
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError(
                f"Windows OCR language '{language}' is unavailable. "
                "Install an OCR language feature or choose an installed language."
            )

        result = await engine.recognize_async(bitmap)
        return "\n".join(line.text for line in result.lines)
    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass


def ocr_image(image, language="en-US", **opt):
    """Synchronous wrapper for Windows OCR."""
    return asyncio.run(ocr_image_async(image, language=language))


async def ocr_window_async(window, language=OCR_DEFAULTS["language"], image_path=None,
                           scale=OCR_DEFAULTS["scale"], contrast=OCR_DEFAULTS["contrast"],
                           threshold=OCR_DEFAULTS["threshold"],
                           wait_pattern=None, wait_timeout=OCR_DEFAULTS["wait_timeout"],
                           wait_interval=OCR_DEFAULTS["wait_interval"], flags=re.IGNORECASE):
    """Capture a window and optionally wait for regex text in its OCR output."""
    if wait_pattern:
        return await wait_for_regex_async(
            window,
            wait_pattern,
            timeout=wait_timeout,
            interval=wait_interval,
            flags=flags,
            language=language,
            image_path=image_path,
            scale=scale,
            contrast=contrast,
            threshold=threshold,
        )

    image = capture_window(
        window,
        image_path=image_path,
        scale=scale,
        contrast=contrast,
        threshold=threshold,
    )
    return await ocr_image_async(image, language=language)


def ocr_window(window, language=OCR_DEFAULTS["language"], image_path=None,
               scale=OCR_DEFAULTS["scale"], contrast=OCR_DEFAULTS["contrast"],
               threshold=OCR_DEFAULTS["threshold"],
               wait_pattern=None, wait_timeout=OCR_DEFAULTS["wait_timeout"],
               wait_interval=OCR_DEFAULTS["wait_interval"], flags=re.IGNORECASE,
               debug=0,
               ):
    """Synchronously OCR a window, optionally waiting for regex text."""
    if wait_pattern:
        match = wait_for_regex(
            window,
            wait_pattern,
            timeout=wait_timeout,
            interval=wait_interval,
            flags=flags,
            language=language,
            image_path=image_path,
            scale=scale,
            contrast=contrast,
            threshold=threshold,
            debug=debug,
        )
        return match.group(0)

    return asyncio.run(ocr_window_async(
        window,
        language=language,
        image_path=image_path,
        scale=scale,
        contrast=contrast,
        threshold=threshold,
    ))


async def wait_for_regex_async(window, pattern, timeout=30.0, interval=1.0,
                               flags=re.IGNORECASE, language="en-US", **ocr_options):
    """Repeatedly OCR a window until a regex match appears.

    Returns the `re.Match` object. Raises TimeoutError with the last OCR text
    attached to `exc.last_text` when the timeout expires.
    """
    regex = re.compile(pattern, flags)
    deadline = time.monotonic() + timeout
    last_text = ""

    while True:
        last_text = await ocr_window_async(window, language=language, **ocr_options)
        match = regex.search(last_text)
        if match is not None:
            return match

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            error = TimeoutError(
                f"Timed out after {timeout}s waiting for regex {pattern!r}"
            )
            error.last_text = last_text
            raise error

        await asyncio.sleep(min(interval, remaining))


def wait_for_regex(window, pattern, timeout=30.0, interval=1.0,
                   flags=re.IGNORECASE, language="en-US", 
                   debug=0,
                   **ocr_options):
    """Repeatedly OCR a window until a regex match appears.

    Returns the `re.Match` object or raises TimeoutError.
    """
    regex = re.compile(pattern, flags)
    deadline = time.monotonic() + timeout
    last_text = ""

    while True:
        last_text = ocr_window(window, language=language, **ocr_options)
        match = regex.search(last_text)
        if match is not None:
            return match

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            error = TimeoutError(
                f"Timed out after {timeout}s waiting for regex {pattern!r}"
            )
            error.last_text = last_text
            raise error

        if debug:
            print(f"Waiting for regex {pattern!r}, remaining time: {remaining}s, last OCR text: {last_text}")
        time.sleep(min(interval, remaining))


class OcrToolsTest(unittest.TestCase):
    """Unit tests that do not require a real window or OCR engine."""

    def test_capture_window_scales_bitmap(self):
        from PIL import Image

        class FakeWrapper:
            def set_focus(self):
                pass

            def capture_as_bitmap(self):
                return Image.new("RGB", (10, 20), "white")

        class FakeWindow:
            def wrapper_object(self):
                return FakeWrapper()

        image = capture_window(FakeWindow(), scale=2.0, contrast=1.0)

        self.assertEqual(image.size, (20, 40))

    def test_capture_window_threshold_and_save(self):
        from PIL import Image

        class FakeWrapper:
            def set_focus(self):
                pass

            def capture_as_bitmap(self):
                return Image.new("RGB", (4, 4), "gray")

        class FakeWindow:
            def wrapper_object(self):
                return FakeWrapper()

        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = os.path.join(temp_dir, "captured.png")
            image = capture_window(
                FakeWindow(),
                image_path=image_path,
                scale=1.0,
                contrast=1.0,
                threshold=128,
            )

            self.assertTrue(os.path.isfile(image_path))
            self.assertEqual(image.getpixel((0, 0)), 0)

    def test_ocr_image_runs_async_wrapper(self):
        image = object()

        with patch.object(
            __import__(__name__, fromlist=["ocr_image_async"]),
            "ocr_image_async",
            AsyncMock(return_value="recognized text"),
        ):
            text = ocr_image(image, language="en-US")

        self.assertEqual(text, "recognized text")

    def test_ocr_window_async_delegates_capture_and_ocr(self):
        fake_image = object()

        async def run_test():
            with patch(__name__ + ".capture_window", return_value=fake_image) as capture_mock:
                with patch(
                    __name__ + ".ocr_image_async",
                    AsyncMock(return_value="line one\nline two"),
                ) as ocr_mock:
                    text = await ocr_window_async(
                        object(),
                        language="en-US",
                        image_path="capture.png",
                        scale=4.0,
                        contrast=3.0,
                        threshold=180,
                    )

            capture_mock.assert_called_once_with(
                ANY,
                image_path="capture.png",
                scale=4.0,
                contrast=3.0,
                threshold=180,
            )
            ocr_mock.assert_awaited_once_with(fake_image, language="en-US")
            self.assertEqual(text, "line one\nline two")

        asyncio.run(run_test())

    def test_wait_for_regex_sync_returns_match(self):
        with patch(__name__ + ".ocr_window", return_value="ready prompt >") as ocr_mock:
            match = wait_for_regex(
                object(),
                r"ready prompt",
                timeout=1.0,
                interval=0.0,
            )

        ocr_mock.assert_called_once()
        self.assertEqual(match.group(0), "ready prompt")

    def test_wait_for_regex_async_returns_match(self):
        async def run_test():
            with patch(
                __name__ + ".ocr_window_async",
                AsyncMock(return_value="login complete"),
            ) as ocr_mock:
                match = await wait_for_regex_async(
                    object(),
                    r"login complete",
                    timeout=1.0,
                    interval=0.0,
                )

            ocr_mock.assert_awaited_once()
            self.assertEqual(match.group(0), "login complete")

        asyncio.run(run_test())

    def test_wait_for_regex_timeout_exposes_last_text(self):
        with patch(__name__ + ".ocr_window", return_value="still loading"):
            with patch(__name__ + ".time.sleep"):
                with patch(__name__ + ".time.monotonic", side_effect=[0.0, 2.0]):
                    with self.assertRaises(TimeoutError) as raised:
                        wait_for_regex(
                            object(),
                            r"ready",
                            timeout=1.0,
                            interval=0.1,
                        )

        self.assertEqual(raised.exception.last_text, "still loading")


if __name__ == "__main__":
    unittest.main()
