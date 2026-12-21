import numpy as np

from module.base.base import ModuleBase
from module.base.utils import color_similar, get_color
from module.combat_ui.assets import *


class CombatUI(ModuleBase):
    def combat_get_pause(self, offset=(10, 10)):
        """
        Get the pause button that appears in combat.

        Args:
            offset (tuple): Detection area offset.

        Returns:
            Button: PAUSE button that appears, None if not found.
        """
        if self.config.SERVER in ['cn', 'en']:
            if PAUSE.match_luma(self.device.image, offset=offset):
                return PAUSE
        else:
            color = get_color(self.device.image, PAUSE.area)
            if color_similar(color, PAUSE.color) or color_similar(color, (238, 244, 248)):
                if np.max(self.image_crop(PAUSE_DOUBLE_CHECK, copy=False)) < 153:
                    return PAUSE
        if PAUSE_New.match_template_color(self.device.image, offset=offset):
            return PAUSE_New
        if PAUSE_IridescentFantasy.match_luma(self.device.image, offset=offset):
            return PAUSE_IridescentFantasy
        if PAUSE_Christmas.match_luma(self.device.image, offset=offset):
            return PAUSE_Christmas
        # PAUSE_New, PAUSE_Cyber, PAUSE_Neon look similar, check colors
        if PAUSE_Neon.match_template_color(self.device.image, offset=offset):
            return PAUSE_Neon
        if PAUSE_Cyber.match_template_color(self.device.image, offset=offset):
            return PAUSE_Cyber
        if PAUSE_HolyLight.match_template_color(self.device.image, offset=offset):
            return PAUSE_HolyLight
        # PAUSE_Pharaoh has random animation, assets should avoid the area in the middle and use match_luma
        if PAUSE_Pharaoh.match_luma(self.device.image, offset=offset):
            return PAUSE_Pharaoh
        if PAUSE_NaturalFlow.match_template_color(self.device.image, offset=offset):
            return PAUSE_NaturalFlow
        if PAUSE_InkAndBamboo.match_template_color(self.device.image, offset=offset):
            return PAUSE_InkAndBamboo
        if PAUSE_WinterSale.match_template_color(self.device.image, offset=offset):
            return PAUSE_WinterSale
        if PAUSE_BlackFriday.match_template_color(self.device.image, offset=offset):
            return PAUSE_BlackFriday
        if PAUSE_CelebratorySale.match_template_color(self.device.image, offset=offset):
            return PAUSE_CelebratorySale
        if PAUSE_ShoppingSeason.match_template_color(self.device.image, offset=offset):
            return PAUSE_ShoppingSeason
        if PAUSE_TimelessJazz.match_template_color(self.device.image, offset=offset):
            return PAUSE_TimelessJazz
        if PAUSE_ChocolateTidings.match_template_color(self.device.image, offset=offset):
            return PAUSE_ChocolateTidings
        # PAUSE_RadiantStars may get detected as PAUSE_GeneticOrigin, should before it
        if PAUSE_RadiantStars.match_luma(self.device.image, offset=offset):
            return PAUSE_RadiantStars
        if PAUSE_GeneticOrigin.match_luma(self.device.image, offset=offset):
            return PAUSE_GeneticOrigin
        # PAUSE_DealWithTheDevil is in red
        if PAUSE_DealWithTheDevil.match_template_color(self.device.image, offset=offset):
            return PAUSE_DealWithTheDevil
        # PAUSE_SeasideSplash is in light blue
        if PAUSE_SeasideSplash.match_template_color(self.device.image, offset=offset):
            return PAUSE_SeasideSplash
        if PAUSE_NinjaCastle.match_template_color(self.device.image, offset=offset):
            return PAUSE_NinjaCastle
        if PAUSE_ShadowPictures.match_luma(self.device.image, offset=offset):
            return PAUSE_ShadowPictures
        if PAUSE_MaidCafe.match_template_color(self.device.image, offset=offset):
            return PAUSE_MaidCafe
        if PAUSE_AncientDynasty.match_template_color(self.device.image, offset=offset):
            return PAUSE_AncientDynasty
        if PAUSE_SpringtideInn.match_template_color(self.device.image, offset=offset):
            return PAUSE_SpringtideInn
        if PAUSE_ElderwoodIvy.match_template_color(self.device.image, offset=offset):
            return PAUSE_ElderwoodIvy
        if PAUSE_GildedReverie.match_template_color(self.device.image, offset=offset):
            return PAUSE_GildedReverie
        if PAUSE_AzureCore.match_template_color(self.device.image, offset=offset):
            return PAUSE_AzureCore
        if PAUSE_OldeRoyal.match_template_color(self.device.image, offset=offset):
            return PAUSE_OldeRoyal
        if PAUSE_YoRHa.match_template_color(self.device.image, offset=offset):
            return PAUSE_YoRHa
        if PAUSE_CandlelitRitual.match_template_color(self.device.image, offset=offset):
            return PAUSE_CandlelitRitual
        if PAUSE_BountiesAndBullets.match_template_color(self.device.image, offset=offset):
            return PAUSE_BountiesAndBullets
        if PAUSE_AngelsStage.match_template_color(self.device.image, offset=offset):
            return PAUSE_AngelsStage
        return None

    def combat_get_quit(self, offset=(20, 20)):
        """
        Get the quit button that appears in combat pause menu.

        Args:
            offset (tuple): Detection area offset.

        Returns:
            Button: QUIT button that appears, None if not found.
        """
        if QUIT.match_luma(self.device.image, offset=offset):
            return QUIT
        if QUIT_New.match_luma(self.device.image, offset=offset):
            return QUIT_New
        if QUIT_IridescentFantasy.match_luma(self.device.image, offset=offset):
            return QUIT_IridescentFantasy
        # Battle UI PAUSE_Neon uses QUIT_New
        # Battle UI PAUSE_Cyber uses QUIT_New
        # [TW] QUIT_New is in bold and PAUSE_Cyber is regular weight
        if QUIT_Cyber.match_luma(self.device.image, offset=offset):
            return QUIT_Cyber
        if QUIT_Christmas.match_luma(self.device.image, offset=offset):
            return QUIT_Christmas
        # Battle UI PAUSE_HolyLight uses QUIT_New
        if QUIT_Pharaoh.match_luma(self.device.image, offset=offset):
            return QUIT_Pharaoh
        if QUIT_GeneticOrigin.match_luma(self.device.image, offset=offset):
            return QUIT_GeneticOrigin
        # Battle UI PAUSE_DealWithTheDevil uses QUIT_New
        if QUIT_SeasideSplash.match_luma(self.device.image, offset=offset):
            return QUIT_SeasideSplash
        if QUIT_NinjaCastle.match_luma(self.device.image, offset=offset):
            return QUIT_NinjaCastle
        if QUIT_MaidCafe.match_luma(self.device.image, offset=offset):
            return QUIT_MaidCafe
        if QUIT_SpringtideInn.match_luma(self.device.image, offset=offset):
            return QUIT_SpringtideInn
        if QUIT_GildedReverie.match_luma(self.device.image, offset=offset):
            return QUIT_GildedReverie
        if QUIT_YoRHa.match_luma(self.device.image, offset=offset):
            return QUIT_YoRHa
        if QUIT_CandlelitRitual.match_luma(self.device.image, offset=offset):
            return QUIT_CandlelitRitual
        if QUIT_AngelsStage.match_luma(self.device.image, offset=offset):
            return QUIT_AngelsStage
        if QUIT_ChocolateTidings.match_luma(self.device.image, offset=offset):
            return QUIT_ChocolateTidings
        return None
