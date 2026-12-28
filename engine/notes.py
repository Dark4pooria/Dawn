"""Turns a release's notes into plain lines.

They're Markdown mixed with web code, written by strangers, so the window never gets any of that. It gets text in which
"# " begins a heading, "- " a point and "  - " a point below that one. An empty line is a gap.
"""
import html
import re

CUT = "\n…"
_TAGS = ("a abbr b blockquote br center code dd del details div dl dt em font h[1-6] hr i img ins kbd li ol p picture pre s samp script small source span "
         "strong style sub summary sup table tbody td tfoot th thead tr u ul var video").replace(" ", "|")
_TAG = re.compile(rf"<(/?)({_TAGS})(?=[\s/>])[^<>]*>", re.I)
_BLOCKS = re.compile(r"blockquote|br|center|d[dlt]|details|div|h[1-6r]|li|ol|p|pre|summary|table|tr|ul", re.I)
_CODE_BLOCK = re.compile(r"\s*(?:```|~~~)")
_POINT = re.compile(r"[-*+•]\s+(?:\[[ xX]\]\s+)?")
_PICTURE = re.compile(r"!\[[^\[\]]{0,500}\]\([^()\s]{0,2000}[^()]{0,300}\)")
_LINK = re.compile(r"\[([^\[\]]{0,500})\]\([^()\s]{0,2000}[^()]{0,300}\)")
_NUMBERED = re.compile(r"https://github\.com/[\w.-]{1,100}/[\w.-]{1,100}/(?:pull|issues|discussions)/(\d+)(?:[#?][^\s)]*)?")
_SLANTED = re.compile(r"(?<![\w\\*])\*(?=[^\s*])([^*]{1,300})(?<=\S)\*(?![\w*])|(?<![\w\\])_(?=[^\s_])([^_]{1,300})(?<=\S)_(?!\w)")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|<>~])")


def plain(notes: str, room: int = 10_000) -> str:
    """At most about `room` characters of it."""
    text = _without_comments(notes[:room * 3].replace("\r\n", "\n").replace("\r", "\n"))
    lines, code, outer = [], False, None  # outer: how far in the last point stands that isn't below another
    for raw in _TAG.sub(_tag, text).split("\n"):
        if _CODE_BLOCK.match(raw):
            code = not code
            continue
        if code:
            line = raw.strip()
        else:
            raw = raw.expandtabs(4)
            inside = raw.strip().lstrip("> ")  # ">" begins a quote
            if point := _POINT.match(inside):
                far = len(raw) - len(raw.lstrip())
                below = outer is not None and far >= outer + 2
                outer = outer if below else far
                line = _marks(inside[point.end():])
                line = line and f"{'  ' if below else ''}- {line}"
            else:
                line = _line(inside)
                if line:
                    outer = None
            if inside and not line:
                continue  # something that only made sense as a picture or a rule
        if line or lines and lines[-1]:
            lines.append(line)
    return _cut("\n".join(lines).strip("\n"), room)


def _without_comments(text: str) -> str:
    first, *others = text.split("<!--")
    return first + "".join(other.partition("-->")[2] for other in others)


def _tag(found) -> str:
    closing, name = found[1], found[2].lower()
    if not _BLOCKS.fullmatch(name):
        return ""
    if name == "li" and not closing:
        return "\n- "
    return "\n# " if name[0] == "h" and name != "hr" and not closing else "\n"


def _line(text: str) -> str:
    if len(text) > 2 and not text.strip("-*_= "):
        return ""  # a rule, or the line below a heading
    if alert := re.fullmatch(r"\[!([A-Za-z]{1,20})\]", text):
        return f"# {alert[1].capitalize()}"
    if text.startswith("|"):
        return " · ".join(filter(None, (_marks(cell.strip()) for cell in text.strip("|").split("|")))) if text.strip("|:- ") else ""
    size = len(text) - len(text.lstrip("#"))
    if 1 <= size <= 6 and text[size:size + 1] in ("", " "):
        heading = _marks(text[size:].strip().rstrip("#").strip())
        return heading and f"# {heading}"
    line = _marks(text)
    if line.lower().startswith("full changelog"):
        return ""  # GitHub adds it by itself, and it's nothing but a link
    return f"# {line}" if re.fullmatch(r"\*\*[^*]{1,200}\*\*:?", text) else line


def _marks(text: str) -> str:
    """Without the signs for bold, links and so on. What's in `code` stays as it is."""
    text = _NUMBERED.sub(r"#\1", _LINK.sub(r"\1", _PICTURE.sub("", text)))
    parts = re.split(r"`+", text)
    for i in range(0, len(parts), 2):
        part = re.sub(r"(?<!\\)\*\*|~~|(?<!\w)__|__(?!\w)", "", parts[i])
        parts[i] = html.unescape(_ESCAPED.sub(r"\1", _SLANTED.sub(lambda m: m[1] or m[2], part)))
    return "".join(parts).strip()


def _cut(text: str, room: int) -> str:
    if len(text) <= room:
        return text
    end = text.rfind("\n", 0, room + 1)
    return text[:end if end > 0 else room].rstrip() + CUT
