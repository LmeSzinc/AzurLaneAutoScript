import tempfile
import unittest
from pathlib import Path

from deploy.pip import PipManager
from deploy.Windows.pip import PipManager as WindowsPipManager


class TestOcrDeployment(unittest.TestCase):
    def test_check_and_install_use_the_selected_file(self):
        for cls in (PipManager, WindowsPipManager):
            with self.subTest(manager=cls), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                selected = root / 'gpu requirements.txt'
                selected.write_text('onnxruntime-gpu==1.11.1 # OCR\nnumpy==1.21.6 # GPU\n')
                (root / 'onnxruntime_gpu-1.11.1.dist-info').mkdir()
                (root / 'numpy-1.16.6.dist-info').mkdir()
                manager = object.__new__(cls)
                manager.root_filepath = temp
                manager.RequirementsFile = selected.name
                manager.config = {'RequirementsFile': selected.name}
                manager.python_site_packages = temp
                manager.python = 'python'
                commands = []
                manager.execute = commands.append

                missing = {dep.name: dep.version for dep in manager.set_dependency_to_install}
                self.assertEqual(missing, {'numpy': '1.21.6'})
                manager.pip_install()
                self.assertIn(f'install -r "{selected.as_posix()}"', commands[-1])
