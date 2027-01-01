"""What every reader of online data shares."""

import io
from typing import Any

import requests

TIMEOUT_S = (10, 60)
GDAL_OPTIONS: dict[str, Any] = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_CONNECTTIMEOUT": "10",
    "GDAL_HTTP_TIMEOUT": "30",
    "GDAL_HTTP_MAX_RETRY": "2",
}


class SourceUnavailableError(Exception):
    """The catalog or a source raster could not be read."""


class RemoteFile(io.RawIOBase):
    """Reads parts of a file over HTTP, for when most of it isn't needed."""

    def __init__(self, session: requests.Session, url: str) -> None:
        super().__init__()
        self.session = session
        self.position = 0
        # Follow redirects once, and read every part from the same version of the file.
        with session.head(url, allow_redirects=True, timeout=TIMEOUT_S) as response:
            response.raise_for_status()
            self.url = response.url
            self.size = int(response.headers["Content-Length"])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = start + offset
        return self.position

    def read(self, size: int | None = -1) -> bytes:
        left = max(0, self.size - self.position)
        size = left if size is None or size < 0 else min(size, left)
        if size == 0:
            return b""
        last = self.position + size - 1
        headers = {"Range": f"bytes={self.position}-{last}"}
        with self.session.get(self.url, headers=headers, timeout=TIMEOUT_S) as response:
            response.raise_for_status()
            content = response.content
        if response.status_code != requests.codes.partial_content or len(content) != size:
            raise requests.RequestException(f"{self.url} can't be read in parts")
        self.position += size
        return content
