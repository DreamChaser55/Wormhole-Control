"""Human presentation of the turn briefing and current fleet status."""
from html import escape
from typing import Any

import pygame
import pygame_gui

from player_controller import PlayerController
from turn_briefing import BriefingState, current_construction, current_low_antimatter_ships, entry_text
from app_preferences import AppPreferences, TurnSummaryMode


from .theme_loader import create_player_scifi_theme_colors


def is_open(gui):
    window = getattr(gui, "turn_briefing_window", None)
    return isinstance(window, TurnBriefingWindow) and window.window.alive()


def close_briefing(gui: Any, *, acknowledge: bool = False) -> None:
    dialog = getattr(gui, "turn_briefing_window", None)
    if isinstance(dialog, TurnBriefingWindow):
        if acknowledge:
            dialog.player.briefing.acknowledged = True
        dialog.window.kill()
    gui.turn_briefing_window = None


def show_briefing(gui: Any, player: Any, *, automatic: bool = True) -> None:
    state = getattr(player, "briefing", None)
    if player is None or player.controller != PlayerController.HUMAN or not isinstance(state, BriefingState):
        return
    if is_open(gui) and gui.turn_briefing_window.player is player:
        return
    game = gui.game_instance
    needs_fuel_alert = False
    if automatic:
        mode = getattr(game, "preferences", AppPreferences()).turn_summary_mode
        if state.acknowledged or mode == TurnSummaryMode.NEVER:
            return
        needs_fuel_alert = mode == TurnSummaryMode.AUTOMATIC and not (state.current.entries or state.current.omitted_count)
        if needs_fuel_alert and not any(state.low_antimatter_at_turn_start.values()):
            return
    low_ships = current_low_antimatter_ships(game, player)
    if needs_fuel_alert and not any(
        state.low_antimatter_at_turn_start.get(str(ship["unit_id"]), False) for ship in low_ships
    ):
        return
    close_briefing(gui)
    gui.hide_ingame_menu()
    game.is_dragging_camera = False
    game.is_dragging_selection_box = False
    gui.turn_briefing_window = TurnBriefingWindow(gui, player, low_ships=low_ships)


def summary_html(summary, low_ships=()):
    lines = [f"Since End Turn {summary.from_turn}" if summary.from_turn else "Since campaign start"]
    last_category = None
    for entry in summary.entries:
        if entry.category != last_category:
            heading = entry.category.replace("_", " ").capitalize()
            lines.append(f"<b>{escape(heading)}</b>")
            last_category = entry.category
        lines.append(escape(entry_text(entry)))
    if not summary.entries:
        lines.append("No important events.")
    if summary.omitted_count:
        lines.append(f"{summary.omitted_count} additional events omitted by the retention limit.")
    if low_ships:
        lines.append("<br><b>Very low antimatter</b>")
        for ship in low_ships:
            q, r = ship["hex_coord"]
            fuel = ship["antimatter"]
            lines.append(escape(
                f'{ship["name"]} (id:{ship["unit_id"]}) [{ship["system_name"]} {q}, {r}] · '
                f'{fuel["current"]:g}/{fuel["maximum"]:g} AM'
            ))
    lines.append("<br><b>Economy — net change</b>")
    lines.append("End Turn to this opening" if summary.from_turn else "Campaign start to this opening")
    lines.extend(f"{key.title()}: {value:+g}" for key, value in summary.economy)
    if summary.opening_delta is not None:
        lines.append("<b>Opening to opening, including planning</b>")
        lines.extend(f"{key.title()}: {value:+g}" for key, value in summary.opening_delta)
    return "<br>".join(lines)


def current_travel_html(game, player):
    """Current mission context is separate from the frozen historical briefing."""
    from campaign_graph import iter_units
    from game_ai.order_view import public_journey_progress, journey_summary_lines
    if getattr(game, 'galaxy', None) is None:
        return ''
    rows = []
    for unit, _ in iter_units(game.galaxy):
        if unit.owner != player:
            continue
        journey = public_journey_progress(game, player, unit)
        if journey:
            title = escape(f"{unit.name} (id:{unit.id})")
            lines = '<br>'.join(escape(line) for line in journey_summary_lines(journey))
            rows.append(f'<b>{title}</b><br>{lines}')
        if len(rows) >= 16:
            break
    if not rows:
        return ''
    return '<br><br><b>Current travel</b><br><br>' + '<br><br>'.join(rows)


