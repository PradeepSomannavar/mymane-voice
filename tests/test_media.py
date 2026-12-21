import pytest

from scripts.local_livekit import media_ips


def test_local_media():
    assert media_ips(None) == {"node_ip": "127.0.0.1", "ips": {"includes": ["127.0.0.1/32"]}}
    assert media_ips("172.20.0.1") == {"ips": {"includes": ["127.0.0.1/32", "172.20.0.1/32"]}}
    for address in ("0.0.0.0", "8.8.8.8", "192.168.1.0/24"):
        with pytest.raises(ValueError):
            media_ips(address)
