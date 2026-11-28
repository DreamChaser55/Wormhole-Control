"""Event routing and dispatching for GUI manager events."""
import logging
import typing
import pygame
import pygame_gui

from constants import DEBUG
from . import context_menu, dynamic_actions

logger = logging.getLogger(__name__)


def _editor_action_to_gui_action(editor_action: str) -> typing.Optional[dict]:
    """Converts a UnitEditorWindow action identifier into a standard GUI action payload dictionary.

    Args:
        editor_action (str): Action string received from the unit editor window.

    Returns:
        typing.Optional[dict]: GUI action dictionary if recognized, or None if unhandled.
    """
    if editor_action == 'close':
        return {'action': 'toggle_unit_editor'}
    return None


def process_event(gui, event: pygame.event.Event) -> typing.Optional[dict]:
    """Processes a single Pygame event for the GUI Manager.

    Args:
        gui: Target GUI_Handler instance.
        event (pygame.event.Event): Event to process.

    Returns:
        typing.Optional[dict]: Action payload dict, {'action': 'ui_handled'}, or None.
    """
    from .settings_dialog import is_open as settings_is_open
    if settings_is_open(gui):
        gui.settings_dialog.process_event(event)
        return {'action': 'ui_handled'}
    from .turn_briefing_window import is_open
    if is_open(gui):
        gui.turn_briefing_window.process_event(event)
        return {'action': 'ui_handled'}
    from .planetary_window import is_open as planetary_is_open
    if planetary_is_open(gui):
        gui.manager.process_events(event)
        gui.planetary_window.process_event(event)
        return {'action': 'ui_handled'}
    from .dismantling_window import is_open as dismantling_is_open
    if dismantling_is_open(gui):
        gui.manager.process_events(event)
        gui.dismantling_window.process_event(event)
        return {'action': 'ui_handled'}
    from .wing_production_window import is_open as wing_is_open
    if wing_is_open(gui):
        gui.manager.process_events(event)
        gui.wing_production_window.process_event(event)
        return {'action': 'ui_handled'}
    transport = getattr(gui, 'antimatter_transport_window', None)
    from .antimatter_transport_window import is_open as transport_is_open
    if transport_is_open(gui):
        gui.manager.process_events(event)
        transport.process_event(event)
        return {'action': 'ui_handled'}
    editor = getattr(gui, 'unit_editor_window', None)
    if editor and editor.is_visible is True and getattr(editor, '_description_dialog', None):
        # UIWindow blocking only protects mouse presses. Stop typing and background
        # widget events before UIManager can alter focused fields or dropdown state.
        dialog = editor._description_dialog
        if event.type in (pygame.KEYDOWN, pygame.KEYUP, pygame.TEXTINPUT, pygame.TEXTEDITING):
            return {'action': 'ui_handled'}
        if hasattr(event, 'ui_element') and not dialog.owns_element(event.ui_element):
            return {'action': 'ui_handled'}
        gui.manager.process_events(event)
        editor.process_event(event)
        return {'action': 'ui_handled'}
    handled_by_manager = gui.manager.process_events(event)
    catalog = getattr(gui, 'unit_catalog_window', None)
    if catalog and catalog.process_event(event):
        return {'action': 'ui_handled'}
    action_result = None

    # Modal Communications window
    if gui.communications_window and gui.communications_window.is_alive:
        comms_action = gui.communications_window.process_event(event)
        if comms_action is not None:
            action_result = comms_action

    # Modal New Game Wizard mouse interaction (map preview click & hover)
    if action_result is None and gui.new_game_wizard and gui.new_game_wizard.is_alive:
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION):
            wizard_action = gui.new_game_wizard.process_event(event)
            if wizard_action:
                action_result = wizard_action
            elif event.type == pygame.MOUSEBUTTONDOWN and hasattr(gui.new_game_wizard.window, 'get_abs_rect'):
                if gui.new_game_wizard.window.get_abs_rect().collidepoint(event.pos):
                    action_result = {'action': 'ui_handled'}

    if action_result is None and event.type == pygame_gui.UI_BUTTON_PRESSED:
        if DEBUG:
            logger.debug(f"[GUI_Handler DEBUG] UI_BUTTON_PRESSED: event.ui_element={event.ui_element}")

        if event.ui_element in (getattr(gui, 'settings_button', None), getattr(gui, 'ingame_settings_button', None)):
            gui.show_settings_dialog()
            action_result = {'action': 'ui_handled'}

        # Modal AI settings dialog
        elif gui.ai_settings_dialog and gui.ai_settings_dialog.is_alive:
            action_result = gui.ai_settings_dialog.process_event(event)
            if action_result is None:
                action_result = {'action': 'ui_handled'}

        # 1. Main Menu Buttons
        elif gui.new_game_button and event.ui_element == gui.new_game_button:
            logger.debug("New Game button pressed (GUI)")
            gui.show_new_game_wizard()
            action_result = {'action': 'ui_handled'}
        elif gui.load_game_button and event.ui_element == gui.load_game_button:
            logger.debug("Load Game button pressed (Main Menu GUI)")
            gui.show_load_game_dialog()
        elif gui.about_button and event.ui_element == gui.about_button:
            logger.debug("About button pressed (GUI)")
            gui.show_about_screen()
        elif gui.quit_button and event.ui_element == gui.quit_button:
            logger.debug("Quit button pressed (GUI)")
            action_result = {'action': 'quit'}

        # 2. Load Save Dialog Buttons
        elif gui.load_save_cancel_button and event.ui_element == gui.load_save_cancel_button:
            if gui.load_save_window:
                gui.load_save_window.kill()
                gui.load_save_window = None
        elif gui.load_save_confirm_button and event.ui_element == gui.load_save_confirm_button:
            if gui.load_save_selection_list:
                selected = gui.load_save_selection_list.get_single_selection()
                if selected and selected in gui.save_file_paths:
                    filepath = gui.save_file_paths[selected]
                    if gui.load_save_window:
                        gui.load_save_window.kill()
                        gui.load_save_window = None
                    action_result = {'action': 'load_game_file', 'filepath': filepath}
                else:
                    gui.show_warning_dialog("Please select a save file from the list before clicking Load.", title="No Selection")

        # 3. About Screen Buttons
        elif gui.about_screen_back_button and event.ui_element == gui.about_screen_back_button:
            logger.debug("About Back button pressed (GUI)")
            gui.show_main_menu()

        # 4. In-Game HUD Buttons
        elif getattr(gui, 'credits_label', None) is not None and event.ui_element is gui.credits_label:
            from .layout_hud import show_economy_breakdown
            show_economy_breakdown(gui)
            action_result = {'action': 'ui_handled'}
        elif gui.end_turn_button and event.ui_element == gui.end_turn_button:
            logger.debug("End Turn button pressed (GUI)")
            action_result = {'action': 'end_turn'}
        elif gui.comms_button and event.ui_element == gui.comms_button:
            logger.debug("Comms button pressed (GUI)")
            action_result = {'action': 'toggle_comms'}
        elif gui.unit_editor_button and event.ui_element == gui.unit_editor_button:
            logger.debug("Unit Editor button pressed (GUI)")
            action_result = {'action': 'toggle_unit_editor'}
        elif gui.back_button and event.ui_element == gui.back_button:
            logger.debug("Back button pressed (GUI)")
            action_result = {'action': 'navigate_back'}
        elif getattr(gui, 'reset_view_button', None) and event.ui_element == gui.reset_view_button:
            logger.debug("Reset View button pressed (GUI)")
            action_result = {'action': 'reset_galaxy_camera'}

        # 5. Inhibitor Toggle Button
        elif event.ui_element and event.ui_element.object_ids and event.ui_element.object_ids[-1] == '#toggle_inhibitor_button':
            action_result = {'action': 'toggle_inhibitor', 'shift_pressed': dynamic_actions._shift_pressed()}

        # 5b. Cloaking Toggle Button
        elif event.ui_element and event.ui_element.object_ids and event.ui_element.object_ids[-1] == '#toggle_cloaking_button':
            action_result = {'action': 'toggle_cloaking', 'shift_pressed': dynamic_actions._shift_pressed()}

        # 6. Context Menu Buttons
        elif gui.context_menu_buttons and event.ui_element in gui.context_menu_buttons:
            index = gui.context_menu_buttons.index(event.ui_element)
            action_result = context_menu.handle_button_index(gui, index)

        # 7. Dynamic Sidebar Buttons
        elif event.ui_element in gui.dynamic_button_actions and gui.dynamic_button_actions[event.ui_element]:
            button_data = gui.dynamic_button_actions[event.ui_element]
            action_id = button_data['action_id']
            target_data = button_data['target_data']
            action_result = dynamic_actions.build_button_payload(gui, action_id, target_data)

        # 8. In-Game Menu / Pause Menu Buttons
        elif gui.menu_button and event.ui_element == gui.menu_button:
            logger.debug("Menu button pressed (GUI)")
            action_result = {'action': 'toggle_ingame_menu'}
        elif gui.resume_button and event.ui_element == gui.resume_button:
            logger.debug("Resume button pressed (GUI)")
            action_result = {'action': 'toggle_ingame_menu'}
        elif getattr(gui, 'turn_summary_button', None) and event.ui_element == gui.turn_summary_button:
            action_result = {'action': 'show_turn_summary'}
        elif gui.ai_settings_button and event.ui_element == gui.ai_settings_button:
            logger.debug("AI Settings button pressed (GUI)")
            gui.show_ai_settings_dialog()
            action_result = {'action': 'ui_handled'}
        elif gui.save_game_button and event.ui_element == gui.save_game_button:
            logger.debug("Save Game button pressed (GUI)")
            action_result = {'action': 'save_game'}
        elif gui.ingame_load_game_button and event.ui_element == gui.ingame_load_game_button:
            logger.debug("Load Game button pressed (In-Game GUI)")
            gui.show_load_game_dialog()
        elif gui.quit_to_menu_button and event.ui_element == gui.quit_to_menu_button:
            logger.debug("Quit to Main Menu button pressed (GUI)")
            action_result = {'action': 'quit_to_main_menu'}
        # 9. New Game Wizard Buttons
        elif gui.new_game_wizard and gui.new_game_wizard.is_alive:
            wizard_action = gui.new_game_wizard.process_event(event)
            if wizard_action:
                if wizard_action['action'] == 'cancel_new_game_wizard':
                    gui.close_new_game_wizard()
                    action_result = wizard_action
                elif wizard_action['action'] == 'duplicate_player_colors_warning':
                    gui.show_warning_dialog(
                        wizard_action.get('message', "Each player must be assigned a unique color before starting."),
                        title="Duplicate Player Colors",
                    )
                    action_result = {'action': 'ui_handled'}
                elif wizard_action['action'] == 'wizard_settings_error':
                    gui.show_error_dialog(
                        wizard_action.get('message', "Invalid settings parameter."),
                        title=wizard_action.get('title', "Invalid Game Settings"),
                    )
                    action_result = {'action': 'ui_handled'}
                else:
                    action_result = wizard_action
            else:
                action_result = {'action': 'ui_handled'}

        # 9b. Retrofit Wizard Buttons
        elif gui.retrofit_wizard and gui.retrofit_wizard.is_visible:
            wiz_action = gui.retrofit_wizard.process_event(event)
            if wiz_action:
                if wiz_action.get('action') == 'cancel_retrofit':
                    gui.close_retrofit_wizard()
                    action_result = {'action': 'ui_handled'}
                elif wiz_action.get('action') == 'confirm_retrofit':
                    gui.close_retrofit_wizard()
                    action_result = wiz_action
                else:
                    action_result = wiz_action
            else:
                action_result = {'action': 'ui_handled'}

        # 10. Unit Editor Fallthrough
        elif gui.unit_editor_window and gui.unit_editor_window.is_visible:
            editor_action = gui.unit_editor_window.process_event(event)
            if editor_action:
                action_result = _editor_action_to_gui_action(editor_action)
                if action_result is None:
                    action_result = {'action': 'ui_handled'}
            else:
                if DEBUG:
                    logger.debug(f"[GUI_Handler DEBUG] Clicked UI element {event.ui_element} not found in dynamic_button_actions or no action_id.")
        else:
            if DEBUG:
                logger.debug(f"[GUI_Handler DEBUG] Clicked UI element {event.ui_element} not found in dynamic_button_actions or no action_id.")

    elif event.type == pygame_gui.UI_TEXT_ENTRY_FINISHED:
        if gui.unit_name_entry and event.ui_element is gui.unit_name_entry:
            action_result = {'action': 'rename_unit', 'new_name': event.text}

    elif event.type == pygame_gui.UI_TEXT_ENTRY_CHANGED:
        if gui.retrofit_wizard and gui.retrofit_wizard.is_visible:
            wiz_action = gui.retrofit_wizard.process_event(event)
            if wiz_action:
                action_result = wiz_action
        elif gui.unit_editor_window and gui.unit_editor_window.is_visible:
            editor_action = gui.process_unit_editor_event(event)
            if editor_action:
                action_result = _editor_action_to_gui_action(editor_action)
                if action_result is None:
                    action_result = {'action': 'ui_handled'}

    elif event.type == pygame_gui.UI_DROP_DOWN_MENU_CHANGED:
        if gui.retrofit_wizard and gui.retrofit_wizard.is_visible:
            wiz_action = gui.retrofit_wizard.process_event(event)
            if wiz_action:
                action_result = wiz_action
        elif gui.unit_editor_window and gui.unit_editor_window.is_visible:
            editor_action = gui.process_unit_editor_event(event)
            if editor_action:
                action_result = _editor_action_to_gui_action(editor_action)
                if action_result is None:
                    action_result = {'action': 'ui_handled'}
        elif event.ui_element in gui.dynamic_dropdown_actions:
            dropdown_data = gui.dynamic_dropdown_actions[event.ui_element]
            action_id = dropdown_data['action_id']
            target_data = dropdown_data['target_data']
            action_result = dynamic_actions.build_dropdown_payload(gui, action_id, target_data, event.text)
        elif event.ui_element in gui.side_bar_dynamic_elements:
            logger.debug(f"Drop down menu changed (GUI): {event.text}")
            action_result = {'action': 'component_selected', 'component_name': event.text}

    elif event.type == pygame_gui.UI_HORIZONTAL_SLIDER_MOVED:
        if gui.new_game_wizard and gui.new_game_wizard.is_alive:
            gui.new_game_wizard.process_event(event)

    elif event.type == pygame_gui.UI_WINDOW_CLOSE:
        # If the player closed the wizard via the window's own X button
        if (
            gui.ai_settings_dialog
            and event.ui_element is gui.ai_settings_dialog.window
        ):
            gui.close_ai_settings_dialog()
            action_result = {'action': 'ui_handled'}
        elif gui.new_game_wizard and event.ui_element is gui.new_game_wizard.window:
            gui.close_new_game_wizard()
            action_result = {'action': 'cancel_new_game_wizard'}
        elif gui.retrofit_wizard and event.ui_element is gui.retrofit_wizard.window:
            gui.close_retrofit_wizard()
            action_result = {'action': 'ui_handled'}
        elif gui.communications_window and event.ui_element is gui.communications_window.window:
            gui.close_communications_window()
            action_result = {'action': 'ui_handled'}

    if action_result:
        return action_result
    elif handled_by_manager:
        return {'action': 'ui_handled'}
    else:
        return None
