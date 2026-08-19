import pytest

from hookline.security import UnsafeUrlError, validate_public_https_url


def test_valid_https_url_passes():
    url = "https://www.theguardian.com/uk/business/rss"
    assert validate_public_https_url(url) == url


def test_http_scheme_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("http://example.com/feed")


def test_embedded_credentials_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https://user:pass@example.com/feed")


def test_localhost_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https://localhost/feed")


def test_dot_local_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https://internal.local/feed")


def test_private_ip_literal_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https://127.0.0.1/feed")


def test_link_local_ip_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https://169.254.169.254/feed")  # cloud metadata endpoint


def test_no_hostname_rejected():
    with pytest.raises(UnsafeUrlError):
        validate_public_https_url("https:///feed")
