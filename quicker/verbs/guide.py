import re
from quicker import control
from quicker.watch import watch
from quicker.verbs.screen_verbs import observed_window, match_rank


def setting(session, command):
    key, args = command.verb, command.arguments
    values = control.preferences()
    if args:
        if key == "colors":
            if len(args) != 2 or not all(re.fullmatch("#[a-fA-F0-9]{6}", color) for color in args):
                raise ValueError("colors #RRGGBB #RRGGBB (text then background)")
            values["ink"], values["paper"] = args
        else:
            if args[0].lower() not in control.CHOICES[key]:
                raise ValueError("choose " + ", ".join(control.CHOICES[key]))
            values[key] = args[0].lower()
        control.save(values)
        control.local.options = values
    return f"{key} " + (values["ink"] + " " + values["paper"] if key == "colors" else values[key])


def guide_point(session, label):
    window = observed_window(session)
    for store in (session.desktop_snapshots, session.ocr_snapshots, session.box_snapshots):
        if store.has_ref(label):
            point = store.find_target(label)
            if session.desktop_ui.is_expected_element_at(point, window.handle):
                return point.x, point.y
            raise LookupError("control moved; use see! first")
    needle = label.lower()
    matches = [e for e in session.desktop_ui.observe_window(window.handle) if needle in e.description.lower()]
    if not matches:
        raise LookupError("control not found; try see! or point x y")
    point = min(matches, key=lambda e: match_rank(e.description, needle)).target
    return point.x, point.y


def draw(session, command):
    from quicker.overlays import show

    kind, args = command.verb, command.arguments
    if kind == "clear":
        return show(kind)
    if not args:
        raise ValueError("give a label, coordinates or a reply")
    if kind == "answer":
        return show(kind, text=" ".join(args))
    if kind in ("point", "circle") and (len(args) == 1 or not args[0].lstrip("-").isdigit()):
        return show(kind, guide_point(session, " ".join(args)))
    count = 4 if kind == "highlight" else 2
    if len(args) < count:
        raise ValueError("use x y or highlight x y width height")
    coords = tuple(map(int, args[:count]))
    if kind == "highlight" and any(n < 8 or n > 8192 for n in coords[2:]):
        raise ValueError("highlight size must be 8–8192 pixels")
    return show(kind, coords, " ".join(args[count:]))


VERBS = {name: draw for name in ("point", "circle", "highlight", "note", "answer", "clear")}
VERBS.update({name: setting for name in ("speed", "pointer", "colors")})
VERBS["watch"] = watch
