import os

from module.logger import logger


def map_files(event):
    """List stage modules without importing combat or device code."""
    folder = f'./campaign/{event}'
    if not os.path.isdir(folder):
        logger.warning(f'Map file folder: {folder} does not exist, can not get map files')
        return []

    files = []
    for file in os.listdir(folder):
        name, ext = os.path.splitext(file)
        if ext == '.py' and name != 'campaign_base' and not name.startswith('_'):
            files.append(name)
    return files


def event_stage_names(folder):
    """Input names for Raid and Coalition, e.g. area6_hard.py -> area6-hard."""
    names = map_files(folder)
    if folder.startswith('coalition_'):
        names = [name.replace('_', '-') for name in names]
    return sorted(names)
