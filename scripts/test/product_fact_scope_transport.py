"""Keep large exact-scope payloads below the process environment limit."""
import base64
import zlib

PREFIX = "zlib-base64:"


def encode_scope(raw):
    if len(raw.encode("utf-8")) < 64 * 1024:
        return raw
    return PREFIX + base64.b64encode(zlib.compress(raw.encode("utf-8"))).decode("ascii")


def decode_scope(raw):
    if raw.startswith(PREFIX):
        return zlib.decompress(base64.b64decode(raw.removeprefix(PREFIX), validate=True)).decode("utf-8")
    return raw
