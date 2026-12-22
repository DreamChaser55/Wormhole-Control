"""Theme loader and UIManager construction for GUI."""
from display_config import DisplayConfig
import json
import logging
import typing
import pygame
import pygame_gui

from rendering import tactical_style as style
from utils import resource_path

logger = logging.getLogger(__name__)


def _install_fast_combined_id_cache(theme) -> None:
    """Bypass pygame_gui 0.6.14's nested str.join() cache-key explosion in build_all_combined_ids."""
    if theme is None or getattr(theme, "_wormhole_fast_combined_ids", False):
        return
    get_next_id_node = getattr(theme, "_get_next_id_node", None)
    if get_next_id_node is None:
        return

    cache: dict[tuple, list[str]] = {}

    def fast_build_all_combined_ids(
        element_base_ids: typing.Union[None, typing.List[typing.Union[str, None]]],
        element_ids: typing.Union[None, typing.List[str]],
        class_ids: typing.Union[None, typing.List[typing.Union[str, None]]],
        object_ids: typing.Union[None, typing.List[typing.Union[str, None]]],
    ) -> typing.List[str]:
        cache_key = (
            None if element_base_ids is None else tuple(element_base_ids),
            None if element_ids is None else tuple(element_ids),
            None if class_ids is None else tuple(class_ids),
            None if object_ids is None else tuple(object_ids),
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        combined_ids: typing.List[str] = []
        if (
            object_ids is not None
            and element_ids is not None
            and class_ids is not None
            and element_base_ids is not None
        ):
            if (
                len(object_ids) != len(element_ids)
                or len(class_ids) != len(element_ids)
                or len(element_base_ids) != len(element_ids)
            ):
                raise ValueError(
                    "Object & class ID hierarchy is not equal in length to Element ID"
                    f" hierarchyElement IDs: {str(element_ids)}"
                    + "\nClass IDs: "
                    + str(class_ids)
                    + "\n"
                    "\nObject IDs: " + str(object_ids) + "\n"
                )
            if len(element_ids) != 0:
                get_next_id_node(
                    None,
                    element_base_ids,
                    element_ids,
                    class_ids,
                    object_ids,
                    0,
                    len(element_ids),
                    combined_ids,
                )

            found_all_ids = False
            current_ids = combined_ids[:]
            while not found_all_ids:
                if len(current_ids) > 0:
                    for index, current_id in enumerate(current_ids):
                        found_full_stop_index = current_id.find(".")
                        if found_full_stop_index == -1:
                            found_all_ids = True
                        else:
                            current_ids[index] = current_id[found_full_stop_index + 1:]
                            combined_ids.append(current_ids[index])
                else:
                    found_all_ids = True

        cache[cache_key] = combined_ids
        return combined_ids

    theme.build_all_combined_ids = fast_build_all_combined_ids
    theme._wormhole_fast_combined_ids = True


def preload_rich_text_fonts(manager) -> None:
    """Load actual rich-text styles once, including a standalone manager's fallback."""
    font_dict = manager.ui_theme.get_font_dictionary()
    for selector in (['text_box'], ['label'], ['text_box', '#turret_item_label'], ['#turn_briefing_text', 'text_box']):
        info = manager.ui_theme.get_font_info(selector)
        for bold, italic in ((False, False), (True, False), (False, True), (True, True)):
            arguments = dict(font_size=info['size'], font_name=info['name'], bold=bold,
                             italic=italic, antialiased=info['antialiased'])
            font_id = font_dict.create_font_id(**arguments)
            if not font_dict.check_font_preloaded(font_id):
                font_dict.preload_font(**arguments)


def _style_tactical_controls(theme, palette):
    """Keep the active player's colors scoped to the in-game controls."""
    panel, border, raised, rule, active = map(style.hex_color, palette)
    primary, secondary, sea = map(style.hex_color, (style.PRIMARY, style.SECONDARY, style.SEA))

    def colors(key, **values):
        theme.setdefault(key, {}).setdefault('colours', {}).update(values)

    for key in ('#top_bar', '#bottom_bar', '#side_bar_info_panel', '#context_menu_panel', '#ingame_menu_panel'):
        colors(key, dark_bg=panel, normal_bg=panel, normal_border=border)
        theme[key].setdefault('misc', {}).update(shadow_width='0', border_width='1')
    for key in ('#back_button', '#reset_view_button', '#menu_button', '#comms_button',
                '#unit_editor_button', '#end_turn_button', '#resource_label', '#sidebar_scroll.button',
                '#sidebar_tab_button', '#sidebar_tab_button_active', '#sidebar_action_button',
                '#sidebar_neutral_button', '#sidebar_expand_button', '@context_menu_button',
                '#ingame_menu_panel.button'):
        colors(key, normal_bg=raised, normal_border=rule, normal_text=primary,
               hovered_bg=rule, hovered_border=active, hovered_text=primary,
               active_bg=active, active_border=primary, active_text=sea,
               disabled_bg=panel, disabled_border=rule, disabled_text='#97999F',
               selected_bg=raised, selected_border=active, selected_text=active)
        theme[key].setdefault('misc', {}).update(shadow_width='0', border_width='1')
    colors('#end_turn_button', normal_bg=active, normal_border=active, normal_text=sea,
           hovered_bg=primary, hovered_text=sea, active_bg=secondary)
    colors('#sidebar_tab_button_active', normal_border=active, normal_text=active)
    colors('#unit_name_entry', dark_bg=raised, normal_border=rule, focused_border=active,
           normal_text=primary, focused_text=primary)
    colors('#turn_label', default_text=active, normal_text=active, selected_bg=active, selected_text=sea)
    colors('#sidebar_section_header_label', normal_text=active)
    colors('#constructor_progress_bar', filled_bar=active, unfilled_bar=rule, normal_text=primary)
    colors('@sidebar_gauge', filled_bar=active, unfilled_bar=rule)
    theme['@sidebar_gauge']['misc'] = {'shadow_width': '0', 'border_width': '0'}
    colors('#sidebar_stat_value', normal_text=primary)
    for key in ('#sidebar_section_header_label', '#sidebar_title_label'):
        theme.setdefault(key, {}).setdefault('misc', {})['text_horiz_alignment'] = 'left'


def update_tactical_controls(gui, rgb):
    """Refresh existing controls once per color change. Future controls inherit the same theme."""
    if getattr(gui, '_hud_rgb', None) == rgb:
        return
    palette = style.hud_colors(rgb)
    gui.galaxy_border_color = pygame.Color(palette.rule)
    changes = {}
    _style_tactical_controls(changes, palette)
    gui.manager.get_theme().load_theme(changes)
    selectors = set(changes)
    for widget in gui.manager.get_sprite_group().sprites():
        # layout_hud applies the same translucent border to panels and separate
        # windows directly. pygame_gui would premultiply the panel border here.
        if isinstance(widget, pygame_gui.elements.UIPanel):
            continue
        if not selectors.isdisjoint(getattr(widget, 'combined_element_ids', ())):
            widget.rebuild_from_changed_theme_data()
    gui._hud_rgb = rgb


def build_ui_manager(display_config: DisplayConfig) -> pygame_gui.UIManager:
    """Build a UIManager with an in-memory scaled theme and preloaded fonts; write no files.

    Args:
        display_config: Explicit application dimensions and UI metrics.

    Returns:
        pygame_gui.UIManager: Configured manager, falling back to the default theme on error.
    """
    try:
        theme_path = resource_path('theme.json')
        
        # Dynamically scale theme text sizes
        try:
            with open(theme_path, 'r') as f:
                theme_data = json.load(f)
            _style_tactical_controls(theme_data, style.hud_colors((160, 160, 160)))
            for key, entry in theme_data.items():
                if key.startswith('#sidebar_hit_points_'):
                    entry['colours']['filled_bar'] = entry['colours']['normal_text']
            
            # Scale fonts and resolve font file paths
            fonts_data = theme_data.get('fonts', {})
            if isinstance(fonts_data, list):
                for font in fonts_data:
                    if 'size' in font:
                        font['size'] = str(max(1, int(int(font['size']) * display_config.text_scale)))
                    if 'point_size' in font:
                        font['point_size'] = max(1, int(int(font['point_size']) * display_config.text_scale))
            elif isinstance(fonts_data, dict):
                for font_name, font_info in fonts_data.items():
                    if isinstance(font_info, dict):
                        for path_key in ['regular_path', 'bold_path', 'italic_path', 'bold_italic_path']:
                            if path_key in font_info:
                                font_info[path_key] = resource_path(font_info[path_key])
                        if 'size' in font_info:
                            font_info['size'] = str(max(1, int(int(font_info['size']) * display_config.text_scale)))
                        if 'point_size' in font_info:
                            font_info['point_size'] = max(1, int(int(font_info['point_size']) * display_config.text_scale))
            
            # Scale individual element font sizes
            for key, value in theme_data.items():
                if isinstance(value, dict) and 'font' in value and 'size' in value['font']:
                    value['font']['size'] = str(max(1, int(int(value['font']['size']) * display_config.text_scale)))

            # Scale drop-down menu options list item height
            dropdown_list_theme_id = "drop_down_menu.#drop_down_options_list"
            if dropdown_list_theme_id not in theme_data:
                theme_data[dropdown_list_theme_id] = {"misc": {}}
            elif "misc" not in theme_data[dropdown_list_theme_id]:
                theme_data[dropdown_list_theme_id]["misc"] = {}
            
            # Match the base height of 30 used for the dropdown button in game.py
            scaled_item_height = max(20, int(30 * display_config.text_scale))
            theme_data[dropdown_list_theme_id]["misc"]["list_item_height"] = str(scaled_item_height)
            theme_data['#unit_catalog_list'] = {
                'misc': {'list_item_height': str(scaled_item_height)}
            }
            scaled_save_item_height = max(24, int(34 * display_config.text_scale))
            if '#save_selection_list' not in theme_data:
                theme_data['#save_selection_list'] = {'misc': {}}
            elif 'misc' not in theme_data['#save_selection_list']:
                theme_data['#save_selection_list']['misc'] = {}
            theme_data['#save_selection_list']['misc']['list_item_height'] = str(scaled_save_item_height)

            # Scale window title bar height for windows
            for window_theme_id in ["window", "#message_window", "message_window", "#new_game_wizard_window", "#load_game_window", "#retrofit_wizard_window"]:
                if window_theme_id in theme_data and isinstance(theme_data[window_theme_id], dict) and "misc" in theme_data[window_theme_id]:
                    if "title_bar_height" in theme_data[window_theme_id]["misc"]:
                        orig_tb_height = int(theme_data[window_theme_id]["misc"]["title_bar_height"])
                        theme_data[window_theme_id]["misc"]["title_bar_height"] = str(max(24, int(orig_tb_height * display_config.text_scale)))

            theme_path_to_use = theme_data
        except (OSError, ValueError, TypeError, KeyError) as e:
            logger.error(f"Error generating scaled theme: {e}")
            theme_path_to_use = theme_path
            
        manager = pygame_gui.UIManager(display_config.resolution.to_tuple(), theme_path_to_use)
    except FileNotFoundError:
        logger.debug("Warning: theme.json not found. Using default UI theme.")
        manager = pygame_gui.UIManager(display_config.resolution.to_tuple())
    except pygame.error as e:
        logger.debug(f"Pygame error initializing UIManager (maybe font issue?): {e}")
        manager = pygame_gui.UIManager(display_config.resolution.to_tuple())

    # Install tuple-keyed combined-ID cache to avoid pygame_gui 0.6.14's str.join() key explosion
    if manager and manager.ui_theme:
        _install_fast_combined_id_cache(manager.ui_theme)

    # Programmatic preloading for problematic fonts
    if manager and manager.ui_theme and manager.ui_theme.get_font_dictionary():
        font_dict = manager.ui_theme.get_font_dictionary()

        # Rich text can request bold/italic variants absent from the base theme.
        # Resolve the actual theme choice (including pygame_gui's Noto fallback).
        preload_rich_text_fonts(manager)
        
        # Preload DejaVu Sans fonts if registered
        if 'dejavu_sans' in font_dict.known_font_paths:
            for size, is_bold in [(15, False), (14, False), (14, True), (12, True), (12, False)]:
                scaled_size = max(1, int(size * display_config.text_scale))
                f_id = font_dict.create_font_id(font_size=scaled_size, font_name='dejavu_sans', bold=is_bold, italic=False, antialiased=True)
                if not font_dict.check_font_preloaded(f_id):
                    font_dict.preload_font(font_size=scaled_size, font_name='dejavu_sans', bold=is_bold, italic=False, antialiased=True)

        # Preload Noto Emoji font if registered
        if 'noto_emoji' in font_dict.known_font_paths:
            noto_12_reg_id = font_dict.create_font_id(font_size=max(1, int(12 * display_config.text_scale)), font_name='noto_emoji', bold=False, italic=False, antialiased=True)
            if not font_dict.check_font_preloaded(noto_12_reg_id):
                font_dict.preload_font(font_size=max(1, int(12 * display_config.text_scale)), font_name='noto_emoji', bold=False, italic=False, antialiased=True)

    return manager


def create_player_scifi_theme_colors(player_color: typing.Union[pygame.Color, typing.Tuple[int, ...], str]) -> typing.Tuple[pygame.Color, pygame.Color]:
    """Calculates opaque sci-fi backgrounds and accent borders from a player's color.

    Args:
        player_color: Pygame Color, RGB tuple, or color string representing active player.

    Returns:
        Tuple[pygame.Color, pygame.Color]: (bg_color, border_color) where bg_color is opaque
        dark slate tinted with player hue, and border_color is a sci-fi accent border.
    """
    try:
        col = pygame.Color(player_color)
    except (ValueError, TypeError):
        col = pygame.Color(255, 255, 255)

    colors = style.hud_colors(col[:3])
    return pygame.Color(colors.panel), pygame.Color(*colors.border, 220)
