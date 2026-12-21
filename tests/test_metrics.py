from types import SimpleNamespace

from apps import config
from apps.agent.main import usage


def test_totals():
    assert usage(
        [
            SimpleNamespace(type="llm_usage", input_tokens=2, output_tokens=3),
            SimpleNamespace(type="stt_usage", audio_duration=1.4),
            SimpleNamespace(type="tts_usage", characters_count=67),
        ]
    ) == {"input": 2, "output": 3, "characters": 67, "audio": 1.4}


def test_rates(monkeypatch):
    for k in config.RATES:
        monkeypatch.setenv("INR_" + k, "2")
    assert config.rates()["ROOM_MIN"] == 2
    monkeypatch.setenv("INR_ROOM_MIN", "nan")
    assert config.rates() is None
