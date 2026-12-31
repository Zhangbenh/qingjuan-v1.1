"""Fetch one HTTPS image with size, type, timeout and private-address checks."""

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

from ...errors import ApiError
from ..media.images import MAX_FILE_BYTES

ALLOWED_TYPES = {"image/png", "image/jpeg", "image/webp"}
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
MAX_REDIRECTS = 3


def _blocked(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _checked_target(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ApiError("VALIDATION_ERROR")
    host = parsed.hostname
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and _blocked(str(literal)):
        raise ApiError("VALIDATION_ERROR")
    try:
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ApiError("VALIDATION_ERROR") from None
    addresses = []
    for answer in answers:
        address = answer[4][0]
        if _blocked(address):
            raise ApiError("VALIDATION_ERROR")
        addresses.append(address)
    if not addresses:
        raise ApiError("VALIDATION_ERROR")
    return parsed, addresses[0]


class _PinnedTransport(httpx.HTTPTransport):
    def handle_request(self, request):
        parsed, address = _checked_target(str(request.url))
        pinned = request.url.copy_with(host=address)
        headers = request.headers.copy()
        headers["Host"] = parsed.hostname
        pinned_request = httpx.Request(
            request.method,
            pinned,
            headers=headers,
            extensions={**request.extensions, "sni_hostname": parsed.hostname},
        )
        return super().handle_request(pinned_request)


def fetch_https_image(url):
    current = url
    with httpx.Client(
        transport=_PinnedTransport(),
        timeout=TIMEOUT,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _checked_target(current)
            try:
                with client.stream("GET", current, headers={"Accept": "image/png,image/jpeg,image/webp"}) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise ApiError("VALIDATION_ERROR")
                        current = urljoin(current, location)
                        continue
                    if response.status_code != 200:
                        raise ApiError("VALIDATION_ERROR")
                    mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if mime and mime not in ALLOWED_TYPES:
                        raise ApiError("UNSUPPORTED_MEDIA_TYPE")
                    chunks = []
                    size = 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_FILE_BYTES:
                            raise ApiError("FILE_TOO_LARGE")
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    if not data:
                        raise ApiError("INVALID_IMAGE")
                    filename = urlparse(current).path.rsplit("/", 1)[-1] or "image"
                    return filename, data
            except ApiError:
                raise
            except httpx.HTTPError:
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
    raise ApiError("VALIDATION_ERROR")
