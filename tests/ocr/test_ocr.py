import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import extract_letters, load_image
from module.ocr.models import OcrModel


def sample(file, area, letter=(255, 255, 255), threshold=128):
    return extract_letters(load_image(f'assets/{file}.png', area), letter, threshold)


def server_models(**kwargs):
    from module.ocr.rpc import start_ocr_server

    with patch('zerorpc.Server') as server:
        start_ocr_server(**kwargs)
    return server.call_args[0][0]


class TestOcr(unittest.TestCase):
    def setUp(self):
        self.models = OcrModel()

    def test_checkpoints(self):
        # Reference outputs from the original MXNet models.
        cases = [
            ('azur_lane_jp', sample('jp/awaken/OCR_SHIP_LEVEL', (746, 279, 798, 317)), '120'),
            ('azur_lane_jp', sample('cn/dorm/OCR_DORM_FURNITURE_COIN', (897, 20, 988, 49), (107, 89, 82)), '68295'),
            ('cnocr', sample('cn/os/MAP_NAME', (120, 9, 400, 41), (214, 231, 255), 127), '东大陆架D-安全海域'),
            ('jp', sample('jp/os/MAP_NAME', (115, 14, 421, 41), (157, 173, 192), 127), 'NA海域北西D安全海域'),
            ('jp', sample('cn/freebies/OCR_DATA_KEY', (133, 39, 250, 72), (255, 247, 247), 64), '2000'),
            ('tw', sample('cn/coalition/HORROR_PT_OCR', (1196, 339, 1276, 357), (228, 230, 237), 256), '840'),
        ]
        for name, image, expected in cases:
            with self.subTest(name=name):
                model = getattr(self.models, name)
                self.assertEqual(model.atomic_ocr_for_single_line(image), list(expected))

    def test_mixed_width_and_candidates(self):
        model = self.models.azur_lane
        level = sample('cn/awaken/OCR_SHIP_LEVEL', (757, 283, 799, 319))
        coin = sample('cn/campaign/OCR_COIN', (815, 23, 922, 51), (239, 239, 239))
        self.assertEqual(model.atomic_ocr_for_single_lines([level, coin]), [list('125'), list('47113')])
        model.set_cand_alphabet('1')
        self.assertEqual(model.atomic_ocr_for_single_line(coin, ''), [])
        self.assertEqual(model.atomic_ocr_for_single_line(coin), list('47113'))
        self.assertEqual(model.ocr_for_single_line(coin), ['1', '1'])
        self.assertEqual(model.ocr_for_single_lines([]), [])

    def test_padding_survives_batch_split(self):
        model = self.models.cnocr
        name = sample('cn/os/MAP_NAME', (120, 9, 400, 41), (214, 231, 255), 127)
        coin = sample('cn/campaign/OCR_COIN', (815, 23, 922, 51), (239, 239, 239))
        # The backward GRU reads the padding. The final, shorter line must
        # retain the first batch's width even when processed on its own.
        result = model.atomic_ocr_for_single_lines([name] * 3 + [coin], '0123456789')
        self.assertEqual(result, [[], [], [], list('47113')])

    def test_ctc_threshold_and_padding(self):
        model = self.models.azur_lane
        model._alphabet = '\0AB'
        # Time-major. A below or at the threshold is a CTC separator.
        scores = np.array([[1, 1], [1, 1], [.5, 1], [1, 1], [1, 1]], dtype=np.float32)
        indices = np.array([[1, 2], [1, 1], [1, 2], [1, 2], [2, 1]])
        self.assertEqual(model._decode(scores, indices, [20, 9], None), [list('AAB'), list('BA')])
        self.assertEqual(model._decode(scores, indices, [20, 9], {1}), [list('AA'), ['A']])

    def test_bounded_input_and_no_stale_padding(self):
        model = self.models.cnocr
        images = [np.full((32, width), 255, np.uint8) for width in (186, 160, 10, 12, 32)]
        chunks = model._batches(images)
        first, widths = next(chunks)
        self.assertEqual(first.shape, (2, 1, 32, 186))
        self.assertEqual(widths, [186, 160])
        second, widths = next(chunks)
        self.assertTrue(np.shares_memory(first, second))
        self.assertEqual(widths, [10, 12])
        self.assertFalse(second[:, :, :, 12:].any())
        self.assertEqual(next(chunks)[0].shape, (1, 1, 32, 186))
        wide = np.zeros((25, 534), np.uint8)
        self.assertEqual(next(model._batches([wide]))[0].shape, (1, 1, 32, 684))

    def test_shared_server_reuses_jp_and_tw_sessions(self):
        server = server_models()
        requests = ('azur_lane_jp', 'azur_lane', 'jp', 'tw', 'cnocr', 'cnocr')
        with patch('module.ocr.al_ocr.AlOcr._load_session', side_effect=object) as load:
            models = [getattr(server, name) for name in requests]
            load.assert_not_called()
            sessions = [model._session for model in models]
            self.assertEqual(len(set(sessions)), 5)
            for _ in range(2):
                self.assertEqual([getattr(server, name)._session for name in requests], sessions)
            self.assertEqual(load.call_count, 5)

    def test_worker_and_server_session_options(self):
        import onnxruntime as ort

        for models, is_server in [(server_models(), True), (server_models(device=None), True), (self.models, False)]:
            session = models.azur_lane._session
            opts = session.get_session_options()
            self.assertEqual(opts.intra_op_num_threads, ort.SessionOptions().intra_op_num_threads)
            self.assertEqual(opts.get_session_config_entry('session.intra_op.allow_spinning'), '0')
            self.assertEqual(opts.get_session_config_entry('session.inter_op.allow_spinning'), '0')
            self.assertEqual(opts.enable_cpu_mem_arena, is_server)
            self.assertEqual(opts.enable_mem_pattern, is_server)
            self.assertEqual(session.get_providers(), ['CPUExecutionProvider'])

    def test_only_explicit_gpu_server_uses_cuda(self):
        import onnxruntime as ort

        cpu = ['CPUExecutionProvider']
        cuda = ['CUDAExecutionProvider'] + cpu
        for models, available, expected in [(server_models(device='gpu'), cuda, cuda),
                                             (server_models(device='gpu'), cpu, cpu),
                                             (server_models(), cuda, cpu), (self.models, cuda, cpu)]:
            with self.subTest(models=models, available=available), \
                    patch.object(ort, 'get_available_providers', return_value=available), \
                    patch.object(ort, 'InferenceSession') as create:
                create.return_value.get_providers.return_value = expected
                self.assertIs(models.azur_lane._session, create.return_value)
                self.assertEqual(create.call_args[1]['providers'], expected)
                self.assertEqual(create.call_count, 1)

    def test_cuda_initialization_fallback(self):
        import onnxruntime as ort
        from onnxruntime.capi import _pybind_state as state

        server = server_models(device='gpu')
        cpu = ['CPUExecutionProvider']
        cuda = ['CUDAExecutionProvider'] + cpu
        with patch.object(ort, 'get_available_providers', return_value=cuda), \
                patch.object(ort, 'InferenceSession') as create:
            session = Mock()
            session.get_providers.return_value = cpu
            create.side_effect = [state.Fail('CUDA initialization failed'), session, session,
                                  state.InvalidGraph('bad model')]
            self.assertIs(server.jp._session, session)
            self.assertIs(server.jp._session, session)
            # ORT may already have fallen back internally. Reuse that session.
            self.assertIs(server.tw._session, session)
            with self.assertRaises(state.InvalidGraph):
                _ = server.cnocr._session
            self.assertEqual([args[1]['providers'] for args in create.call_args_list], [cuda, cpu, cuda, cuda])

    def test_cuda_inference_fallback(self):
        from onnxruntime.capi import _pybind_state as state

        model = server_models(device='gpu').jp
        session = model._loaded_session = Mock()
        session.get_providers.side_effect = [['CUDAExecutionProvider', 'CPUExecutionProvider'],
                                             ['CPUExecutionProvider']]
        session.run.side_effect = [state.Fail('CUDA kernel failed'), 'result', state.Fail('CPU failed')]
        data = np.zeros((1, 1, 32, 32), np.float32)
        self.assertEqual(model._run(data), 'result')
        with self.assertRaises(state.Fail):
            model._run(data)
        session.set_providers.assert_called_once_with(['CPUExecutionProvider'])

    def test_rpc_cleanup_does_not_import_local_models(self):
        from module.base.resource import release_resources
        from module.ocr.rpc import OCR_PROXY
        from module.webui.setting import State

        with patch.object(State, '_deploy_config_', Mock(UseOcrServer=True), create=True), \
                patch.object(OCR_PROXY, 'close') as close, patch.dict(sys.modules):
            sys.modules.pop('module.ocr.models', None)
            release_resources('Campaign')
            close.assert_not_called()
            release_resources()
            close.assert_called_once()
            self.assertNotIn('module.ocr.models', sys.modules)

    def test_local_cleanup_preserves_models_for_next_task(self):
        from module.base.resource import release_resources

        digits = {'azur_lane', 'azur_lane_jp'}
        models = digits | {'cnocr', 'jp', 'tw'}
        with patch('module.ocr.models.OCR_MODEL', self.models):
            for name in models:
                getattr(self.models, name)
            for task in ('OpsiExplore', 'commission'):
                release_resources(task)
                self.assertEqual(set(vars(self.models)), models)
            release_resources('Campaign')
            self.assertEqual(set(vars(self.models)), digits)
            release_resources()
            self.assertFalse(vars(self.models))

    def test_rpc_idle_releases_local_fallback_after_reconnect(self):
        from module.base.resource import release_resources
        from module.ocr.rpc import ModelProxy
        from module.webui.setting import State

        with patch('module.ocr.models.OCR_MODEL', self.models), \
                patch.object(State, '_deploy_config_', Mock(UseOcrServer=True), create=True), \
                patch.object(ModelProxy, 'online', False), patch.object(ModelProxy, 'client', None), \
                patch('zerorpc.Client') as client:
            proxy = ModelProxy('azur_lane_jp')
            proxy.ocr_for_single_line(np.zeros((32, 32), np.uint8))
            self.assertIn('azur_lane_jp', vars(self.models))
            ModelProxy.init()
            self.assertTrue(ModelProxy.online)
            release_resources()
            client.return_value.close.assert_called_once()
            self.assertNotIn('azur_lane_jp', vars(self.models))
