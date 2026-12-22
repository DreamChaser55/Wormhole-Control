"""InputProcessor facade coordinating mouse, keyboard, hover tracking, and context actions."""
import typing
import logging
import pygame
from player_controller import PlayerController, automated_turn_active
from game_actions.turn_presentation import defeat_notice, ai_summary_active
from game_actions.turn_playback import playback_active, planning_effects
from geometry import Position
from game_camera import camera_input_blocked, cancel_camera_drag
from domain.units import Unit
from input_processor.hover_tracker import update_hover_states
from input_processor.keyboard_handler import handle_keyboard_panning, handle_key_down
from input_processor.mouse_handler import (
    handle_mouse_button_down,
    handle_mouse_button_up,
    handle_mouse_motion,
    handle_mouse_click,
)
from input_processor.context_menu_builder import (
    get_refit_context_options,
    get_ability_context_options,
)
from input_processor.context_actions import handle_context_menu_action

logger = logging.getLogger(__name__)


class InputProcessor:
    """Central input processor coordinating pygame events, viewport manipulation, selection, and orders."""

    def __init__(self, game_instance):
        self.game = game_instance
        self.gui = game_instance.gui

    def _cancel_interrupted_camera_drag(self):
        if getattr(self.game, 'is_dragging_camera', False) and (
            self.game.view_mode != self.game.camera_drag_view
            or camera_input_blocked(self.game, self.gui)
        ):
            cancel_camera_drag(self.game)

    def handle_input(self, time_delta: float = 0.016) -> None:
        """Processes user input (keyboard, mouse, UI events).

        Args:
            time_delta (float): Elapsed time since last frame in seconds.
        """
        with planning_effects(self.game):
            self._handle_events(time_delta)

    def _handle_events(self, time_delta):
        mouse_pos_tuple = pygame.mouse.get_pos()
        mouse_pos = Position(mouse_pos_tuple[0], mouse_pos_tuple[1])

        self._cancel_interrupted_camera_drag()
        # Keyboard camera panning in the active map
        from gui.turn_briefing_window import is_open
        from gui.settings_dialog import is_open as settings_is_open
        from gui.planetary_window import is_open as planetary_is_open
        from gui.antimatter_transport_window import is_open as transport_is_open
        from gui.wing_production_window import is_open as wing_is_open
        from gui.dismantling_window import is_open as dismantling_is_open
        if not playback_active(self.game) and not defeat_notice(self.game) and not automated_turn_active(self.game) and not ai_summary_active(self.game) and not (
            is_open(self.gui) or settings_is_open(self.gui) or transport_is_open(self.gui)
            or planetary_is_open(self.gui) or wing_is_open(self.gui) or dismantling_is_open(self.gui)
        ):
            handle_keyboard_panning(self.game, self.gui, time_delta)

        modal_consumed = False
        skipped = False
        for event in pygame.event.get():
            self._cancel_interrupted_camera_drag()
            event_mouse_pos = Position(*event.pos) if hasattr(event, 'pos') else mouse_pos
            if event.type == pygame.QUIT:
                self.game.is_running = False
                return

            if skipped:
                continue
            if playback_active(self.game):
                if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                    self.game.turn_playback.finish()
                    skipped = True
                continue

            if defeat_notice(self.game):
                if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                    self.game.defeat_notice = (0, ())
                    return
                continue
            if ai_summary_active(self.game):
                if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                    self.game.turn_presentation.dismiss_ai_summary()
                    return  # Do not forward this event to the next player's briefing.
                continue
            if automated_turn_active(self.game):
                if (event.type == pygame.KEYDOWN and event.key == pygame.K_e
                        and self.game.current_player.controller == PlayerController.OPENAI
                        and self.game.ai_coordinator.state == 'error' and not self.game.is_ai_input_locked()):
                    self.game.end_turn()
                    return
                continue

            if is_open(self.gui) or settings_is_open(self.gui) or transport_is_open(self.gui) or planetary_is_open(self.gui) or wing_is_open(self.gui) or dismantling_is_open(self.gui):
                self.gui.process_event(event)
                modal_consumed = True
                continue
            if modal_consumed:
                continue
            catalog = getattr(self.gui, 'unit_catalog_window', None)
            catalog_was_open = bool(catalog and catalog.window.alive() is True)
            gui_action = self.gui.process_event(event)

            if gui_action:
                self.game.handle_gui_action(gui_action)
                self._cancel_interrupted_camera_drag()
                if (
                    event.type == pygame.MOUSEBUTTONUP
                    and getattr(event, 'button', None) == 2
                    and getattr(self.game, 'is_dragging_camera', False)
                ):
                    handle_mouse_button_up(
                        self.game, self.gui, event_mouse_pos, event,
                        self.handle_mouse_click, allow_click=False,
                    )
                if event.type in [pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION, pygame.MOUSEWHEEL]:
                    continue

            if catalog_was_open and event.type == pygame.KEYDOWN:
                continue

            if hasattr(self.game, "is_ai_input_locked") and self.game.is_ai_input_locked():
                continue

            if event.type == pygame.KEYDOWN:
                if handle_key_down(self.game, self.gui, event):
                    continue

            elif event.type == pygame.MOUSEBUTTONDOWN:
                handle_mouse_button_down(
                    self.game,
                    self.gui,
                    event,
                    event_mouse_pos,
                    gui_action,
                    self.handle_mouse_click
                )

            elif event.type == pygame.MOUSEBUTTONUP:
                handle_mouse_button_up(
                    self.game, self.gui, event_mouse_pos, event, self.handle_mouse_click
                )

            elif event.type == pygame.MOUSEMOTION:
                handle_mouse_motion(self.game, event_mouse_pos)

            elif event.type == pygame.MOUSEWHEEL:
                self.game.handle_mouse_wheel(event.y)

        self._cancel_interrupted_camera_drag()
        if not skipped and not playback_active(self.game) and not automated_turn_active(self.game) and not ai_summary_active(self.game):
            self.update_hover_states(mouse_pos)

    def update_hover_states(self, mouse_pos: Position) -> None:
        """Updates entity hover state tracking across galaxy, system, and sector views.

        Args:
            mouse_pos (Position): Current mouse screen coordinates.
        """
        update_hover_states(self.game, self.gui, mouse_pos)

    def handle_mouse_click(self, button: int, position: Position) -> None:
        """Handles mouse click events that occur over the main game canvas (outside UI elements).

        Args:
            button (int): Pygame mouse button identifier (1=Left, 2=Middle, 3=Right).
            position (Position): Screen coordinates of the click event.
        """
        handle_mouse_click(self.game, self.gui, button, position)

    def handle_context_menu_action(self, action_id: str, target: typing.Any, *, location_context=None) -> None:
        """Executes the action selected by the user from a right-click context menu.

        Args:
            action_id (str): Identifier of the chosen menu command (e.g., 'move', 'attack', 'patrol').
            target (typing.Any): Target object or coordinate associated with the context menu.
        """
        handle_context_menu_action(self.game, action_id, target, location_context=location_context)

    def get_refit_context_options(self, actors: typing.List[Unit], target_unit: Unit) -> typing.List[typing.Tuple[str, typing.Any]]:
        """Builds context menu options for adding/removing components from a friendly target unit.

        Args:
            actors (list[Unit]): Selected constructor units.
            target_unit (Unit): Target friendly unit to refit.

        Returns:
            list: Refit option entries.
        """
        return get_refit_context_options(self.game, actors, target_unit)

    def get_ability_context_options(self, actors: typing.List[Unit], target_is_unit: bool) -> typing.List[typing.Tuple[str, str]]:
        """Retrieves available unit special abilities applicable to a right-click context target.

        Args:
            actors (list[Unit]): Selected units attempting to perform an ability.
            target_is_unit (bool): True if target is another unit, False if target is a position.

        Returns:
            list of (action_id, display_label) tuples for valid abilities.
        """
        return get_ability_context_options(self.game, actors, target_is_unit)
