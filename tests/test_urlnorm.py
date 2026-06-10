import pytest
from app.utils.urlnorm import normalize_url
from app.core.exceptions import ValidationError


def test_adds_https_when_no_scheme():
    assert normalize_url("example.com/path") == "https://example.com/path"


def test_keeps_existing_https():
    assert normalize_url("https://example.com") == "https://example.com"


def test_rejects_ftp_scheme():
    with pytest.raises(ValidationError):
        normalize_url("ftp://host")


def test_rejects_missing_host():
    with pytest.raises(ValidationError):
        normalize_url("https:///path")


def test_rejects_over_max_length():
    long = "https://example.com/" + ("a" * 2048)
    with pytest.raises(ValidationError):
        normalize_url(long)


def test_rejects_control_characters():
    with pytest.raises(ValidationError):
        normalize_url("https://exa\x00mple.com")


def test_rejects_self_referential():
    with pytest.raises(ValidationError):
        normalize_url("http://localhost:8085/abc123")


def test_rejects_empty():
    with pytest.raises(ValidationError):
        normalize_url("")
