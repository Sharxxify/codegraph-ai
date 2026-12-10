"""Security helpers: URL validation, path traversal prevention."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse


# Allowed Git URL schemes
_ALLOWED_GIT_SCHEMES = {"https", "http", "git", "ssh"}

# Explicitly blocked local/metadata hostnames
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "metadata.google.internal"}

# Private/loopback address ranges (SSRF protection)
_BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


def _is_blocked_ip(addr: ipaddress._BaseAddress) -> bool:
    return any(addr in net for net in _BLOCKED_NETWORKS) or addr.is_private or addr.is_loopback or addr.is_link_local


def validate_git_url(url: str) -> str:
    """
    Validate a Git URL and return it cleaned (without credentials).

    Raises ValueError with a descriptive message if the URL is unsafe.
    """
    if not url or not isinstance(url, str):
        raise ValueError("Git URL must be a non-empty string.")

    url = url.strip()

    # Prevent file:// URLs (local filesystem access)
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()

    if scheme == "file":
        raise ValueError("file:// Git URLs are not permitted.")

    if scheme not in _ALLOWED_GIT_SCHEMES:
        raise ValueError(
            f"Git URL scheme '{scheme}' is not allowed. Permitted: {sorted(_ALLOWED_GIT_SCHEMES)}."
        )

    # Resolve hostname — block private/loopback/local hosts and IPs
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("Git URL must include a hostname.")

    if host in _BLOCKED_HOSTNAMES or host.endswith(".localhost") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"Git URL host '{host}' targets a private/loopback or local address.")

    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None

    if addr is not None:
        if _is_blocked_ip(addr):
            raise ValueError(f"Git URL host '{host}' resolves to a private/loopback address.")
    else:
        # Check DNS resolution if reachable, rejecting hosts resolving to private/loopback IPs
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            for info in infos:
                resolved_ip = info[4][0].split("%")[0]
                resolved_addr = ipaddress.ip_address(resolved_ip)
                if _is_blocked_ip(resolved_addr):
                    raise ValueError(
                        f"Git URL host '{host}' resolves to a private/loopback address ({resolved_ip})."
                    )
        except socket.gaierror:
            # Offline or unresolved in unit tests — allow non-local DNS hostname
            pass

    # Strip credentials from URL before returning / storing
    safe_url = _strip_credentials(url, parsed)
    return safe_url


def _strip_credentials(url: str, parsed) -> str:
    """Remove userinfo (credentials) from a URL."""
    if parsed.username or parsed.password:
        netloc = parsed.hostname or ""
        if parsed.port:
            netloc = f"{netloc}:{parsed.port}"
        safe = parsed._replace(netloc=netloc)
        return safe.geturl()
    return url


def validate_zip_member(member_path: str, workspace: Path) -> Path:
    """
    Validate a ZIP archive member path to prevent path traversal.

    Returns the resolved absolute path if safe.
    Raises ValueError if the path would escape the workspace.
    """
    if not member_path or not isinstance(member_path, str):
        raise ValueError("ZIP member path must be a non-empty string.")

    # Normalize slashes
    clean = member_path.replace("\\", "/")

    # Reject absolute paths (POSIX / or Windows C:)
    if clean.startswith("/") or re.match(r"^[a-zA-Z]:", clean):
        raise ValueError(f"ZIP member '{member_path}' is an absolute path (traversal attempt).")

    # Reject path traversal components
    parts = PurePosixPath(clean).parts
    if ".." in parts:
        raise ValueError(
            f"ZIP member '{member_path}' contains traversal component '..' (traversal attempt)."
        )

    resolved = (workspace / clean).resolve()
    workspace_resolved = workspace.resolve()

    # Ensure the resolved path is inside the workspace
    try:
        resolved.relative_to(workspace_resolved)
    except ValueError:
        raise ValueError(
            f"ZIP member '{member_path}' would extract outside the workspace (path traversal attempt)."
        )

    return resolved


def safe_relative_path(base: Path, target: Path) -> str:
    """Return a POSIX-style relative path from base to target, or raise."""
    try:
        return target.relative_to(base).as_posix()
    except ValueError:
        raise ValueError(f"Path '{target}' is not inside base directory '{base}'.")
