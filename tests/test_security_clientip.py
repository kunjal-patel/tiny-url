import pytest
from app.core.config import get_settings
from app.core.dependencies import _resolve_client_ip


def test_no_trust_ignores_xff():
    ip = _resolve_client_ip(
        xff="1.2.3.4, 5.6.7.8", peer="9.9.9.9",
        trust=False, proxy_count=0,
    )
    assert ip == "9.9.9.9"


def test_trust_one_proxy_takes_rightmost_before_proxy():
    # Client sent "1.2.3.4"; one trusted proxy appended the real peer.
    # XFF = "<client>, <real-client-as-seen-by-proxy>" -> with 1 proxy, take index -1.
    ip = _resolve_client_ip(
        xff="1.2.3.4, 203.0.113.7", peer="10.0.0.1",
        trust=True, proxy_count=1,
    )
    assert ip == "203.0.113.7"


def test_spoofed_extra_xff_entries_are_ignored_with_one_proxy():
    # Attacker prepends fake entries; with proxy_count=1 we still take index -1.
    ip = _resolve_client_ip(
        xff="evil, evil2, 203.0.113.7", peer="10.0.0.1",
        trust=True, proxy_count=1,
    )
    assert ip == "203.0.113.7"


def test_trust_but_empty_xff_falls_back_to_peer():
    ip = _resolve_client_ip(xff=None, peer="9.9.9.9", trust=True, proxy_count=1)
    assert ip == "9.9.9.9"
