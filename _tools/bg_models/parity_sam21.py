#!/usr/bin/env python3
"""Compare exported masks against SAM2ImagePredictor on a local photo folder.

This is export fidelity IoU, not the field's SA-V J&F video benchmark or a claim
about cut-out quality. It compares the mask at each model's highest IoU score,
thresholded at zero after bilinear upsampling, before guided refinement. Every
photo is capped at 24 MP for export and at 2048 on its long side for inference,
matching the browser. Tests single keep clicks, multiple keeps, and keep/remove
prompts. The TSV includes each case and mean/worst per variant. No photo is sent.

Run in the same scratch environment as export_sam21_tiny.py. The smallest pair
with mean >= .97 and worst >= .90 passes; exit 1 if no pair passes. Browser
WebGPU/WASM parity and a real-photo visual review are still required.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from export_sam21_tiny import CONTRACT, build, read_contract


def cap(width, height, pixels=24000000, long_side=float('inf')):
    scale = min(1, (pixels / (width * height)) ** 0.5, long_side / max(width, height))
    return max(1, int(width * scale)), max(1, int(height * scale))


def mask_iou(a, b):
    import numpy as np
    union = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / union) if union else 1.0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--photos', type=Path, required=True)
    parser.add_argument('--tsv', type=Path, required=True)
    parser.add_argument('--contract', type=Path, default=CONTRACT)
    args = parser.parse_args()
    import numpy as np
    import onnxruntime as ort
    from PIL import Image, ImageOps
    import torch
    import torch.nn.functional as functional
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    torch.set_num_threads(1)
    contract = read_contract(args.contract)
    assert read_contract(args.models / 'contract.json') == contract, 'Export contract differs from the source'
    predictor = SAM2ImagePredictor(build(args.checkpoint, contract))
    variants = {}
    for name in ('fp32', 'fp16', 'int8'):
        enc = args.models / f'encoder-{name}.onnx'
        dec = args.models / f'decoder-{"fp32" if name == "int8" else name}.onnx'
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        variants[name] = (ort.InferenceSession(str(enc), options, providers=['CPUExecutionProvider']),
                          ort.InferenceSession(str(dec), options, providers=['CPUExecutionProvider']),
                          enc.stat().st_size + dec.stat().st_size)
    photos = sorted(p for p in args.photos.iterdir() if p.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp'})
    if not photos:
        raise SystemExit('No JPEG, PNG or WebP photos were found. No scores were written.')
    rows, scores = [], {name: [] for name in variants}
    for path in photos:
        with Image.open(path) as source:
            photo = ImageOps.exif_transpose(source).convert('RGB')
            export_size = cap(*photo.size)
            photo = photo.resize(export_size, Image.Resampling.BILINEAR)
            work_size = cap(*photo.size, pixels=float('inf'), long_side=2048)
            photo = photo.resize(work_size, Image.Resampling.BILINEAR)
            rgb = np.asarray(photo)
        h, w = rgb.shape[:2]
        predictor.set_image(rgb)
        input_image = predictor._transforms(rgb).unsqueeze(0).numpy()
        encoded = {name: enc.run(list(contract['encoder']['outputs']),
                                  {next(iter(contract['encoder']['inputs'])): input_image})
                   for name, (enc, _, _) in variants.items()}
        cases = [([(0.5, 0.5)], [1]), ([(0.25, 0.5)], [1]),
                 ([(0.5, 0.5), (0.6, 0.6)], [1, 1]),
                 ([(0.5, 0.5), (0.1, 0.1)], [1, 0])]
        for case, (normalized, labels) in enumerate(cases):
            coords = np.asarray(normalized, np.float32) * [w, h]
            reference, quality, _ = predictor.predict(coords.astype(np.float32), np.asarray(labels),
                                                      multimask_output=True, return_logits=True)
            reference = reference[int(quality.argmax())] > contract['mask_threshold']
            framed = np.concatenate([coords / [w, h] * contract['preprocess']['size'],
                                     [contract['preprocess']['padding_point']]], axis=0)[None].astype(np.float32)
            padded_labels = np.asarray([labels + [contract['preprocess']['padding_label']]], np.float32)
            for name, (_, dec, _) in variants.items():
                feeds = dict(zip(contract['encoder']['outputs'], encoded[name]))
                point_names = list(contract['decoder']['inputs'])[3:]
                feeds.update(dict(zip(point_names, [framed, padded_labels])))
                logits, quality = dec.run(list(contract['decoder']['outputs']), feeds)
                best = int(quality[0].argmax())
                full = functional.interpolate(torch.from_numpy(logits[:, best:best + 1]),
                                              (h, w), mode='bilinear', align_corners=False)[0, 0].numpy()
                value = mask_iou(reference, full > contract['mask_threshold'])
                scores[name].append(value)
                rows.append([name, path.name, case, f'{value:.8f}', '', '', ''])
    passing = []
    for name, values in scores.items():
        mean, worst = sum(values) / len(values), min(values)
        size = variants[name][2]
        passed = mean >= 0.97 and worst >= 0.90
        rows.append([name, 'SUMMARY', '', '', f'{mean:.8f}', f'{worst:.8f}', str(size)])
        print(f'{name}: mean IoU {mean:.6f}; worst {worst:.6f}; {size} bytes; {"PASS" if passed else "NOT YET"}')
        if passed:
            passing.append((size, name))
    with args.tsv.open('w', newline='') as output:
        writer = csv.writer(output, delimiter='\t')
        writer.writerow(['variant', 'photo', 'case', 'iou', 'mean_iou', 'worst_iou', 'pair_bytes'])
        writer.writerows(rows)
    if not passing:
        raise SystemExit('NOT YET: no export met the fidelity thresholds. Inspect case rows before selecting a model.')
    print(f'Smallest passing pair: {min(passing)[1]}. Validate in a real browser before shipping.')


if __name__ == '__main__':
    main()
