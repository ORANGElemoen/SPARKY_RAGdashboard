"""
Laptop microphone in place of a board's own: a stand-in for a board whose microphone has failed.

Switched on by the file data/laptop_mic.on (scripts/laptop_mic_on.bat / _off.bat; checked every 2 s, no restart
needed). While it is on, the server listens to the laptop's default microphone in the background and keeps the
last 30 s in memory. A board's question (hold the button, speak, let go) is then answered from the laptop's audio
of that same moment, the last (board recording length + a margin) seconds, instead of the board's own recording.
To the learner it works exactly as before: Sparky's button, faces, speaker and the conversation log are all
Sparky's own. Delete the file and boards use their own microphone again.

The laptop audio is kept in memory only and never written to disk, like the board's own. Needs `sounddevice`
(deployment/requirements/voice_requirements.txt); without it the switch is ignored and a warning is logged.
"""
import io
import logging
import threading
import time
import wave
from collections import deque
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

RATE = 16000
KEEP_SECONDS = 30.0        # rolling buffer
ACTIVE_SECONDS = 3.0       # counts as on while laptop audio arrived this recently
MARGIN_SECONDS = 3.0       # extra laptop audio before the board's recording: the upload arrives a while after
                           # the button is let go, so without it the first words were cut ("time blue")
TAIL_SECONDS = 0.3         # and a little after the upload arrived, for the last laptop block to come in
MAX_CHUNK_BYTES = 64000    # 2 s of 16-bit audio: the laptop microphone delivers 0.2 s at a time
SWITCH = Path("data/laptop_mic.on")


class RelayMic:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._chunks = deque()          # (arrival time, 16-bit mono PCM bytes)
        self._lock = threading.Lock()

    def add(self, pcm: bytes) -> None:
        if not pcm or len(pcm) > MAX_CHUNK_BYTES:
            return
        if len(pcm) % 2:
            pcm = pcm[:-1]
        now = self._clock()
        with self._lock:
            self._chunks.append((now, pcm))
            while self._chunks and now - self._chunks[0][0] > KEEP_SECONDS:
                self._chunks.popleft()

    def active(self) -> bool:
        with self._lock:
            return bool(self._chunks) and self._clock() - self._chunks[-1][0] <= ACTIVE_SECONDS

    def now(self) -> float:
        return self._clock()

    def recent(self, seconds: float) -> bytes:
        """The laptop audio that arrived in the last `seconds`."""
        end = self._clock()
        return self.between(end - seconds, end)

    def between(self, start: float, end: float) -> bytes:
        """The laptop audio that arrived between two clock readings."""
        with self._lock:
            return b"".join(pcm for t, pcm in self._chunks if start <= t <= end)

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()


relay = RelayMic()


def board_seconds(audio_bytes: bytes, mulaw: bool) -> float:
    """Length of a board recording: a 44-byte WAV header, then 1 (mu-law) or 2 (16-bit) bytes a sample."""
    return max(0, len(audio_bytes) - 44) / (1 if mulaw else 2) / RATE


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def audio_for_board(audio_bytes: bytes, mulaw: bool, mic: Optional[RelayMic] = None,
                    arrived: Optional[float] = None) -> Optional[bytes]:
    """The laptop's audio to use instead of a board's recording, or None to keep the board's own.

    `arrived` is the relay clock when the board's upload arrived (call after waiting TAIL_SECONDS): the window is
    the board's recording length plus MARGIN_SECONDS, ending TAIL_SECONDS after that moment."""
    mic = mic or relay
    if not mic.active():
        return None
    end = (arrived if arrived is not None else mic.now() - TAIL_SECONDS) + TAIL_SECONDS
    seconds = board_seconds(audio_bytes, mulaw) + MARGIN_SECONDS
    pcm = mic.between(end - seconds - TAIL_SECONDS, end)
    if pcm:
        logger.info(f"Relay: {len(pcm) / 2 / RATE:.1f} s of laptop audio for a {board_seconds(audio_bytes, mulaw):.1f} s "
                    f"board recording")
    return to_wav(pcm) if pcm else None


class LaptopMic:
    """Feeds `relay` from the laptop's microphone while SWITCH exists (a background thread watches it)."""

    def __init__(self, mic: RelayMic = relay, switch: Path = SWITCH, poll_seconds: float = 2.0):
        self.mic, self.switch, self.poll = mic, switch, poll_seconds
        self._stream = None
        self._thread = None
        self._stopping = threading.Event()

    def start_watching(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._watch, name="laptop-mic", daemon=True)
            self._thread.start()

    def stop_watching(self) -> None:
        self._stopping.set()
        self._close()

    def _watch(self) -> None:
        while not self._stopping.is_set():
            try:
                wanted = self.switch.exists()
                if wanted and self._stream is None:
                    self._open()
                elif not wanted and self._stream is not None:
                    self._close()
            except Exception as e:                              # never let the watcher die
                logger.warning(f"Laptop microphone: {e}")
                self._close()
            self._stopping.wait(self.poll)

    def _open(self) -> None:
        try:
            import sounddevice as sd
        except ImportError:
            logger.warning("Laptop microphone switched on, but sounddevice is not installed "
                           "(pip install -r deployment/requirements/voice_requirements.txt)")
            self._stopping.wait(30)
            return

        def feed(indata, frames, when, status):
            self.mic.add(bytes(indata))

        self._stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=RATE // 5,
                                         callback=feed)
        self._stream.start()
        logger.info("Laptop microphone ON: Sparky's questions are heard through this laptop")

    def _close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
                self.mic.clear()
                logger.info("Laptop microphone OFF: boards use their own microphone")


laptop_mic = LaptopMic()
