"""Install the exact optional search model into this copy of Pereplet."""
from hashlib import file_digest
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen


MODEL_ROOT = Path(__file__).resolve().parents[1] / 'data/models/e5'
BASE_URL = 'https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/'
ASSETS = {
    'model.onnx': ('onnx/model_quantized.onnx', 'f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193'),
    'tokenizer.json': ('tokenizer.json', '0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39'),
}


def checksum(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def install():
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    for name, (remote, digest) in ASSETS.items():
        dest = MODEL_ROOT / name
        if dest.is_file() and checksum(dest) == digest:
            continue
        with tempfile.TemporaryDirectory(dir=MODEL_ROOT) as staging:
            candidate = Path(staging) / name
            with urlopen(BASE_URL + remote, timeout=90) as response, candidate.open('wb') as output:
                shutil.copyfileobj(response, output)
            if checksum(candidate) != digest:
                raise ValueError(f'Checksum mismatch for {remote}')
            candidate.replace(dest)
        print(f'Installed {name}')


if __name__ == '__main__':
    install()
