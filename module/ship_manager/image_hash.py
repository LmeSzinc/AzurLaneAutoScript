from abc import ABCMeta, abstractmethod

import cv2
import numpy as np


class ImageHash(metaclass=ABCMeta):
    EQ_THRES: int = 0
    code: str = ""

    def __init__(self, image, size=8):
        self.code = image if isinstance(image, str) else self._gen_hash(image, size)

    @abstractmethod
    def _gen_hash(self, image, size=8) -> str:
        pass

    @staticmethod
    def distance(__x, __y) -> int:
        if isinstance(__x, ImageHash):
            __x = int(__x.code, 16)
        elif isinstance(__x, str):
            __x = int(__x, 16)

        if isinstance(__y, ImageHash):
            __y = int(__y.code, 16)
        elif isinstance(__y, str):
            __y = int(__y, 16)

        return bin(__x ^ __y).count("1")

    def __eq__(self, __o) -> bool:
        if type(self) is not type(__o):
            return NotImplemented
        return (
            len(self.code) == len(__o.code)
            and ImageHash.distance(self, __o) <= self.EQ_THRES
        )

    def __repr__(self) -> str:
        return self.code


class pHash(ImageHash):
    EQ_THRES = 95

    @staticmethod
    def gen_hash(image, size=8):
        image = cv2.resize(
            image,
            (size * 4, size * 4),
            interpolation=cv2.INTER_AREA,
        )
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
        dct = cv2.dct(gray)
        roi = dct[:size, :size]
        bits = np.zeros((size, size), dtype=np.uint8)
        half = size // 2

        blocks = [
            (0, half, 0, half),
            (0, half, half, size),
            (half, size, 0, half),
            (half, size, half, size),
        ]

        for y0, y1, x0, x1 in blocks:
            block = roi[y0:y1, x0:x1]

            if y0 == 0 and x0 == 0:
                median = np.median(block.reshape(-1)[1:])
                block_bits = (block > median).astype(np.uint8)
                block_bits[0, 0] = 0
            else:
                median = np.median(block)
                block_bits = (block > median).astype(np.uint8)

            bits[y0:y1, x0:x1] = block_bits

        return "".join(
            f"{i:>02x}"
            for i in np.packbits(bits.reshape(-1))
        )

    def _gen_hash(self, image, size=8) -> str:
        return pHash.gen_hash(image, size)