def current_construction_html(game, player):
    rows = current_construction(game, player)
    if not rows:
        return ""
    return "<br><br><b>Current construction</b><br><br>" + "<br>".join(
        escape(f'{row["builder"]} is constructing {row["design"]}, '
               f'{row["turns_completed"]}/{row["turns_required"]} turns complete.')
        for row in rows
    )


class TurnBriefingWindow:
    def __init__(self, gui, player, *, low_ships=None):
        self.gui, self.player = gui, player
        width = min(int(gui.screen_res.x) - 24, int(780 * gui.scale_x))
        height = min(int(gui.screen_res.y) - 24, int(580 * gui.scale_y))
        self.window = pygame_gui.elements.UIWindow(
            pygame.Rect((gui.screen_res.x - width) // 2, (gui.screen_res.y - height) // 2, width, height),
            manager=gui.manager, window_display_title=f"Turn {player.briefing.current.to_turn} — {player.name} briefing",
            object_id="#turn_briefing_window", resizable=False)
        self.window.set_blocking(True)
        bg_color = getattr(gui, 'current_player_bg_color', None)
        border_color = getattr(gui, 'current_player_border_color', None)
        if bg_color is None or border_color is None:
            bg_color, border_color = create_player_scifi_theme_colors(getattr(player, 'color', (255, 255, 255)))
        self.update_theme(bg_color, border_color)
        content_width, content_height = self.window.get_container().get_size()
        pad = max(8, int(14 * gui.scale_x))
        button_height = max(28, int(38 * gui.scale_y))
        if low_ships is None:
            low_ships = current_low_antimatter_ships(gui.game_instance, player)
        self.text = pygame_gui.elements.UITextBox(
            html_text=(summary_html(player.briefing.current, low_ships) + current_construction_html(gui.game_instance, player)
                       + current_travel_html(gui.game_instance, player)),
            relative_rect=pygame.Rect(pad, pad, content_width - 2 * pad, content_height - button_height - 3 * pad),
            manager=gui.manager, container=self.window, object_id="#turn_briefing_text")
        button_width = max(100, int(155 * gui.scale_x))
        self.continue_button = pygame_gui.elements.UIButton(
            pygame.Rect(content_width - button_width - pad, content_height - button_height - pad, button_width, button_height),
            "Continue", manager=gui.manager, container=self.window)
        self.comms_button = pygame_gui.elements.UIButton(
            pygame.Rect(pad, content_height - button_height - pad, button_width, button_height),
            "Open Comms", manager=gui.manager, container=self.window)

    def update_theme(self, bg_color: pygame.Color, border_color: pygame.Color) -> None:
        """Updates window background and border colors to match player sci-fi theme."""
        try:
            self.window.background_colour = bg_color
            if hasattr(self.window, "border_colour"):
                self.window.border_colour = border_color
            self.window.rebuild()
        except Exception:
            pass

    def owns(self, element):
        while element is not None:
            if element is self.window:
                return True
            if not hasattr(element, "get_container"):
                return False
            parent = element.get_container()
            if parent is element:
                return False
            element = parent
        return False

    def process_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            close_briefing(self.gui, acknowledge=True)
            return
        element = getattr(event, "ui_element", None)
        if event.type == pygame_gui.UI_WINDOW_CLOSE and element is self.window:
            close_briefing(self.gui, acknowledge=True)
            return
        if event.type == pygame_gui.UI_BUTTON_PRESSED:
            if element is self.continue_button or element is self.window.close_window_button:
                close_briefing(self.gui, acknowledge=True)
                return
            if element is self.comms_button:
                close_briefing(self.gui, acknowledge=True)
                self.gui.open_communications_window()
                return
        # Filter queued background widget events before UIManager sees them.
        if element is not None and not self.owns(element):
            return
        if event.type in (pygame.TEXTINPUT, pygame.TEXTEDITING):
            return
        self.gui.manager.process_events(event)
