"""In-memory 16 kHz mono PCM. Fast first pass, one final sentence after a pause."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "models"


class Decoder:
    def __init__(self):
        import sherpa_onnx as asr, numpy as np

        self.np = np
        path = lambda x: str(ROOT / x)
        self.live = asr.OnlineRecognizer.from_paraformer(
            tokens=path("live/tokens.txt"),
            encoder=path("live/encoder.int8.onnx"),
            decoder=path("live/decoder.int8.onnx"),
            num_threads=2,
        )
        self.final = asr.OfflineRecognizer.from_paraformer(
            tokens=path("final/tokens.txt"), paraformer=path("final/model.int8.onnx"), num_threads=2
        )
        self.reset()

    def reset(self):
        self.stream = self.live.create_stream()
        self.audio = []
        self.active = 0
        self.quiet = 0
        self.length = 0
        self.partial = ""

    def feed(self, data):
        np = self.np
        a = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
        if not a.size:
            return
        rms = float(np.sqrt(np.mean(a * a)))
        self.audio.append(a)
        if rms > 0.006:
            self.active += len(a)
            self.quiet = 0
        else:
            self.quiet += len(a)
        if not self.active:
            self.audio = self.audio[-4:]
            return
        for b in self.audio if not self.length else [a]:
            self.stream.accept_waveform(16000, b)
            self.length += len(b)
        while self.live.is_ready(self.stream):
            self.live.decode_stream(self.stream)
        self.partial = self.live.get_result(self.stream)
        if self.quiet >= 12000 or self.length > 16000 * 28:
            return self.finish()

    def finish(self):
        if self.active < 2400:
            self.reset()
            return
        stream = self.final.create_stream()
        stream.accept_waveform(16000, self.np.concatenate(self.audio))
        self.final.decode_stream(stream)
        text = (stream.result.text or self.partial).strip()
        self.reset()
        return text
