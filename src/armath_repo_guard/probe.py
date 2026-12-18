"""Live IPv4-preferred HTTP/HTTPS InRelease & Release metadata prober (Python 3.6+ stdlib)."""

import http.client
import socket
from typing import Dict, List, Optional, Tuple
import urllib.error
import urllib.request

MAX_RELEASE_BYTES = 65536


class ProbeResult(object):
    """Structured result of probing a single APT repository suite."""

    def __init__(
        self,
        base_url,
        suite,
        status,
        http_code=None,
        release_url="",
        codename="",
        release_suite="",
        architectures=None,
        error="",
    ):
        # type: (str, str, str, Optional[int], str, str, str, Optional[List[str]], str) -> None
        self.base_url = base_url
        self.suite = suite
        self.status = status  # "http_200" | "http_404" | "timeout" | "network_error" | "http_other"
        self.http_code = http_code
        self.release_url = release_url
        self.codename = codename
        self.release_suite = release_suite
        self.architectures = list(architectures or [])
        self.error = error

    def to_dict(self):
        # type: () -> Dict[str, object]
        return {
            "base_url": self.base_url,
            "suite": self.suite,
            "status": self.status,
            "http_code": self.http_code,
            "release_url": self.release_url,
            "codename": self.codename,
            "release_suite": self.release_suite,
            "architectures": list(self.architectures),
            "error": self.error,
        }


def _create_ipv4_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    # type: (Tuple[str, int], object, Optional[Tuple[str, int]]) -> socket.socket
    host, port = address
    last_err = None
    infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    if not infos:
        raise OSError("No IPv4 address resolved for {}".format(host))
    for af, socktype, proto, _, sa in infos:
        sock = None
        try:
            sock = socket.socket(af, socktype, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)  # type: ignore
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                sock.close()
    if last_err is not None:
        raise last_err
    raise OSError("Could not connect via IPv4 to {}:{}".format(host, port))


class _IPv4HTTPConnection(http.client.HTTPConnection):
    def connect(self):
        # type: () -> None
        self.sock = _create_ipv4_connection(
            (self.host, self.port), self.timeout, self.source_address
        )
        if self._tunnel_host:
            self._tunnel()


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        # type: () -> None
        raw_sock = _create_ipv4_connection(
            (self.host, self.port), self.timeout, self.source_address
        )
        if self._tunnel_host:
            self.sock = raw_sock
            self._tunnel()
            server_hostname = self._tunnel_host
        else:
            server_hostname = self.host
        self.sock = self._context.wrap_socket(raw_sock, server_hostname=server_hostname)


class _IPv4HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_IPv4HTTPConnection, req)


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_IPv4HTTPSConnection, req)


def parse_release_metadata(text):
    # type: (str) -> Tuple[str, str, List[str]]
    """Extract Codename, Suite, and Architectures from Debian/Ubuntu InRelease or Release text."""
    codename = ""
    rel_suite = ""
    arches = []  # type: List[str]
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("Codename:"):
            codename = line.split(":", 1)[1].strip().lower()
        elif line.startswith("Suite:"):
            rel_suite = line.split(":", 1)[1].strip().lower()
        elif line.startswith("Architectures:"):
            arches = [a.strip().lower() for a in line.split(":", 1)[1].split() if a.strip()]
    return codename, rel_suite, arches


def build_release_urls(base_url, suite):
    # type: (str, str) -> List[str]
    clean_base = base_url.rstrip("/")
    clean_suite = suite.strip()
    if clean_suite.endswith("/") or clean_suite == ".":
        prefix = clean_base + "/" + clean_suite.lstrip("./").rstrip("/")
        prefix = prefix.rstrip("/")
        return [prefix + "/InRelease", prefix + "/Release"]
    return [
        "{}/dists/{}/InRelease".format(clean_base, clean_suite),
        "{}/dists/{}/Release".format(clean_base, clean_suite),
    ]


def probe_apt_repo(base_url, suite, timeout=5.0, ipv4_only=True):
    # type: (str, str, float, bool) -> ProbeResult
    """Probe an APT repo's InRelease / Release file live to verify HTTP 200 and suite metadata."""
    urls = build_release_urls(base_url, suite)
    opener = (
        urllib.request.build_opener(_IPv4HTTPHandler(), _IPv4HTTPSHandler())
        if ipv4_only
        else urllib.request.build_opener()
    )

    last_result = None  # type: Optional[ProbeResult]
    for candidate_url in urls:
        req = urllib.request.Request(
            candidate_url,
            headers={"User-Agent": "armath-repo-guard/0.1.0"},
            method="GET",
        )
        try:
            resp = opener.open(req, timeout=timeout)
            try:
                raw_bytes = resp.read(MAX_RELEASE_BYTES)
                code = getattr(resp, "status", None) or resp.getcode()
            finally:
                resp.close()
            text = raw_bytes.decode("utf-8", errors="replace")
            codename, rel_suite, arches = parse_release_metadata(text)
            if code == 200:
                return ProbeResult(
                    base_url=base_url,
                    suite=suite,
                    status="http_200",
                    http_code=200,
                    release_url=candidate_url,
                    codename=codename,
                    release_suite=rel_suite,
                    architectures=arches,
                )
            last_result = ProbeResult(
                base_url=base_url,
                suite=suite,
                status="http_other",
                http_code=code,
                release_url=candidate_url,
                error="Unexpected HTTP {}".format(code),
            )
        except urllib.error.HTTPError as exc:
            code = exc.code
            try:
                exc.close()
            except Exception:
                pass
            if code in (404, 410):
                last_result = ProbeResult(
                    base_url=base_url,
                    suite=suite,
                    status="http_404",
                    http_code=code,
                    release_url=candidate_url,
                    error="HTTP {} Not Found".format(code),
                )
                # Try Release if InRelease returned 404 (some older/unsigned repos only have Release)
                continue
            return ProbeResult(
                base_url=base_url,
                suite=suite,
                status="http_other",
                http_code=code,
                release_url=candidate_url,
                error="HTTP {}".format(code),
            )
        except socket.timeout as exc:
            return ProbeResult(
                base_url=base_url,
                suite=suite,
                status="timeout",
                release_url=candidate_url,
                error="Timed out after {}s ({})".format(timeout, exc),
            )
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, socket.timeout) or "timed out" in str(reason).lower():
                return ProbeResult(
                    base_url=base_url,
                    suite=suite,
                    status="timeout",
                    release_url=candidate_url,
                    error="Timed out after {}s ({})".format(timeout, reason),
                )
            return ProbeResult(
                base_url=base_url,
                suite=suite,
                status="network_error",
                release_url=candidate_url,
                error=str(reason),
            )
        except OSError as exc:
            return ProbeResult(
                base_url=base_url,
                suite=suite,
                status="network_error",
                release_url=candidate_url,
                error=str(exc),
            )

    if last_result is not None:
        return last_result
    return ProbeResult(
        base_url=base_url,
        suite=suite,
        status="network_error",
        error="No release URLs could be probed",
    )
