"""Small file helpers: safe names, unique paths, URL downloads.

Downloads use httpx's async client (streamed, size-capped); everything else is blocking
and is called through `asyncio.to_thread`.
"""

import asyncio
import email.message
import mimetypes
import os
import re
import shutil
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx

from ..core.errors import CommandError

MAX_DOWNLOAD_BYTES = 4 * 1024**3       # size cap per URL
DOWNLOAD_TIMEOUT = 30.0                # seconds without progress (connect / each read)
DOWNLOAD_DEADLINE = 2 * 3600.0         # seconds for a whole download (4 GB at ~4.5 Mbit/s)
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                     *(f"lpt{i}" for i in range(1, 10))}

# mimetypes on Windows reads the registry, which is often wrong for media; pin what we serve.
MEDIA_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo", ".gif": "image/gif", ".png": "image/png",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".jfif": "image/jpeg", ".webp": "image/webp",
    ".avif": "image/avif", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac",
    ".weba": "audio/webm",
}


def is_url(source):
    return source.lower().startswith(("http://", "https://"))


def media_type(path):
    suffix = Path(path).suffix.lower()
    return MEDIA_TYPES.get(suffix) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def safe_filename(name, default="media"):
    """A file name that is safe on every OS: no folders, no odd characters, not reserved, ≤100 chars."""
    name = re.split(r"[\\/]", name or "")[-1]
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(" .")
    stem, suffix = os.path.splitext(name)
    stem, suffix = stem[:90].strip(" ."), suffix[:10]
    if not stem:
        stem = default
    if stem.lower() in _WINDOWS_RESERVED:
        stem = "_" + stem
    return stem + suffix


def claim_path(folder, name):
    """Create an empty, unique file `folder/name` (adding -1, -2...) and return its path.

    Exclusive creation means two concurrent uploads of "clip.mp4" never share a file.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem, suffix = os.path.splitext(safe_filename(name))
    for n in range(10000):
        path = folder / (f"{stem}-{n}{suffix}" if n else f"{stem}{suffix}")
        try:
            with open(path, "xb"):
                return path
        except FileExistsError:
            continue
    raise CommandError("internal", f"Could not find a free file name for '{name}' in {folder}")


def copy_into(src, folder):
    dest = claim_path(folder, Path(src).name)
    shutil.copyfile(src, dest)
    return dest


def is_inside(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def filename_from_response(url, headers):
    """Content-Disposition filename, else the last URL path segment; extension from Content-Type if missing."""
    name = None
    if headers.get("content-disposition"):
        msg = email.message.Message()
        msg["content-disposition"] = headers["content-disposition"]
        name = msg.get_filename()
    if not name:
        name = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])
    name = safe_filename(name, default="download")
    if not Path(name).suffix:
        ctype = headers.get("content-type", "").split(";")[0].strip().lower()
        ext = next((e for e, t in MEDIA_TYPES.items() if t == ctype), None) or mimetypes.guess_extension(ctype)
        name += ext or ""
    return name


async def download(url, folder, max_bytes=None, timeout=DOWNLOAD_TIMEOUT, deadline=None, transport=None):
    """Stream an http(s) URL into `folder`; return the new file's path. Errors name the URL and HTTP status.

    `timeout` bounds each connect/read; `deadline` bounds the whole download, so a server
    that trickles bytes cannot hold an import forever. Partial files are always removed.
    """
    if not is_url(url):
        raise CommandError("invalid_params", f"Only http:// and https:// URLs can be downloaded, not '{url}'.")
    deadline = deadline or DOWNLOAD_DEADLINE
    written = []   # the file being written, so it can be removed whatever goes wrong
    try:
        return await asyncio.wait_for(_fetch(url, folder, max_bytes or MAX_DOWNLOAD_BYTES, timeout, transport,
                                             written), deadline)
    except BaseException as err:
        for path in written:
            path.unlink(missing_ok=True)
        if isinstance(err, (asyncio.TimeoutError, TimeoutError)):
            raise CommandError("invalid_params", f"Download of {url} did not finish within {deadline:g} s; "
                                                 "download it yourself and import the local file.") from None
        if isinstance(err, httpx.HTTPError):
            raise CommandError("invalid_params", f"Download of {url} failed: {type(err).__name__}: "
                                                 f"{err or 'no response'}.") from None
        raise


async def _fetch(url, folder, max_bytes, timeout, transport, written):
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout, transport=transport) as client:
        async with client.stream("GET", url) as response:
            if response.status_code >= 400:
                raise CommandError("invalid_params", f"Download of {url} failed: HTTP {response.status_code} "
                                                     f"{response.reason_phrase}.")
            if int(response.headers.get("content-length") or 0) > max_bytes:
                raise _too_big(url, max_bytes)
            name = filename_from_response(str(response.url), response.headers)
            path = await asyncio.to_thread(claim_path, folder, name)
            written.append(path)
            total = 0
            with open(path, "wb") as out:
                async for chunk in response.aiter_bytes(1 << 20):
                    total += len(chunk)
                    if total > max_bytes:
                        raise _too_big(url, max_bytes)
                    await asyncio.to_thread(out.write, chunk)
            return path


def _too_big(url, max_bytes):
    return CommandError("invalid_params", f"Download of {url} is larger than the {max_bytes / 1024**3:g} GB "
                                          "limit; download it yourself and import the local file.")
