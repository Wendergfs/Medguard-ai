"""Original BGE CPU baseline. No implicit network downloads."""

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np
from fastembed import TextEmbedding
from tokenizers import Tokenizer

MODEL = "BAAI/bge-small-en-v1.5"
REV = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
ROOT = Path(os.getenv("BGE_DIR", "data/bge"))
PREFIX = "Represent this sentence for searching relevant passages: "
FILES = {
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",  # noqa: E501
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",  # noqa: E501
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",  # noqa: E501
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",  # noqa: E501
}


@lru_cache
def tokenizer():
    for name, digest in FILES.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Wrong artifact " + name)
    t = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    t.no_truncation()
    t.no_padding()
    return t


@lru_cache
def engine():
    tokenizer()
    return TextEmbedding(
        MODEL, specific_model_path=str(ROOT), local_files_only=True, threads=3
    )


def windows(body):
    t = tokenizer()
    offsets = t.encode(body, add_special_tokens=False).offsets
    n = len(offsets)
    if not n:
        raise ValueError("Empty token sequence")
    start = 0
    while start < n:
        end = min(start + 510, n)
        while True:
            part = body[
                offsets[start][0] if start else 0 : offsets[end - 1][1]
                if end < n
                else len(body)
            ]
            if len(t.encode(part).ids) <= 512:
                break
            end -= 1
        yield start, end, n, part
        if end == n:
            break
        start = end - 48


class TokenLimit(ValueError):
    pass


def encode(strings: list[str]):
    if any(len(tokenizer().encode(s).ids) > 512 for s in strings):
        raise TokenLimit("BGE token limit")
    a = np.stack(list(engine().embed(strings, batch_size=len(strings))))
    if a.shape != (len(strings), 384) or not np.allclose(
        np.linalg.norm(a, axis=1), 1, atol=1e-5
    ):
        raise ValueError("Invalid BGE vectors")
    return a.tolist()


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    for name, digest in FILES.items():
        url = f"https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/resolve/{REV}/{name}"  # noqa: E501
        data = (
            httpx.get(url, follow_redirects=True, timeout=180)
            .raise_for_status()
            .content
        )
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(name)
        (ROOT / name).write_bytes(data)
    print(len(encode([PREFIX + "pharmaceutical evidence"])[0]))
