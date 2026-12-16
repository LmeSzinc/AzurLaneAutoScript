from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from PIL import Image


class TestRelativeRecordGif(TestCase):
    def test_grayscale_frames_load_in_detector(self):
        from dev_tools.relative_record_gif2 import RelativeRecord
        from module.base.template import Template

        with TemporaryDirectory() as folder:
            source = Path(folder) / 'Siren'
            source.mkdir()
            rng = np.random.RandomState(42)
            images = rng.randint(0, 80, (2, 60, 60), dtype=np.uint8)
            for i, image in enumerate(images):
                Image.fromarray(image).save(source / f'{i}.png')

            record = RelativeRecord(folder, source.name)
            with patch.object(record, 'count_by_size', return_value=[(15, 15, 30, 33)]):
                record.run_by_size((15, 18))
            gif, = Path(record.folder).glob('*.gif')
            template = Template(str(gif))
            self.assertEqual(len(template.image), 4)  # Includes horizontal flips.
            for image in images:
                self.assertTrue(template.match(image))
