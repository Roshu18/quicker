from quicker.adapters import windows_desktop
from quicker.adapters.desktop_ui import ScreenPoint
from quicker.adapters.screen_capture import ScreenRegion, capture_bgra, clamp_to_screen, primary_screen_region, window_region
from quicker.observation import ObservedElement
from quicker.script_parser import Command
from quicker.session import Session

MAX_OCR_LINE_LENGTH = 80


def viewed_region(session: Session, arguments: tuple[str, ...]) -> ScreenRegion:
    if len(arguments) >= 4 and all(argument.lstrip("-").isdigit() for argument in arguments[:4]):
        return clamp_to_screen(ScreenRegion(*map(int, arguments[:4])))
    if "screen" in arguments or not session.target_window_handle or not windows_desktop.user32.IsWindow(session.target_window_handle):
        return primary_screen_region()
    window = windows_desktop.bring_target_forward(session.target_window_handle)
    return clamp_to_screen(window_region(window.handle))


def take_shot(session: Session, command: Command) -> str:
    return session.screen_vision.shot(viewed_region(session, command.arguments), wants_full=command.verb.endswith("!"))


def zoom(session: Session, command: Command) -> str:
    if len(command.arguments) < 4:
        raise ValueError("zoom <x> <y> <width> <height> (screen pixels)")
    return session.screen_vision.zoom(viewed_region(session, command.arguments))


def read_screen_text(session: Session, command: Command) -> str:
    region = viewed_region(session, command.arguments)
    elements = observe_text(session, region)
    return session.ocr_snapshots.observe(elements, wants_full=command.verb.endswith("!"))


def observe_text(session: Session, region: ScreenRegion) -> list[ObservedElement]:
    lines = session.text_reader.read_lines(capture_bgra(region), region)
    counts: dict[str, int] = {}
    elements = []
    for line in lines:
        text = line.text[:MAX_OCR_LINE_LENGTH]
        counts[text] = counts.get(text, 0) + 1
        elements.append(ObservedElement(f"{text}#{counts[text]}", f"txt {text}", ScreenPoint(line.center_x, line.center_y, needs_hit_test=False)))
    return elements


def draw_marks(session: Session, command: Command) -> str:
    region = viewed_region(session, command.arguments)
    # Same guard as viewed_region: focusing a closed pin would send a wake-up key to whatever window is in front.
    pinned = session.target_window_handle
    window = windows_desktop.bring_target_forward(pinned) if pinned and windows_desktop.user32.IsWindow(pinned) else windows_desktop.foreground_window()
    session.desktop_snapshots.observe(session.desktop_ui.observe_window(window.handle), wants_full=True)
    points = {ref: (point.x, point.y) for ref, point in session.desktop_snapshots.previous.targets_by_ref.items()}
    return session.screen_vision.mark(region, points)


def wait_until_still(session: Session, region_arguments: tuple[str, ...]) -> str:
    return session.screen_vision.wait_until_still(viewed_region(session, region_arguments))


def observe_boxes(session: Session, region: ScreenRegion) -> list[ObservedElement]:
    from quicker.visual_elements import detect_boxes, label_boxes
    frame = capture_bgra(region)
    gray = cv2_gray(frame)
    text_lines = [(line.text, line_box(line, region)) for line in session.text_reader.read_line_boxes(frame, region)]
    labelled = label_boxes(detect_boxes(gray), [(text, box) for text, box in text_lines])
    elements, counts = [], {}
    for box, description in labelled:
        center_x, center_y = region.left + box.center[0], region.top + box.center[1]
        counts[description] = counts.get(description, 0) + 1
        elements.append(ObservedElement(f"{description}#{counts[description]}", description, ScreenPoint(center_x, center_y, needs_hit_test=False)))
    return elements


def cv2_gray(frame):
    import cv2
    return cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)


def line_box(line, region: ScreenRegion):
    from quicker.visual_elements import Box
    return Box(line.left - region.left, line.top - region.top, line.width, line.height)


def read_boxes(session: Session, command: Command) -> str:
    region = viewed_region(session, command.arguments)
    return session.box_snapshots.observe(observe_boxes(session, region), wants_full=command.verb.endswith("!"))


def take_elastic_shot(session: Session, command: Command) -> str:
    import numpy
    from PIL import Image
    from quicker.adapters.screen_capture import bgra_to_rgb
    from quicker.elastic_screen import MIN_WORTHWHILE_SAVING, ElasticLayout, Piece, background_color, content_mask, plan_layout, render_layout
    from quicker.screen_vision import MAX_OUTPUT_WIDTH_IN_PIXELS, model_tokens
    region = viewed_region(session, command.arguments)
    frame_rgb = numpy.ascontiguousarray(bgra_to_rgb(capture_bgra(region)))
    mask = content_mask(frame_rgb.mean(axis=2).astype(numpy.uint8))
    layout = plan_layout(mask)
    full_scale = min(1.0, MAX_OUTPUT_WIDTH_IN_PIXELS / region.width)
    full_tokens = model_tokens(round(region.width * full_scale), round(region.height * full_scale))
    scale = min(1.0, MAX_OUTPUT_WIDTH_IN_PIXELS / layout.width)
    elastic_tokens = model_tokens(round(layout.width * scale), round(layout.height * scale))
    is_worth_it = elastic_tokens <= full_tokens * (1 - MIN_WORTHWHILE_SAVING)
    if not is_worth_it:
        layout, scale = ElasticLayout((Piece(0, 0, region.width, region.height, 0, 0),), region.width, region.height), full_scale
    image = Image.fromarray(render_layout(frame_rgb, layout, background_color(frame_rgb, mask)) if is_worth_it else frame_rgb)
    if scale < 1.0:
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    session.elastic_view = (layout, region, scale)
    path = session.screen_vision.save(image, "elastic.png")
    note = f"{len(layout.pieces)} pieces, empty space cut at magenta seams" if is_worth_it else "dense screen: cutting saved <10%, sent as-is (try see/page/ocr instead)"
    return f"{path} elastic {image.width}x{image.height} ~{model_tokens(*image.size)}tok (full ~{full_tokens}) {note}; click a point with: iclick x y"


def click_elastic_point(session: Session, command: Command) -> str:
    from quicker.adapters import input_device
    if not getattr(session, "elastic_view", None):
        raise LookupError("take an elastic shot first")
    layout, region, scale = session.elastic_view
    source_x, source_y = layout.to_source(round(int(command.arguments[0]) / scale), round(int(command.arguments[1]) / scale))
    from quicker.verbs.screen_verbs import target_window
    target_window(session)
    input_device.click_at(region.left + source_x, region.top + source_y)
    return ""


VERBS = {"elastic": take_elastic_shot, "iclick": click_elastic_point, "boxes": read_boxes, "boxes!": read_boxes, "shot": take_shot, "shot!": take_shot, "zoom": zoom, "ocr": read_screen_text, "ocr!": read_screen_text, "marks": draw_marks}
