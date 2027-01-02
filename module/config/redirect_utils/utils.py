from module.config.server import to_server


def upload_redirect(value):
    """
    redirect attr about upload.
    """
    if isinstance(value, list):
        if not value[0] and not value[1]:
            return 'do_not'
        elif value[0] and not value[1]:
            return 'save'
        elif not value[0] and value[1]:
            return 'upload'
        else:
            return 'save_and_upload'
    else:
        if not value:
            return 'do_not'
        else:
            return 'save'


def api_redirect(value):
    """
    redirect attr about api.
    """
    if value == 'auto':
        return 'default'
    elif to_server(value) == 'cn':
        return 'cn_gz_reverse_proxy'
    else:
        return 'default'


def dossier_redirect(value):
    """
    OpsiDossierBeacon -> AttackMode
    """
    if value:
        return 'current_dossier'
    else:
        return 'current'


def enhance_favourite_redirect(value):
    """
    EnhanceFavourite -> ShipToEnhance
    """
    if value:
        return 'all'
    else:
        return 'favourite'


def enhance_check_redirect(value):
    """
    CheckPerCategory should be at least 5
    """
    if isinstance(value, int):
        if value < 5:
            return 5
    return value


def emotion_mode_redirect(value):
    """
    CalculateEmotion + IgnoreLowEmotionWarn -> Emotion.Mode
    """
    calculate, ignore = value
    if calculate:
        if ignore:
            return 'calculate_ignore'
        else:
            return 'calculate'
    else:
        if ignore:
            return 'ignore'
        else:
            # Invalid, fallback to calculate
            return 'calculate'


def change_ship_redirect(value):
    """
    FlagshipChange + FlagshipEquipChange -> ChangeFlagship
    """
    ship, equip = value
    if not ship:
        return 'disabled'
    elif equip:
        return 'ship_equip'
    else:
        return 'ship'


def api_redirect2(value):
    """
    remove shanghai proxy, use guangzhou
    """
    if value == 'cn_sh_reverse_proxy':
        return 'cn_gz_reverse_proxy'
    else:
        return value


def coalition_to_frostfall(value):
    """
    Redirect Little Academy stage names to Frostfall
    """
    if value == 'easy':
        return 'tc1'
    elif value == 'normal':
        return 'tc2'
    elif value == 'hard':
        return 'tc3'
    else:
        return value


def coalition_to_little_academy(value):
    """
    Redirect Little Academy stage names to Frostfall
    """
    if value == 'tc1':
        return 'easy'
    elif value == 'tc2':
        return 'normal'
    elif value == 'tc3':
        return 'hard'
    else:
        return value


def island_waitress_redirect(value):
    """Rename automatic restaurant staffing to business-grade priority."""
    return 'business_grade' if value in ('any', 'auto') else value


def shipyard_redirect(value, rarity):
    """Map the old 1-based position assuming all ships in the series are unlocked."""
    from module.shipyard.portrait import SHIPYARD_SERIES

    try:
        series, index = map(int, value)
    except (TypeError, ValueError):
        return 'none'
    # The old settings offered DR through series 5 and PR through series 6.
    ships = SHIPYARD_SERIES.get(series, ())
    if series > (5 if rarity == 'DR' else 6) or not 1 <= index <= len(ships):
        return 'none'
    ship_rarity, name = ships[index - 1]
    return name if ship_rarity == rarity else 'none'
