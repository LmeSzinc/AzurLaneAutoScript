"""Build the five self-contained DenseNet-lite-GRU inference models.

Run from the repository root. Offline conversion was tested with Python 3.7.6,
MXNet 1.6.0, NumPy 1.16.6, ONNX 1.12.0 and protobuf 3.20.1.

Extract the original CnOCR checkpoints and write ONNX models to bin/ocr_models.

    source_dir=$(mktemp -d)
    git archive b3b663c70 bin/cnocr_models | tar -x -C "$source_dir"
    python dev_tools/ocr/convert.py "$source_dir/bin/cnocr_models"
"""
import argparse
import json
from ast import literal_eval
from pathlib import Path

import mxnet as mx
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper


def convert(directory, fp16=True):
    checkpoint, = directory.glob('*.params')
    symbol, = directory.glob('*-symbol.json')
    nodes = json.loads(symbol.read_text(encoding='utf-8'))['nodes']
    weights = {k.split(':')[1]: v.asnumpy() for k, v in mx.nd.load(str(checkpoint)).items()}
    labels = (directory / 'label_cn.txt').read_text(encoding='utf-8').replace('<space>', ' ').splitlines()
    if any(len(c) != 1 for c in labels) or len(labels) + 1 != len(weights['pred_fc_bias']):
        raise ValueError(f'Invalid alphabet in {directory}')

    ops = []
    tensors = []

    def op(kind, inputs, output, **attrs):
        ops.append(helper.make_node(kind, inputs, [output], **attrs))

    def constant(name, data, compact=False):
        # ORT folds these constant casts when loading. CPU operators stay in FP32.
        if fp16 and compact:
            tensors.append(numpy_helper.from_array(data.astype(np.float16), name + '_half'))
            op('Cast', [name + '_half'], name, to=TensorProto.FLOAT)
        else:
            tensors.append(numpy_helper.from_array(data, name))

    # Follow the DenseNet skip connections up to the first reshape.
    for node in nodes:
        kind = node['op']
        if kind == 'null':
            continue
        inputs = [nodes[i]['name'] for i, _, _ in node['inputs']]
        if kind == 'Reshape':
            features = inputs[0]
            break
        name = node['name']
        attrs = node['attrs']
        if kind == 'Convolution':
            constant(inputs[1], weights[inputs[1]])
            op('Conv', inputs, name, strides=literal_eval(attrs['stride']),
               pads=literal_eval(attrs['pad']) * 2, group=int(attrs['num_group']))
        elif kind == 'BatchNorm':
            for key in inputs[1:]:
                constant(key, weights[key])
            op('BatchNormalization', inputs, name, epsilon=float(attrs['eps']))
        elif kind == 'Activation' and attrs['act_type'] == 'relu':
            op('Relu', inputs, name)
        elif kind == 'Concat':
            op('Concat', inputs, name, axis=int(attrs['dim']))
        elif kind == 'Pooling' and attrs['pool_type'] == 'max':
            op('MaxPool', inputs, name, kernel_shape=literal_eval(attrs['kernel']),
               strides=literal_eval(attrs['stride']))
        else:
            raise ValueError(f'Unexpected DenseNet node {name} ({kind})')

    # NCHW -> W,N,C*H. Keep both time and batch dimensions dynamic.
    op('Transpose', [features], 'time_first', perm=[3, 0, 1, 2])
    constant('sequence_shape', np.array([0, 0, -1], dtype=np.int64))
    op('Reshape', ['time_first', 'sequence_shape'], 'sequence')

    def gates(suffix):
        # MXNet packs reset/update/candidate, ONNX packs update/reset/candidate.
        pair = np.stack([weights[f'gru0_{direction}0_{suffix}'] for direction in 'lr'])
        reset, update, candidate = np.split(pair, 3, axis=1)
        return np.concatenate([update, reset, candidate], axis=1)

    hidden = weights['gru0_l0_h2h_weight'].shape[1]
    # Rounding convolutions or the Japanese GRU changed threshold crossings
    # on mixed-width batches. Preserve their original precision.
    compact_gru = directory.name != 'jp'
    constant('W', gates('i2h_weight'), compact=compact_gru)
    constant('R', gates('h2h_weight'), compact=compact_gru)
    constant('B', np.concatenate([gates('i2h_bias'), gates('h2h_bias')], axis=1))
    op('GRU', ['sequence', 'W', 'R', 'B'], 'gru', direction='bidirectional',
       hidden_size=hidden, linear_before_reset=1)
    op('Transpose', ['gru'], 'paired', perm=[0, 2, 1, 3])
    constant('fc_shape', np.array([-1, 2 * hidden], dtype=np.int64))
    op('Reshape', ['paired', 'fc_shape'], 'flat')
    constant('fc_weight', weights['pred_fc_weight'], compact=True)
    constant('fc_bias', weights['pred_fc_bias'])
    op('Gemm', ['flat', 'fc_weight', 'fc_bias'], 'logits', transB=1)
    op('Softmax', ['logits'], 'probabilities', axis=1)

    # Only one class can clear the strict 0.5 threshold, including with a whitelist.
    constant('k', np.array([1], dtype=np.int64))
    ops.append(helper.make_node('TopK', ['probabilities', 'k'], ['scores', 'indices'], axis=1))
    graph = helper.make_graph(
        ops, directory.name,
        [helper.make_tensor_value_info('data', TensorProto.FLOAT, ['batch', 1, 32, 'width'])],
        [helper.make_tensor_value_info('scores', TensorProto.FLOAT, ['steps', 1]),
         helper.make_tensor_value_info('indices', TensorProto.INT64, ['steps', 1])],
        initializer=tensors,
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)], ir_version=7)
    helper.set_model_props(model, {'alphabet': ''.join(labels)})
    onnx.checker.check_model(model)
    return model


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, default=Path('bin/ocr_models'))
    parser.add_argument('--fp32', action='store_true', help='Keep full precision weights for comparison')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name in ('azur_lane', 'azur_lane_jp', 'cnocr', 'jp', 'tw'):
        path = args.output / f'{name}.onnx'
        onnx.save(convert(args.source / name, fp16=not args.fp32), str(path))
        print(path, path.stat().st_size)
