from __future__ import annotations


def strip_source_comments(text: str) -> str:
    """Blank JavaScript/TypeScript and Vue comments while preserving code."""
    chars = list(text)
    index = 0
    state = "code"
    while index < len(chars):
        current = chars[index]
        following = chars[index + 1] if index + 1 < len(chars) else ""
        if state == "code":
            if current == "/" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "line_comment"
                continue
            if current == "/" and following == "*":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "block_comment"
                continue
            if current == "<" and text.startswith("<!--", index):
                chars[index:index + 4] = " " * 4
                index += 4
                state = "html_comment"
                continue
            if current in {"'", '"', "`"}:
                state = current
        elif state == "line_comment":
            if current == "\n":
                state = "code"
            else:
                chars[index] = " "
        elif state == "block_comment":
            if current == "*" and following == "/":
                chars[index] = chars[index + 1] = " "
                index += 2
                state = "code"
                continue
            if current != "\n":
                chars[index] = " "
        elif state == "html_comment":
            if text.startswith("-->", index):
                chars[index:index + 3] = "   "
                index += 3
                state = "code"
                continue
            if current != "\n":
                chars[index] = " "
        else:
            if current == "\\" and following:
                index += 2
                continue
            if current == state:
                state = "code"
        index += 1
    return "".join(chars)


def contains_source_evidence(text: str, token: str) -> bool:
    return bool(token) and token in strip_source_comments(text)
