#!/usr/bin/env python3
"""Export SAM 2.1 Tiny for the browser. Run only in Claude's scratch environment.

Requires torch, installed sam2 from the supplied revision, onnx, onnxruntime,
onnxconverter-common and numpy. No downloading or package installation is done here.

The contract owns all public names and shapes. The browser first limits mask work
to a 2048-pixel copy, then uses the predictor's square 1024 bilinear antialias
resize and ImageNet mean/std normalization. This is the normalization convention,
not a new model or new training data. Padding is only the UI coordinate frame;
it is mapped back to the predictor's square frame before inference.

Avoid fused SDPA/FlashAttention by expanding to MatMul, scaling and Softmax.
Avoid ScatterND from prompt coordinate assignment with elementwise division.
Avoid NonZero and boolean indexing with Where. No video memory, RoPE complex ops,
GridSample, connected components or custom CUDA ops enter either graph. Only
MatMul/Gemm weights are dynamically quantized, avoiding ConvInteger. Int8 adds
MatMulInteger/DynamicQuantizeLinear; use WASM if WebGPU rejects these. Browser
backend support and accuracy must be checked, not inferred from an export.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path

CONTRACT = Path(__file__).with_name('contract.json')
AVOIDED_OPS = {'NonZero', 'ScatterND', 'GridSample', 'ATen', 'If', 'Loop', 'ConvInteger'}


def read_contract(path=CONTRACT):
    contract = json.loads(Path(path).read_text())
    assert contract['opset'] == 17
    assert contract['io_dtype'] == 'float32'
    assert contract['preprocess']['resize'] == 'square-bilinear-antialias'
    return contract


def build(checkpoint, contract):
    from sam2.build_sam import build_sam2
    return build_sam2(contract['config'], str(checkpoint), device='cpu',
                      apply_postprocessing=False).eval()


def wrappers(model, contract):
    import torch
    from torch import nn

    class Encoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.model = model

        def forward(self, image):
            backbone = self.model.forward_image(image)
            _, features, _, _ = self.model._prepare_backbone_features(backbone)
            if self.model.directly_add_no_mem_embed:
                features[-1] = features[-1] + self.model.no_mem_embed
            sizes = [(256, 256), (128, 128), (64, 64)]
            features = [feat.permute(1, 2, 0).reshape(1, -1, *size)
                        for feat, size in zip(features, sizes)]
            return features[-1], features[0], features[1]

    class Decoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.prompt = model.sam_prompt_encoder
            self.decoder = model.sam_mask_decoder
            self.register_buffer('dense_pe', self.prompt.get_dense_pe())

        def forward(self, image_embed, high_res_feats_0, high_res_feats_1,
                    point_coords, point_labels):
            # The caller supplies exactly one padding point with label -1.
            # The +0.5 applies to real points as in PromptEncoder._embed_points.
            normalized = (point_coords + 0.5) / contract['preprocess']['size']
            sparse = self.prompt.pe_layer._pe_encoding(normalized)
            sparse = torch.where((point_labels == -1).unsqueeze(-1),
                                 self.prompt.not_a_point_embed.weight, sparse)
            for label in range(4):
                sparse = torch.where((point_labels == label).unsqueeze(-1),
                                     sparse + self.prompt.point_embeddings[label].weight, sparse)
            dense = self.prompt.no_mask_embed.weight.reshape(1, -1, 1, 1).expand(1, -1, 64, 64)
            masks, scores, _, _ = self.decoder(
                image_embeddings=image_embed, image_pe=self.dense_pe,
                sparse_prompt_embeddings=sparse, dense_prompt_embeddings=dense,
                multimask_output=contract['multimask_output'], repeat_image=False,
                high_res_features=[high_res_feats_0, high_res_feats_1])
            return masks, scores

    return Encoder().eval(), Decoder().eval()


@contextmanager
def portable_attention():
    import torch
    import torch.nn.functional as functional
    original = functional.scaled_dot_product_attention

    def attention(query, key, value, attn_mask=None, dropout_p=0.0,
                  is_causal=False, scale=None, enable_gqa=False):
        assert attn_mask is None and not is_causal and dropout_p == 0 and not enable_gqa
        factor = scale if scale is not None else query.shape[-1] ** -0.5
        return torch.softmax((query @ key.transpose(-2, -1)) * factor, dim=-1) @ value

    functional.scaled_dot_product_attention = attention
    try:
        yield
    finally:
        functional.scaled_dot_product_attention = original


def audit(path, contract, graph):
    import onnx
    model = onnx.load(str(path))
    onnx.checker.check_model(model)
    bad = {node.op_type for node in model.graph.node} & AVOIDED_OPS
    if bad:
        raise RuntimeError(f'{path.name}: unsupported export operations: {sorted(bad)}')
    if any(node.domain not in ('', 'ai.onnx') for node in model.graph.node):
        raise RuntimeError(f'{path.name}: custom-domain operations are not allowed')
    for kind in ('inputs', 'outputs'):
        values = list(model.graph.input if kind == 'inputs' else model.graph.output)
        expected = contract[graph][kind]
        assert [v.name for v in values] == list(expected), (path, kind)
        for value in values:
            assert value.type.tensor_type.elem_type == onnx.TensorProto.FLOAT, (path, value.name)
            shape = [d.dim_param or d.dim_value for d in value.type.tensor_type.shape.dim]
            assert shape == expected[value.name], (path, value.name, shape)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--contract', type=Path, default=CONTRACT)
    args = parser.parse_args()
    import torch
    import onnx
    from onnxconverter_common import float16
    from onnxruntime.quantization import QuantType, quantize_dynamic

    torch.set_num_threads(1)
    contract = read_contract(args.contract)
    model = build(args.checkpoint, contract)
    encoder, decoder = wrappers(model, contract)
    args.out.mkdir(parents=True, exist_ok=True)
    image = torch.zeros(*next(iter(contract['encoder']['inputs'].values())))
    with torch.no_grad(), portable_attention():
        encoded = encoder(image)
        coords = torch.tensor([[[512.0, 512.0], [0.0, 0.0]]])
        labels = torch.tensor([[1.0, -1.0]])
        for name, module, example in [('encoder', encoder, (image,)),
                                      ('decoder', decoder, (*encoded, coords, labels))]:
            path = args.out / f'{name}-fp32.onnx'
            dynamic = {'point_coords': {1: 'N'}, 'point_labels': {1: 'N'}} if name == 'decoder' else None
            torch.onnx.export(module, example, str(path), opset_version=contract['opset'],
                              input_names=list(contract[name]['inputs']),
                              output_names=list(contract[name]['outputs']),
                              dynamic_axes=dynamic, do_constant_folding=True, dynamo=False)
            audit(path, contract, name)
            half = float16.convert_float_to_float16(onnx.load(str(path)), keep_io_types=True)
            half_path = args.out / f'{name}-fp16.onnx'
            onnx.save(half, str(half_path))
            audit(half_path, contract, name)
    quantize_dynamic(str(args.out / 'encoder-fp32.onnx'), str(args.out / 'encoder-int8.onnx'),
                     weight_type=QuantType.QInt8, op_types_to_quantize=['MatMul', 'Gemm'])
    audit(args.out / 'encoder-int8.onnx', contract, 'encoder')
    (args.out / 'contract.json').write_text(json.dumps(contract, indent=2) + '\n')
    print('Exported fp32 and fp16 pairs, and int8 encoder. Int8 uses decoder-fp32.onnx.')
    print('Run parity_sam21.py before selecting files for split_and_manifest.py.')


if __name__ == '__main__':
    main()
