import base64
from abc import ABCMeta, abstractmethod
from typing import List, Union

import cv2
import numpy as np


class ImageHash(metaclass=ABCMeta):
    EQ_THRES: int = 0

    def __init__(self, image, size=8):
        self.digest = image if isinstance(image, bytes) else self.gen_hash(image, size)

    @property
    def code(self) -> str:
        """Return the unpadded Base64 form used in the hash CSV."""
        return base64.b64encode(self.digest).decode("ascii").rstrip("=")

    @classmethod
    @abstractmethod
    def gen_hash(cls, image: np.ndarray, size: int = 8) -> bytes:
        pass

    @staticmethod
    def distance(left, right) -> int:
        left_bits = int.from_bytes(left.digest, "big")
        right_bits = int.from_bytes(right.digest, "big")
        return bin(left_bits ^ right_bits).count("1")

    def __eq__(self, __o) -> bool:
        if type(self) is not type(__o):
            return NotImplemented
        return (
            len(self.digest) == len(__o.digest)
            and ImageHash.distance(self, __o) <= self.EQ_THRES
        )

    def __repr__(self) -> str:
        return self.code


class pHash(ImageHash):
    EQ_THRES = 95

    @staticmethod
    def _pre_process(image: np.ndarray, size: int) -> np.ndarray:
        """Return the low-frequency DCT coefficients of an RGB portrait."""
        resized = cv2.resize(image, (size * 4, size * 4), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(resized, cv2.COLOR_RGB2GRAY).astype(np.float32)
        return cv2.dct(gray)[:size, :size]

    @staticmethod
    def _gen_hash(coefficients: np.ndarray) -> np.ndarray:
        """Pack each low-frequency DCT plane independently over the last two axes."""
        height, width = coefficients.shape[-2:]
        leading = coefficients.shape[:-2]
        bits = np.zeros(coefficients.shape, dtype=np.uint8)
        for y in (slice(0, height // 2), slice(height // 2, height)):
            for x in (slice(0, width // 2), slice(width // 2, width)):
                block = coefficients[..., y, x]
                samples = block.reshape(leading + (block.shape[-2] * block.shape[-1],))
                if y.start == x.start == 0:
                    # Exclude the DC coefficient from the first quadrant's median.
                    samples = samples[..., 1:]
                    if not samples.shape[-1]:
                        continue

                lower = (samples.shape[-1] - 1) // 2
                upper = samples.shape[-1] // 2
                partitioned = np.partition(samples, (lower, upper), axis=-1)
                median = (partitioned[..., lower] + partitioned[..., upper]) * 0.5
                bits[..., y, x] = block > median[..., None, None]

        bits[..., 0, 0] = 0
        return np.packbits(bits.reshape(leading + (height * width,)), axis=-1)

    @classmethod
    def gen_hash(cls, image: np.ndarray, size: int = 8) -> bytes:
        return cls._gen_hash(cls._pre_process(image, size)).tobytes()

    @classmethod
    def gen_hash_batch(cls, images: Union[np.ndarray, List[np.ndarray]], size: int = 8) -> List[bytes]:
        if not len(images):
            return []
        coefficients = np.empty((len(images), size, size), dtype=np.float32)
        for i, image in enumerate(images):
            coefficients[i] = cls._pre_process(image, size)
        return [row.tobytes() for row in cls._gen_hash(coefficients)]
