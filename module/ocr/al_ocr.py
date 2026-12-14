import os
from itertools import groupby

import cv2
import numpy as np
from PIL import Image

from module.base.decorator import cached_property
from module.exception import RequestHumanTakeover
from module.logger import logger


def get_onnx_providers(ort, device):
    if device == 'gpu':
        if 'CUDAExecutionProvider' in ort.get_available_providers():
            return ['CUDAExecutionProvider', 'CPUExecutionProvider']
        logger.warning('CUDA provider unavailable, using CPU for OCR')
    return ['CPUExecutionProvider']


def get_session_options(ort, is_server=False):
    options = ort.SessionOptions()
    # Keep ORT's default parallelism, but sleep between OCR requests.
    options.add_session_config_entry('session.intra_op.allow_spinning', '0')
    options.add_session_config_entry('session.inter_op.allow_spinning', '0')
    # Only the shared server reuses allocations and memory plans across calls.
    options.enable_cpu_mem_arena = is_server
    options.enable_mem_pattern = is_server
    return options


class AlOcr:
    # About 3 MiB for the first 65-channel feature map at height 32.
    BATCH_COLUMNS = 384

    def __init__(self, name, server_device=None):
        self.path = f'./bin/ocr_models/{name}.onnx'
        self._server_device = server_device
        self._loaded_session = None
        self._candidates = None

    @property
    def _session(self):
        # ZeroRPC inspects every model property at startup. Load only on first use.
        if self._loaded_session is None:
            self._loaded_session = self._load_session()
        return self._loaded_session

    def _load_session(self):
        try:
            import onnxruntime as ort
        except (ImportError, OSError) as error:
            logger.critical(f'Cannot load ONNX Runtime. Check the installed OCR dependencies. {error}')
            raise RequestHumanTakeover from error

        if not os.path.isfile(self.path):
            logger.critical(f'OCR model not found: {self.path}')
            raise RequestHumanTakeover
        logger.info(f'Loading OCR model: {self.path}')
        options = get_session_options(ort, is_server=self._server_device is not None)
        providers = get_onnx_providers(ort, self._server_device)
        if 'CUDAExecutionProvider' not in providers:
            return ort.InferenceSession(self.path, sess_options=options, providers=providers)

        # The GPU wheel can advertise CUDA even when the driver or cuDNN is missing.
        from onnxruntime.capi import _pybind_state as ort_state
        try:
            # Avoid exhaustive cuDNN benchmarking for every new line width.
            session = ort.InferenceSession(
                self.path, sess_options=options, providers=providers,
                provider_options=[{'cudnn_conv_algo_search': 'HEURISTIC'}, {}])
        except (RuntimeError, ValueError, OSError, ort_state.Fail, ort_state.RuntimeException,
                ort_state.EPFail) as error:
            logger.warning(f'CUDA session initialization failed, retrying on CPU: {error}')
            return ort.InferenceSession(self.path, sess_options=options, providers=['CPUExecutionProvider'])

        if 'CUDAExecutionProvider' in session.get_providers():
            logger.info('OCR CUDA provider enabled')
        else:
            logger.warning('ONNX Runtime could not enable CUDA, using CPU for OCR')
        return session

    def _run(self, data):
        session = self._session
        inputs = {'data': data}
        if self._server_device != 'gpu':
            return session.run(None, inputs)

        # Some CUDA failures only surface when the first kernel runs.
        from onnxruntime.capi import _pybind_state as ort_state
        try:
            return session.run(None, inputs)
        except (RuntimeError, OSError, ort_state.Fail, ort_state.RuntimeException, ort_state.EPFail) as error:
            if 'CUDAExecutionProvider' not in session.get_providers():
                raise
            logger.warning(f'CUDA inference failed, retrying on CPU: {error}')
            session.set_providers(['CPUExecutionProvider'])
            return session.run(None, inputs)

    @cached_property
    def _alphabet(self):
        # Keep one Unicode string per model. Index 0 is the CTC blank.
        return '\0' + self._session.get_modelmeta().custom_metadata_map['alphabet']

    def _candidate_ids(self, alphabet):
        if alphabet is None:
            return None
        # Whitelists are short. The old inverse dictionary kept the last
        # occurrence of duplicate labels in the Chinese alphabet.
        ids = set()
        for char in alphabet:
            index = self._alphabet.rfind(char)
            if index < 0:
                raise KeyError(char)
            ids.add(index)
        return ids

    def set_cand_alphabet(self, cand_alphabet):
        self._candidates = self._candidate_ids(cand_alphabet)

    @staticmethod
    def _read_image(image):
        if isinstance(image, str):
            with Image.open(image) as source:
                return np.asarray(source.convert('L'))
        if image.ndim == 3:
            if image.shape[2] == 1:
                return image[:, :, 0]
            return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        return image

    @staticmethod
    def _split_lines(image):
        """Group short neighbouring strokes and preserve the CnOcr line margins."""
        if image.mean() < 145:
            image = 255 - image
        height = image.shape[0]
        blanks = np.flatnonzero((image >= 145).all(axis=1))
        bounds = np.r_[0, blanks, height]
        tallest = np.diff(bounds).max()
        spans = []
        pending = None
        for start, end in zip(bounds, bounds[1:]):
            if end - start <= 10:
                continue
            if end - start >= tallest - 2:
                if pending is not None:
                    spans.append(pending)
                    pending = None
                spans.append((start, end))
            elif pending is None:
                pending = (start, end)
            elif end - pending[0] <= tallest + 2:
                pending = (pending[0], end)
            else:
                spans.append(pending)
                pending = (start, end)
        if pending is not None:
            spans.append(pending)

        lines = []
        for i, (start, end) in enumerate(spans):
            margin = 2
            if i:
                margin = min(margin, start - spans[i - 1][1])
            elif len(spans) > 1:
                margin = min(margin, spans[1][0] - end)
            lines.append(image[max(0, start - margin):end + margin])
        return lines

    @classmethod
    def _batches(cls, images):
        images = [cls._read_image(image) for image in images]
        widths = [max(1, round(32 / image.shape[0] * image.shape[1])) for image in images]
        # The backward GRU sees the right padding, so every chunk needs the
        # original maximum width. The two pooling stages need at least 4 pixels.
        padded = max(4, max(widths))
        count = min(len(images), max(1, cls.BATCH_COLUMNS // padded))
        batch = np.empty((count, 1, 32, padded), dtype=np.float32)
        for start in range(0, len(images), count):
            chunk = widths[start:start + count]
            for i, width in enumerate(chunk):
                resized = cv2.resize(images[start + i], (width, 32))
                np.divide(resized, 255, out=batch[i, 0, :, :width], dtype=np.float32)
                batch[i, 0, :, width:] = 0
            yield batch[:len(chunk)], chunk

    def _recognize(self, images, candidates):
        if len(images) == 0:
            return []
        if candidates is not None and not candidates:
            return [[] for _ in images]
        results = []
        for batch, widths in self._batches(images):
            scores, indices = self._run(batch)
            results.extend(self._decode(scores, indices, widths, candidates))
        return results

    def _decode(self, scores, indices, widths, candidates):
        # The full softmax has at most one class above 0.5. Filtering its winner
        # here is equivalent to masking all probabilities before greedy decoding.
        indices[scores <= 0.5] = 0
        lines = indices.reshape(-1, len(widths)).T
        alphabet = self._alphabet
        return [
            [alphabet[i] for i, _ in groupby(line[:width // 4]) if i and (candidates is None or i in candidates)]
            for line, width in zip(lines, widths)
        ]

    def ocr(self, img_fp):
        return self._ocr(img_fp, self._candidates)

    def _ocr(self, img_fp, candidates):
        image = self._read_image(img_fp)
        if min(image.shape) < 2:
            return ''
        return self._recognize(self._split_lines(image), candidates)

    def ocr_for_single_line(self, img_fp):
        return self.ocr_for_single_lines([img_fp])[0]

    def ocr_for_single_lines(self, img_list):
        return self._recognize(img_list, self._candidates)

    # Keep an atomic request's whitelist local, including when sharing the RPC server.
    def atomic_ocr(self, img_fp, cand_alphabet=None):
        return self._ocr(img_fp, self._candidate_ids(cand_alphabet))

    def atomic_ocr_for_single_line(self, img_fp, cand_alphabet=None):
        return self.atomic_ocr_for_single_lines([img_fp], cand_alphabet)[0]

    def atomic_ocr_for_single_lines(self, img_list, cand_alphabet=None):
        return self._recognize(img_list, self._candidate_ids(cand_alphabet))

    def debug(self, img_list):
        lines = [(np.hstack(batch[:, 0]) * 255).astype(np.uint8) for batch, _ in self._batches(img_list)]
        Image.fromarray(np.hstack(lines)).show()
