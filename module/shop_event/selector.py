import re

from module.base.filter import Filter
from module.config.config_generated import GeneratedConfig

FILTER_REGEX = re.compile(
    '^(ship|eventitem|geardesignplan|pt|gachaticket'
    '|meta|skinbox'
    '|array|chip|cat|pr|dr'
    '|augment'
    '|cube|medal|expbook|book'
    '|box|plate|coin|oil|food'
    ')'

    '(ur|ssr'
    '|core|change|enhance'
    '|general|gun|torpedo|antiair|plane)?'

    '(t[1-6])?$'
)
FILTER_ATTR = ('group', 'sub_genre', 'tier')
FILTER = Filter(FILTER_REGEX, FILTER_ATTR)


EVENT_SHOP_PRESET_FILTER = {'all': GeneratedConfig.EventShop_CustomFilter}
