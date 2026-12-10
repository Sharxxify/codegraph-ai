"""Unit tests for security validators."""
from __future__ import annotations

import pytest
from pathlib import Path

from app.core.security import validate_git_url, validate_zip_member


class TestGitUrlValidation:
    def test_valid_https_url(self):
        url = validate_git_url("https://github.com/user/repo.git")
        assert "github.com" in url

    def test_strips_credentials(self):
        url = validate_git_url("https://user:password@github.com/user/repo.git")
        assert "user:password" not in url
        assert "github.com" in url

    def test_rejects_file_scheme(self):
        with pytest.raises(ValueError, match="file://"):
            validate_git_url("file:///etc/passwd")

    def test_rejects_private_ip(self):
        with pytest.raises(ValueError, match="private"):
            validate_git_url("https://192.168.1.1/repo.git")

    def test_rejects_loopback(self):
        with pytest.raises(ValueError, match="private"):
            validate_git_url("https://127.0.0.1/repo.git")

    def test_rejects_empty_url(self):
        with pytest.raises(ValueError):
            validate_git_url("")

    def test_rejects_unknown_scheme(self):
        with pytest.raises(ValueError, match="not allowed"):
            validate_git_url("ftp://github.com/repo.git")

    @pytest.mark.parametrize(
        "url",
        [
            "https://10.0.0.5/repo.git",
            "https://172.16.0.10/repo.git",
            "https://169.254.169.254/latest/meta-data",
            "http://[::1]/repo.git",
            "http://0.0.0.0/repo.git",
            "http://localhost/repo.git",
            "http://sub.localhost/repo.git",
            "http://internal.local/repo.git",
            "http://metadata.google.internal/repo.git",
        ],
    )
    def test_rejects_ssrf_private_ranges(self, url):
        with pytest.raises(ValueError, match="private"):
            validate_git_url(url)


class TestZipMemberValidation:
    def test_valid_member(self, tmp_path):
        result = validate_zip_member("src/main.py", tmp_path)
        assert str(result).startswith(str(tmp_path))

    def test_rejects_dotdot_traversal(self, tmp_path):
        with pytest.raises(ValueError, match="traversal"):
            validate_zip_member("../evil.py", tmp_path)

    def test_rejects_backslash_traversal(self, tmp_path):
        with pytest.raises(ValueError, match="traversal"):
            validate_zip_member("..\\..\\evil.py", tmp_path)

    def test_rejects_windows_drive_path(self, tmp_path):
        with pytest.raises(ValueError):
            validate_zip_member("C:\\Windows\\System32\\evil.py", tmp_path)

    def test_rejects_absolute_path(self, tmp_path):
        with pytest.raises(ValueError):
            validate_zip_member("/etc/passwd", tmp_path)

    def test_rejects_nested_traversal(self, tmp_path):
        with pytest.raises(ValueError):
            validate_zip_member("a/../../etc/passwd", tmp_path)

    def test_valid_nested_path(self, tmp_path):
        result = validate_zip_member("src/utils/helper.py", tmp_path)
        assert "helper.py" in str(result)
