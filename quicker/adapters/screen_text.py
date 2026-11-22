import asyncio
from dataclasses import dataclass

import numpy
from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine

from quicker.adapters.screen_capture import ScreenRegion


@dataclass(frozen=True)
class TextLine:
    text: str
    center_x: int
    center_y: int
    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0


class ScreenTextReader:
    def __init__(self) -> None:
        self.engine = OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("Windows OCR has no language installed")

    def read_line_boxes(self, frame_bgra: numpy.ndarray, region: ScreenRegion) -> list[TextLine]:
        return self.read_lines(frame_bgra, region)

    def read_lines(self, frame_bgra: numpy.ndarray, region: ScreenRegion) -> list[TextLine]:
        height, width = frame_bgra.shape[:2]
        bitmap = SoftwareBitmap.create_copy_from_buffer(numpy.ascontiguousarray(frame_bgra).tobytes(), BitmapPixelFormat.BGRA8,
                                                        width, height, BitmapAlphaMode.PREMULTIPLIED)
        result = asyncio.run(self.recognize(bitmap))
        return [describe_line(line, region) for line in result.lines]

    async def recognize(self, bitmap: SoftwareBitmap):
        return await self.engine.recognize_async(bitmap)


def describe_line(line, region: ScreenRegion) -> TextLine:
    boxes = [word.bounding_rect for word in line.words]
    left = min(box.x for box in boxes)
    top = min(box.y for box in boxes)
    right = max(box.x + box.width for box in boxes)
    bottom = max(box.y + box.height for box in boxes)
    return TextLine(text=line.text, center_x=region.left + int((left + right) / 2), center_y=region.top + int((top + bottom) / 2),
                    left=region.left + int(left), top=region.top + int(top), width=int(right - left), height=int(bottom - top))
