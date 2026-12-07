"""Laptop-microphone relay: a board's question is taken from the laptop's microphone while the relay page streams."""
import io
import types
import wave

from fastapi.testclient import TestClient

from core.services.relay_mic import RATE, RelayMic, audio_for_board, board_seconds


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def pcm_seconds(seconds, value=1000):
    n = int(seconds * RATE)
    return (value.to_bytes(2, "little", signed=True)) * n


def wav_seconds(data):
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / w.getframerate()


def test_board_recording_length():
    assert board_seconds(b"\0" * (44 + 2 * RATE * 3), mulaw=False) == 3.0
    assert board_seconds(b"\0" * (44 + RATE * 2), mulaw=True) == 2.0
    assert board_seconds(b"", mulaw=False) == 0


def test_not_streaming_keeps_the_boards_own_audio():
    assert audio_for_board(b"\0" * 1000, False, RelayMic(Clock())) is None


def test_streaming_uses_the_laptop_audio_of_the_same_moment():
    clock = Clock()
    mic = RelayMic(clock)
    for _ in range(50):                        # 10 s of laptop audio, 0.2 s a chunk
        mic.add(pcm_seconds(0.2))
        clock.t += 0.2
    board = b"\0" * (44 + 2 * RATE * 3)        # a 3 s question on the board
    out = audio_for_board(board, False, mic)
    assert out is not None
    assert 6.0 <= wav_seconds(out) <= 6.8      # 3 s + 3 s margin (+ a little tail), to the nearest chunk


def test_stops_relaying_soon_after_the_page_closes():
    clock = Clock()
    mic = RelayMic(clock)
    mic.add(pcm_seconds(0.2))
    assert mic.active()
    clock.t += 3.5
    assert not mic.active()
    assert audio_for_board(b"\0" * 1000, False, mic) is None


def test_old_audio_is_dropped_and_odd_or_huge_chunks_are_safe():
    clock = Clock()
    mic = RelayMic(clock)
    mic.add(pcm_seconds(0.2))
    clock.t += 31
    mic.add(b"\1\2\3")                          # odd length: trimmed to whole samples
    assert mic.recent(60) == b"\1\2"
    mic.add(b"\0" * 100000)                     # too big for one chunk: ignored
    assert mic.recent(60) == b"\1\2"


def test_the_switch_file_turns_the_laptop_microphone_on_and_off(tmp_path, monkeypatch):
    import sys
    import types

    from core.services.relay_mic import LaptopMic

    opened = []

    class FakeStream:
        def __init__(self, callback, **kwargs):
            self.callback = callback
            opened.append(self)

        def start(self):
            self.callback(pcm_seconds(0.2), 3200, None, None)     # one block of laptop audio

        def stop(self):
            pass

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(RawInputStream=FakeStream))
    mic = RelayMic()
    switch = tmp_path / "laptop_mic.on"
    laptop = LaptopMic(mic, switch, poll_seconds=0.05)
    laptop.start_watching()
    try:
        import time
        time.sleep(0.2)
        assert not opened and not mic.active()                     # no switch: microphone off
        switch.touch()
        time.sleep(0.3)
        assert len(opened) == 1 and mic.active()                   # switch on: listening
        switch.unlink()
        time.sleep(0.3)
        assert not mic.active()                                    # switch off: stopped and forgotten
    finally:
        laptop.stop_watching()


def _board_question(client, audio):
    # A real board passes the CSRF check with its device key; here a CSRF token does it, and the
    # device dependency is overridden so the route treats the request as a board's
    token = client.get("/api/v1/csrf-token").json()["csrf_token"]
    return client.post("/api/v1/voice/query",
                       files={"audio": ("q.wav", audio, "audio/wav")},
                       headers={"Accept": "application/x-tutor-voice; version=2", "X-CSRF-Token": token})


def test_a_boards_question_uses_the_laptop_audio_only_while_relaying(monkeypatch, tmp_path):
    from core.main import app
    from core.routers import voice
    from core.routers.device_auth import get_device_from_key
    from core.routers.query import get_rag_service
    from core.services import relay_mic

    heard = []

    async def fake_stream(audio_bytes, *args, **kwargs):
        heard.append(audio_bytes)
        yield b""

    monkeypatch.setattr(voice, "_stream_answer_v2", fake_stream)
    # Starting the app starts the laptop-microphone watcher: point it at a switch that doesn't exist,
    # or the real microphone feeds the relay whenever data/laptop_mic.on is there (as the Sparky icon leaves it)
    monkeypatch.setattr(relay_mic.laptop_mic, "switch", tmp_path / "laptop_mic.on")
    relay_mic.laptop_mic._close()                         # and stop it if an earlier test's app start opened it
    app.dependency_overrides[get_device_from_key] = lambda: types.SimpleNamespace(id=1)   # a registered board
    app.dependency_overrides[get_rag_service] = lambda: None
    app.dependency_overrides[voice.get_voice_service] = lambda: None
    try:
        client = TestClient(app)
        client.__enter__()                                                       # run start-up (tenants etc.)
        board_audio = b"RIFF" + b"\0" * (40 + 2 * RATE)                          # 1 s of silence from the board
        relay_mic.relay.clear()
        _board_question(client, board_audio)
        assert heard[-1] == board_audio                                          # relay off: the board's own

        relay_mic.relay.add(pcm_seconds(0.2, value=1234))
        _board_question(client, board_audio)
        assert heard[-1] != board_audio and heard[-1].startswith(b"RIFF")        # relay on: the laptop's
        with wave.open(io.BytesIO(heard[-1])) as w:
            assert w.readframes(1) == (1234).to_bytes(2, "little", signed=True)
    finally:
        client.__exit__(None, None, None)
        app.dependency_overrides.clear()
        relay_mic.relay.clear()
