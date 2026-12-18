from module.base.decorator import cached_property


class OcrModel:
    # Local workers, including RPC fallback, always use CPU without server caches.
    _server_device = None

    def _create_model(self, name):
        from module.ocr.al_ocr import AlOcr
        return AlOcr(name, server_device=self._server_device)

    # Training details and validation scores refer to the original checkpoints.
    @cached_property
    def azur_lane(self):
        # Model: densenet-lite-gru
        # Epoch: 15
        # Validation accuracy: 99.43%
        # Font: Impact, AgencyFB-Regular, MStiffHeiHK-UltraBold
        # Charset: 0123456789ABCDEFGHIJKLMNPQRSTUVWXYZ:/- (Letter 'O' and <space> is not included)
        # _num_classes: 39
        return self._create_model('azur_lane')

    @cached_property
    def azur_lane_jp(self):
        # Model: densenet-lite-gru
        # Epoch: 20
        # Validation accuracy: 99.01%
        # Font: Impact, VibeMO Compressed Pro Thin, Folk R, Source Han Serif JP
        # Charset: 0123456789ABCDEFGHIJKLMNPQRSTUVWXYZ:/- (Letter 'O' and <space> is not included)
        # _num_classes: 39
        return self._create_model('azur_lane_jp')

    @cached_property
    def cnocr(self):
        # Model: densenet-lite-gru
        # Epoch: 39
        # Validation accuracy: 99.04%
        # Font: Various
        # Charset: Number, English character, Chinese character, symbols, <space>
        # _num_classes: 6426
        return self._create_model('cnocr')

    @cached_property
    def jp(self):
        # Epoch: 125
        return self._create_model('jp')

    @cached_property
    def tw(self):
        # Model: densenet-lite-gru
        # Epoch: 63
        # Validation accuracy: 99.24%
        # Font: Various, 6 kinds
        # Charset: Numbers, Upper english characters, Chinese traditional characters
        # _num_classes: 5322
        return self._create_model('tw')


OCR_MODEL = OcrModel()
