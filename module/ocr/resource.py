import sys

from module.base.decorator import del_cached_property


def release_ocr_resources(next_task=''):
    # Only disconnect an idle client. Never import a backend just to release it.
    if not next_task and 'module.ocr.rpc' in sys.modules:
        from module.ocr.rpc import OCR_PROXY
        from module.webui.setting import State
        if State.deploy_config.UseOcrServer:
            OCR_PROXY.close()

    # Local models loaded during RPC fallback can outlive a reconnect.
    if 'module.ocr.models' not in sys.modules or 'Opsi' in next_task or 'commission' in next_task:
        return

    from module.ocr.models import OCR_MODEL
    # Keep the digit models between tasks.
    models = ['cnocr', 'jp', 'tw']
    if not next_task:
        models.extend(['azur_lane', 'azur_lane_jp'])
    for model in models:
        del_cached_property(OCR_MODEL, model)
