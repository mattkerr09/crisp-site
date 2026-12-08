#!/usr/bin/env python3
"""Split the selected, parity-tested model files into <=40,000,000-byte parts.

Run after export_sam21_tiny.py and parity_sam21.py. Supply both --encoder and
--decoder for the chosen variant. With neither, writes the people-only manifest
with an explicit object-mode pending state. All hashes and byte sizes come from
the actual files. No network or ML dependencies are used. Existing model parts
are retained because a previous page may still need them; review stale files
before shipping. Runtime files must already have been copied to vendor/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SITE = Path(__file__).resolve().parents[2]
TOOL = SITE / 'tools/background-remover'
PART_BYTES = 40000000
RUNTIME_FILES = {
    'people': ['mediapipe/vision_bundle.mjs', 'mediapipe/vision_wasm_internal.mjs',
               'mediapipe/vision_wasm_internal.wasm'],
    'object': ['onnxruntime/ort.webgpu.mjs', 'onnxruntime/ort-wasm-simd-threaded.asyncify.mjs',
               'onnxruntime/ort-wasm-simd-threaded.asyncify.wasm'],
}


def split(source, name, target, part_bytes=PART_BYTES):
    if not 1 <= part_bytes <= PART_BYTES:
        raise ValueError('Parts must be between 1 and 40,000,000 bytes')
    digest, size, parts = hashlib.sha256(), 0, []
    with Path(source).open('rb') as stream:
        for index in range(1, 10000):
            data = stream.read(part_bytes)
            if not data:
                break
            digest.update(data)
            size += len(data)
            filename = f'{name}.part{index:03d}.bin'
            path = target / filename
            path.write_bytes(data)
            parts.append({'name': filename, 'bytes': len(data)})
        else:
            raise ValueError('The model has too many parts')
    if not size:
        raise ValueError('Model files must not be empty')
    return {'name': name, 'bytes': size, 'sha256': digest.hexdigest(), 'parts': parts}


def runtime_manifest(tool, include_object):
    result = {}
    for mode in (('people', 'object') if include_object else ('people',)):
        files = RUNTIME_FILES[mode]
        result[mode] = []
        for name in files:
            data = (tool / 'vendor' / name).read_bytes()
            result[mode].append({'url': '/tools/background-remover/vendor/' + name,
                                 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--people', type=Path, required=True)
    parser.add_argument('--encoder', type=Path)
    parser.add_argument('--decoder', type=Path)
    parser.add_argument('--tool', type=Path, default=TOOL)
    args = parser.parse_args()
    if bool(args.encoder) != bool(args.decoder):
        parser.error('Supply both --encoder and --decoder, or neither')
    target = args.tool / 'models'
    target.mkdir(parents=True, exist_ok=True)
    models = [split(args.people, 'people', target)]
    if args.encoder:
        models += [split(args.encoder, 'sam_encoder', target), split(args.decoder, 'sam_decoder', target)]
    manifest = {'version': 1, 'object_ready': bool(args.encoder), 'models': models,
                'runtimes': runtime_manifest(args.tool, bool(args.encoder))}
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    for name, files in manifest['runtimes'].items():
        model_size = sum(m['bytes'] for m in models if (m['name'] == 'people') == (name == 'people'))
        print(f'{name}: runtime {sum(f["bytes"] for f in files)} bytes; models {model_size} bytes')
    if not args.encoder:
        print('SAM export pending. This manifest includes only the people model.')


if __name__ == '__main__':
    main()
