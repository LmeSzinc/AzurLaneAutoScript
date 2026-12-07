"""Formatting tests for CounterOcr in module.os_shop.item.

CounterOcr.format_result only rewrites one raw OCR string into [current, total],
and the parent Ocr.ocr is mocked in the CounterOcr.ocr tests, so no image
processing and no OCR model is involved.
"""
from unittest.mock import patch

import pytest

from module.os_shop.item import CounterOcr


class TestFormatResult:
    @pytest.mark.parametrize('result, expected', [
        ('14/15', [14, 15]),
        ('0/0', [0, 0]),
        ('01/02', [1, 2]),
        ('10/610', [10, 610]),
        # A result missing its denominator used to crash with
        # ValueError: invalid literal for int() with base 10: ''
        ('2/', [0, 0]),
        # A result without the slash is invalid but must not raise
        ('2', [0, 0]),
        # Missing current or total
        ('/15', [0, 0]),
        ('14/', [0, 0]),
        # Separator only
        ('/', [0, 0]),
        ('', [0, 0]),
        # Surrounding noise is ignored
        (' 6/6 ', [6, 6]),
    ])
    def test_single_result(self, result, expected):
        assert CounterOcr.format_result(result) == expected


class TestCounterOcrFormatting:
    ocr = CounterOcr([], name='Test_counter_ocr')

    def ocr_result(self, result):
        """Run CounterOcr.ocr with the parent OCR call mocked."""
        with patch('module.os_shop.item.Ocr.ocr', return_value=result):
            return self.ocr.ocr(None, direct_ocr=True)

    def test_list_result(self):
        assert self.ocr_result(['6/6', '2/']) == [[6, 6], [0, 0]]

    def test_single_result(self):
        assert self.ocr_result('14/15') == [14, 15]

    @pytest.mark.parametrize('raw, expected', [
        ('I4/IS', '14/15'),
        ('DB/SB', '08/58'),
        ('I/D/S/B', '1/0/5/8'),
    ])
    def test_after_process_letter_revision(self, raw, expected):
        assert self.ocr.after_process(raw) == expected
