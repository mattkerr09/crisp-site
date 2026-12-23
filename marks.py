"""Letter-like marks in upscaled frames: 16x16 tiles with a new dark stroke where the source (and the eight tiles round it) is soft."""
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def grey(p, size=None):
    im = Image.open(p).convert("L")
    return np.asarray(im.resize(size, Image.LANCZOS) if size else im).astype(float)


def tiles(a):
    c = np.cumsum(np.cumsum(np.pad(a, ((9, 8), (9, 8)), mode="reflect"), 0), 1)
    fine = a - (c[17:, 17:] - c[:-17, 17:] - c[17:, :-17] + c[:-17, :-17]) / 289
    h, w = fine.shape
    return fine[:h // 16 * 16, :w // 16 * 16].reshape(h // 16, 16, w // 16, 16).transpose(0, 2, 1, 3).reshape(h // 16, w // 16, 256)


def marks(src, out):
    o = Image.open(out)
    s, r = tiles(grey(src, o.size)), tiles(grey(out))
    d = s.std(2)
    h, w = d.shape
    n = np.pad(d, 1, mode="edge")
    around = np.max([n[y:y + h, x:x + w] for y in range(3) for x in range(3)], axis=0)
    return int(((around < 8) & (s.min(2) - r.min(2) > 12)).sum())


if __name__ == "__main__":
    src = Path(sys.argv[1])
    for d in sys.argv[2:]:
        print(d, {p.stem: marks(p, Path(d) / p.name) for p in sorted(src.glob("*.png"))})
