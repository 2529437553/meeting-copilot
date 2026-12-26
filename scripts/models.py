"""Install verified, quantized speech models from their upstream revisions."""

from pathlib import Path
import hashlib, subprocess, sys

ROOT = Path(__file__).resolve().parents[1] / "models"
packs = {
    "live": (
        "sherpa-onnx-streaming-paraformer-bilingual-zh-en",
        "8e40c43232a1c5c66c82111efc5820d3accca11b",
        {
            "encoder.int8.onnx": "81a70226a8934e6ed92aa1d4fc486b428b5398e2f2619ed4897b7294cab90e9a",
            "decoder.int8.onnx": "f3cca9f77bb9d93c8fcbfb63ae617b6b1ee96818df3aa3b151c40658fe38594f",
            "tokens.txt": "59aba8873a2ed1e122c25fee421e25f283b63290efbde85c1f01a853d83cb6e6",
        },
    ),
    "final": (
        "sherpa-onnx-paraformer-zh-2023-09-14",
        "def027084691107096b5ebba69785756d63de6c5",
        {
            "model.int8.onnx": "f36a0433bcf096bd6d6f11b80a3ac8bed110bdca632fe0d731df8d1a84475945",
            "tokens.txt": "59aba8873a2ed1e122c25fee421e25f283b63290efbde85c1f01a853d83cb6e6",
        },
    ),
}


def install(name):
    repo, rev, files = packs[name]
    root = ROOT / name
    root.mkdir(parents=True, exist_ok=True)
    for file, sha in files.items():
        dst = root / file
        if dst.is_file() and (not sha or hashlib.sha256(dst.read_bytes()).hexdigest() == sha):
            continue
        part = dst.with_suffix(".part")
        print("下载", name, file, flush=True)
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--max-time",
                "480",
                "--retry",
                "2",
                f"https://huggingface.co/csukuangfj/{repo}/resolve/{rev}/{file}",
                "-o",
                str(part),
            ],
            check=True,
        )
        actual = hashlib.sha256(part.read_bytes()).hexdigest()
        if (sha and actual != sha) or part.stat().st_size < 70000:
            raise ValueError("校验失败 " + file)
        print(file, actual, flush=True)
        part.replace(dst)


if __name__ == "__main__":
    for name in sys.argv[1:] or packs:
        install(name)
