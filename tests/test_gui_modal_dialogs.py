from display_config import DisplayConfig
import pytest
from player_controller import PlayerController
import os
import unittest
import pygame
import pygame_gui
from custom_unit_templates import CustomTemplateManager, CustomUnitTemplate
from gui.unit_editor_gui.window import UnitEditorWindow
from gui.unit_editor_gui.template_io import do_save
from domain.units import Unit
from domain.players import Player
from constants import HullSize
from unit_components.commander import Commander
from unit_components.enums import UnitStance
from game_actions import handle_gui_action


@pytest.mark.usefixtures("game_factory")
class TestGUIModalDialogs(unittest.TestCase):

    def setUp(self):
        self.game = self.make_game()
        self.gui = self.game.gui


    def test_show_message_dialogs(self):
        """Test creating info, warning, and error modal dialogs via GUI_Handler."""
        info_dlg = self.gui.show_info_dialog("Info body message", title="System Info")
        self.assertIsInstance(info_dlg, pygame_gui.windows.UIMessageWindow)
        self.assertEqual(len(self.gui.active_dialogs), 1)

        warn_dlg = self.gui.show_warning_dialog("Warning message", title="Caution")
        self.assertIsInstance(warn_dlg, pygame_gui.windows.UIMessageWindow)
        self.assertEqual(len(self.gui.active_dialogs), 2)

        err_dlg = self.gui.show_error_dialog("Error occurred", title="Critical Failure")
        self.assertIsInstance(err_dlg, pygame_gui.windows.UIMessageWindow)
        self.assertEqual(len(self.gui.active_dialogs), 3)

        # Verify scaled title bar height and close button font sizing
        from display_config import display_config_for
        TEXT_SCALE = display_config_for(self.gui).text_scale
        expected_tb_h = int(30 * TEXT_SCALE)
        self.assertAlmostEqual(info_dlg.title_bar_height, expected_tb_h, delta=2)
        if info_dlg.close_window_button:
            expected_close_font_size = int(18 * TEXT_SCALE)
            self.assertAlmostEqual(info_dlg.close_window_button.font.point_size, expected_close_font_size, delta=2)

    def test_clear_and_reset_cleans_dialogs(self):
        """Test that clear_and_reset destroys active modal dialogs."""
        self.gui.show_warning_dialog("Test warning")
        self.gui.show_error_dialog("Test error")
        self.assertEqual(len(self.gui.active_dialogs), 2)

        self.gui.clear_and_reset()
        self.assertEqual(len(self.gui.active_dialogs), 0)

    def test_ai_settings_button_is_disabled_without_ai_players(self):
        self.game.players = [Player("Human", (10, 20, 30), controller=PlayerController.HUMAN)]
        self.gui.show_ingame_menu()
        self.assertIsNotNone(self.gui.ai_settings_button)
        self.assertFalse(self.gui.ai_settings_button.is_enabled)

    def test_ai_settings_dialog_bounds_cancel_and_atomic_apply(self):
        human = Player("Human", (10, 20, 30), controller=PlayerController.HUMAN)
        ai_one = Player(
            "AI One",
            (40, 50, 60),
            controller=PlayerController.OPENAI,
            agent_id="ai-one",
            ai_repair_retries=2,
        )
        ai_two = Player(
            "AI Two",
            (70, 80, 90),
            controller=PlayerController.OPENAI,
            agent_id="ai-two",
            ai_repair_retries=4,
        )
        self.game.players = [human, ai_one, ai_two]
        self.game.game_started = True
        self.gui.show_ingame_menu()
        self.assertTrue(self.gui.ai_settings_button.is_enabled)

        from gui import event_router

        open_event = pygame.event.Event(
            pygame_gui.UI_BUTTON_PRESSED,
            {"ui_element": self.gui.ai_settings_button},
        )
        self.assertEqual(
            event_router.process_event(self.gui, open_event),
            {"action": "ui_handled"},
        )
        dialog = self.gui.ai_settings_dialog
        self.assertEqual([p.name for p in dialog.ai_players], ["AI One", "AI Two"])

        for _ in range(10):
            dialog.process_event(
                pygame.event.Event(
                    pygame_gui.UI_BUTTON_PRESSED,
                    {"ui_element": dialog.plus_buttons[0]},
                )
            )
            dialog.process_event(
                pygame.event.Event(
                    pygame_gui.UI_BUTTON_PRESSED,
                    {"ui_element": dialog.minus_buttons[1]},
                )
            )
        self.assertEqual(dialog.values["ai-one"], 5)
        self.assertEqual(dialog.values["ai-two"], 1)
        self.assertFalse(dialog.plus_buttons[0].is_enabled)
        self.assertFalse(dialog.minus_buttons[1].is_enabled)

        dialog.process_event(
            pygame.event.Event(
                pygame_gui.UI_BUTTON_PRESSED,
                {"ui_element": dialog.cancel_button},
            )
        )
        self.assertEqual(ai_one.ai_repair_retries, 2)
        self.assertEqual(ai_two.ai_repair_retries, 4)

        self.gui.show_ai_settings_dialog()
        dialog = self.gui.ai_settings_dialog
        assert ai_one.ai_quiet_mode == "off"
        for _ in range(2):
            dialog.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED,
                                                   {"ui_element": dialog.quiet_buttons[0]}))
        assert dialog.quiet_modes["ai-one"] == "continue"
        dialog.values["ai-one"] = 3
        dialog.values["ai-two"] = 5
        self.game.ai_coordinator.state = "thinking"
        apply_action = dialog.process_event(
            pygame.event.Event(
                pygame_gui.UI_BUTTON_PRESSED,
                {"ui_element": dialog.apply_button},
            )
        )
        self.game.handle_gui_action(apply_action)
        self.game.ai_coordinator.state = "idle"
        assert ai_one.ai_quiet_mode == "continue" and ai_two.ai_quiet_mode == "off"
        self.assertEqual(ai_one.ai_repair_retries, 3)
        self.assertEqual(ai_two.ai_repair_retries, 5)
        self.assertIsNone(self.gui.ai_settings_dialog)

    def test_save_game_success_and_load_failure_modal(self):
        """Test modal dialogs during save success and load failure."""
        self.game.game_started = True
        self.game.start_new_game()

        # Save game should spawn an info dialog
        save_path = self.game.save_game("test_modal_save.json")
        self.assertIsNotNone(save_path)
        self.assertGreater(len(self.gui.active_dialogs), 0)

        # Clean up save file
        if os.path.exists(save_path):
            os.remove(save_path)

        self.gui.clear_and_reset()

        # Load non-existent save file should spawn an error dialog
        result = self.game.load_game("non_existent_invalid_path.json")
        self.assertFalse(result)
        self.assertGreater(len(self.gui.active_dialogs), 0)
        err_dlg = self.gui.active_dialogs[-1]
        self.assertIn("Load Game Error", err_dlg.window_display_title)

    def test_unit_editor_validation_modal(self):
        """Test unit designer invalid save triggers warning popup."""
        tmp_mgr = CustomTemplateManager()
        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)

        # Trying to save without display name should trigger warning modal
        editor_win._display_entry.set_text("")
        res = do_save(editor_win)
        self.assertIsNone(res)

        active_windows = [
            w for w in self.gui.manager.get_sprite_group().sprites()
            if isinstance(w, pygame_gui.windows.UIMessageWindow)
        ]
        self.assertEqual(len(active_windows), 1)

    def test_unit_editor_single_modal_on_event(self):
        """Test that clicking save button in unit editor spawns exactly 1 modal (no double-spawn)."""
        self.gui.open_unit_editor(self.game.custom_template_manager)
        editor = self.gui.unit_editor_window
        editor._display_entry.set_text("")  # Invalid: no display name

        event = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor._save_button})
        from gui import event_router
        event_router.process_event(self.gui, event)

        active_windows = [
            w for w in self.gui.manager.get_sprite_group().sprites()
            if isinstance(w, pygame_gui.windows.UIMessageWindow)
        ]
        self.assertEqual(len(active_windows), 1)

    def test_unit_editor_save_overwrite_confirmation_modal_trigger(self):
        """Test that saving a loaded existing design template opens the SaveConfirmationDialog."""
        from gui.unit_editor_gui.save_dialog import SaveConfirmationDialog
        from custom_unit_templates import ComponentConfig
        tmp_mgr = CustomTemplateManager()
        t = CustomUnitTemplate("Scout Alpha", HullSize.MEDIUM, ComponentConfig(has_engine=True, engine_speed=100.0))
        tmp_mgr.save_design(t)

        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)
        editor_win.show()
        editor_win._sync_widgets_from_template(t)
        self.assertEqual(editor_win._editing_name, "Scout Alpha")

        # Modify speed
        editor_win._engine_speed_entry.set_text("150")

        # Press Save button
        event = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_button})
        res = editor_win.process_event(event)

        self.assertEqual(res, "ui_handled")
        self.assertIsNotNone(editor_win._save_dialog)
        self.assertTrue(editor_win._save_dialog.alive())
        self.assertIsInstance(editor_win._save_dialog, SaveConfirmationDialog)
        self.assertEqual(editor_win._save_dialog.editing_name, "Scout Alpha")
        self.assertEqual(editor_win._save_dialog.window.window_display_title, "Save Design Template")

        # Cleanup
        tmp_mgr.delete_design("Scout Alpha")
        editor_win.kill()

    def test_unit_editor_save_overwrite_confirmed(self):
        """Test confirming overwrite replaces the existing design in template manager."""
        from custom_unit_templates import ComponentConfig
        tmp_mgr = CustomTemplateManager()
        t = CustomUnitTemplate("Scout Beta", HullSize.MEDIUM, ComponentConfig(has_engine=True, engine_speed=100.0))
        tmp_mgr.save_design(t)

        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)
        editor_win.show()
        editor_win._sync_widgets_from_template(t)
        editor_win._engine_speed_entry.set_text("180")

        # Click Save to open dialog
        save_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_button})
        editor_win.process_event(save_ev)
        self.assertTrue(editor_win._save_dialog.alive())

        # Click Overwrite in dialog
        overwrite_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_dialog.overwrite_button})
        res = editor_win.process_event(overwrite_ev)

        self.assertEqual(res, "design_saved")
        self.assertIsNone(editor_win._save_dialog)
        saved = tmp_mgr.get_design("Scout Beta")
        self.assertIsNotNone(saved)
        self.assertEqual(saved.components.engine_speed, 180.0)

        # Cleanup
        tmp_mgr.delete_design("Scout Beta")
        editor_win.kill()

    def test_unit_editor_save_as_new_from_dialog(self):
        """Test choosing Save as New creates a new template and leaves the original untouched."""
        from custom_unit_templates import ComponentConfig
        tmp_mgr = CustomTemplateManager()
        t = CustomUnitTemplate("Scout Gamma", HullSize.MEDIUM, ComponentConfig(has_engine=True, engine_speed=100.0))
        tmp_mgr.save_design(t)

        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)
        editor_win.show()
        editor_win._sync_widgets_from_template(t)
        editor_win._engine_speed_entry.set_text("200")

        # Click Save to open dialog
        save_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_button})
        editor_win.process_event(save_ev)
        self.assertTrue(editor_win._save_dialog.alive())

        # Enter new name and click Save as New
        editor_win._save_dialog.new_name_entry.set_text("Scout Gamma Speedster")
        save_as_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_dialog.save_as_button})
        res = editor_win.process_event(save_as_ev)

        self.assertEqual(res, "design_saved")
        self.assertIsNone(editor_win._save_dialog)

        # Original template must remain intact with original speed
        orig = tmp_mgr.get_design("Scout Gamma")
        self.assertIsNotNone(orig)
        self.assertEqual(orig.components.engine_speed, 100.0)

        # New template must exist with modified speed
        new_design = tmp_mgr.get_design("Scout Gamma Speedster")
        self.assertIsNotNone(new_design)
        self.assertEqual(new_design.components.engine_speed, 200.0)

        # Cleanup
        tmp_mgr.delete_design("Scout Gamma")
        tmp_mgr.delete_design("Scout Gamma Speedster")
        editor_win.kill()

    def test_unit_editor_save_cancel_dialog(self):
        """Test cancelling the save dialog aborts the save operation and leaves templates untouched."""
        from custom_unit_templates import ComponentConfig
        tmp_mgr = CustomTemplateManager()
        t = CustomUnitTemplate("Scout Delta", HullSize.MEDIUM, ComponentConfig(has_engine=True, engine_speed=100.0))
        tmp_mgr.save_design(t)

        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)
        editor_win.show()
        editor_win._sync_widgets_from_template(t)
        editor_win._engine_speed_entry.set_text("220")

        # Click Save to open dialog
        save_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_button})
        editor_win.process_event(save_ev)
        self.assertTrue(editor_win._save_dialog.alive())

        # Click Cancel
        cancel_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_dialog.cancel_button})
        res = editor_win.process_event(cancel_ev)

        self.assertEqual(res, "ui_handled")
        self.assertIsNone(editor_win._save_dialog)

        # Original template is unchanged in manager
        orig = tmp_mgr.get_design("Scout Delta")
        self.assertIsNotNone(orig)
        self.assertEqual(orig.components.engine_speed, 100.0)

        # Cleanup
        tmp_mgr.delete_design("Scout Delta")
        editor_win.kill()

    def test_unit_editor_save_as_new_button_direct(self):
        """Test Column 1 Save as New button saves directly for unique names or opens modal for existing names."""
        tmp_mgr = CustomTemplateManager()
        editor_win = UnitEditorWindow(self.gui.manager, DisplayConfig(1280, 720), tmp_mgr)
        editor_win.show()

        # 1. Unique brand new design -> direct save
        editor_win._display_entry.set_text("Brand New Ship Unique")
        editor_win._comp.has_engine = True
        save_as_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_as_button})
        res = editor_win.process_event(save_as_ev)

        self.assertEqual(res, "design_saved")
        self.assertIsNotNone(tmp_mgr.get_design("Brand New Ship Unique"))
        self.assertIsNone(editor_win._save_dialog)

        # 2. Duplicate / loaded name -> triggers dialog
        save_as_dup_ev = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": editor_win._save_as_button})
        res2 = editor_win.process_event(save_as_dup_ev)
        self.assertEqual(res2, "ui_handled")
        self.assertIsNotNone(editor_win._save_dialog)
        self.assertTrue(editor_win._save_dialog.alive())

        # Cleanup
        tmp_mgr.delete_design("Brand New Ship Unique")
        editor_win.kill()

    def test_disallowed_stance_warning_modal(self):
        """Test setting disallowed stance triggers warning popup dialog."""
        self.game.start_new_game()
        player = self.game.players[0]
        from domain.coordinates import HexCoord
        from geometry import Position
        unit = Unit(
            name="Test Ship",
            owner=player,
            hull_size=HullSize.MEDIUM,
            position=Position(0, 0),
            in_hex=HexCoord(0, 0),
            in_system="Sol",
            game=self.game
        )
        unit.add_component(Commander(unit))
        unit.commander_component.allowed_stances = [UnitStance.DO_NOTHING]
        self.game.galaxy.systems['Sol'].add_unit(unit)

        action = {'action': 'set_stance', 'unit_id': unit.id, 'stance_display_name': UnitStance.ATTACK_SAME_SYSTEM.display_name}
        handle_gui_action(self.game, action)

        self.assertGreater(len(self.gui.active_dialogs), 0)
        warn_dlg = self.gui.active_dialogs[-1]
        self.assertIn("Invalid Stance", warn_dlg.window_display_title)

    def test_wizard_allows_shared_colors_and_reports_resource_errors(self):
        """Wizard accepts shared colors and displays strict resource errors without losing input."""
        self.gui.show_new_game_wizard()
        wizard = self.gui.new_game_wizard
        wizard.go_to_stage(2)
        wizard._player_color_indices[0] = wizard._player_color_indices[1] = 0
        event = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": wizard.start_button})
        from gui import event_router
        action = event_router.process_event(self.gui, event)
        self.assertEqual(action['action'], 'start_new_game_with_settings')
        wizard._credits_entry.set_text('')
        action = event_router.process_event(self.gui, event)
        self.assertEqual(action, {'action': 'ui_handled'})
        self.assertTrue(wizard.is_alive)
        self.assertEqual(wizard._credits_entry.get_text(), '')
        self.assertIn('Invalid Game Settings', self.gui.active_dialogs[-1].window_display_title)
        self.gui.draw(pygame.Surface((1280, 720)))

    def test_wizard_cycles_and_preserves_controller_and_reasoning_effort(self):
        self.gui.show_new_game_wizard()
        wizard = self.gui.new_game_wizard
        wizard.go_to_stage(2)
        button = wizard._player_type_buttons[0]

        expected_states = (
            (PlayerController.CODEX, "medium", "Codex"),
            (PlayerController.OPENAI, "medium", "AI: Medium"),
            (PlayerController.OPENAI, "high", "AI: High"),
            (PlayerController.OPENAI, "low", "AI: Low"),
            (PlayerController.HUMAN, "medium", "Human"),
        )
        for controller, reasoning_effort, label in expected_states:
            event = pygame.event.Event(
                pygame_gui.UI_BUTTON_PRESSED,
                {"ui_element": button},
            )
            wizard.process_event(event)
            self.assertEqual(wizard._player_controllers[0], controller)
            self.assertEqual(
                wizard._player_ai_reasoning_efforts[0], reasoning_effort
            )
            self.assertEqual(button.text, label)

        wizard.process_event(
            pygame.event.Event(
                pygame_gui.UI_BUTTON_PRESSED,
                {"ui_element": button},
            )
        )
        wizard._full_rebuild()
        self.assertEqual(wizard._player_controllers[0], PlayerController.CODEX)
        self.assertEqual(wizard._player_ai_reasoning_efforts[0], "medium")
        self.assertEqual(wizard._player_type_buttons[0].text, "Codex")

        action = wizard._build_start_action()
        player_config = action["settings"].player_configs[0]
        self.assertEqual(player_config.controller, PlayerController.CODEX)
        self.assertEqual(player_config.ai_reasoning_effort, "medium")

    def test_wizard_invalid_radius_and_distance_error_dialogs(self):
        """Test that Start Game with invalid system radius or distance displays a modal error dialog."""
        self.gui.show_new_game_wizard()
        wizard = self.gui.new_game_wizard
        self.assertIsNotNone(wizard)

        # Unique colors so color validation passes
        wizard._player_color_indices[0] = 0
        wizard._player_color_indices[1] = 1
        wizard._player_color_indices[2] = 2

        # 1. Inverted radius: min=8, max=4
        wizard._sys_radius_min_slider.set_current_value(8)
        wizard._sys_radius_max_slider.set_current_value(4)

        event = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": wizard.next_button})
        from gui import event_router
        action = event_router.process_event(self.gui, event)

        self.assertEqual(action, {'action': 'ui_handled'})
        self.assertGreater(len(self.gui.active_dialogs), 0)
        err_dlg = self.gui.active_dialogs[-1]
        self.assertIn("Invalid Game Settings", err_dlg.window_display_title)
        self.assertTrue(wizard.is_alive)

        # Fix radius, but invert distance: min=200, max=100
        wizard._sys_radius_min_slider.set_current_value(4)
        wizard._sys_radius_max_slider.set_current_value(8)
        wizard._min_dist_slider.set_current_value(200)
        wizard._max_dist_slider.set_current_value(100)

        action = event_router.process_event(self.gui, event)
        self.assertEqual(action, {'action': 'ui_handled'})
        err_dlg = self.gui.active_dialogs[-1]
        self.assertIn("Invalid Game Settings", err_dlg.window_display_title)

    def test_game_settings_post_init_validation(self):
        """Test that direct instantiation of GameSettings with invalid settings raises ValueError."""
        from game_settings import GameSettings
        with self.assertRaises(ValueError) as ctx:
            GameSettings(system_radius_min=9, system_radius_max=4)
        self.assertIn("Min System Radius (9) cannot be greater than Max System Radius (4)", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            GameSettings(min_system_distance=200.0, max_system_distance=100.0)
        self.assertIn("Min System Distance (200) must be strictly less than Max System Distance (100)", str(ctx.exception))

    def test_income_and_upkeep_dialog_headers_sorting_and_height(self):
        """Clicking Credits opens a taller dialog with colored headers and descending section entries."""
        from constants import PlanetType
        from domain.celestials import Moon, Planet
        from domain.coordinates import HexCoord
        from geometry import Position
        from gui import event_router
        from gui.layout_hud import (
            ECONOMY_INCOME_HEADER_COLOR,
            ECONOMY_UPKEEP_HEADER_COLOR,
            format_economy_breakdown_html,
        )
        from unit_components.civilian_habitat import CivilianHabitatComponent
        from unit_components.enums import SabotageType
        from unit_components.intelligence import Agent

        self.assertTrue(self.game.start_new_game())
        player, enemy = self.game.players[0], self.game.players[1]
        system_name = next(iter(self.game.galaxy.systems))
        system = self.game.galaxy.systems[system_name]

        # Clear existing owned colonies and units for deterministic ordering assertions
        for _, body in list(system.get_all_celestial_bodies()):
            if getattr(body, "owner", None) is player:
                body.owner = None
                body.population = 0.0
        for existing_system in self.game.galaxy.systems.values():
            for unit, _ in list(existing_system.get_all_units()):
                if unit.owner is player:
                    existing_system.remove_unit(unit)

        def add_colony(name: str, pop: float, owner: Player) -> Planet:
            body = Planet(HexCoord(0, 0), system_name, PlanetType.TERRAN)
            body.name = name
            body.owner = owner
            body.population = pop
            system.add_celestial_body(body)
            return body

        add_colony("Small Outpost", 10.0, player)
        add_colony("Capital Prime", 100.0, player)
        add_colony("Mid Colony", 40.0, player)
        moon = Moon(HexCoord(1, 0), system_name)
        moon.owner, moon.population = player, 20.0
        system.add_celestial_body(moon)

        enemy_world = add_colony("Enemy Core", 60.0, enemy)
        agent = Agent(player, source_unit_id=0, target_type="CELESTIAL_BODY", target_id=enemy_world.id)
        agent.active_sabotage = SabotageType.ECONOMY
        enemy_world.infiltrating_agents.append(agent)

        def add_unit(name: str, hull: HullSize, hull_usage: float, *, habitat_bonus: float = 0.0) -> Unit:
            unit = Unit(
                name=name,
                owner=player,
                hull_size=hull,
                position=Position(0, 0),
                in_hex=HexCoord(0, 0),
                in_system=system_name,
                game=self.game,
            )
            if habitat_bonus > 0.0:
                hab = CivilianHabitatComponent(unit)
                hab.economic_bonus = habitat_bonus
                unit.add_component(hab)
            unit.current_hull_usage = hull_usage
            system.add_unit(unit)
            return unit

        add_unit("Small Habitat", HullSize.SMALL, 20.0, habitat_bonus=12.0)
        add_unit("Grand Habitat", HullSize.LARGE, 80.0, habitat_bonus=30.0)
        add_unit("Mid Habitat", HullSize.MEDIUM, 40.0, habitat_bonus=18.0)

        default_dlg = self.gui.show_info_dialog("Default", title="Default")
        default_height = default_dlg.get_abs_rect().height
        default_text_height = default_dlg.text_block.get_abs_rect().height
        default_dlg.kill()

        event = pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, {"ui_element": self.gui.credits_label})
        self.assertEqual(event_router.process_event(self.gui, event), {"action": "ui_handled"})

        dlg = self.gui.active_dialogs[-1]
        self.assertEqual(dlg.window_display_title, "Income and Upkeep")
        self.assertGreater(dlg.get_abs_rect().height, default_height)
        self.assertGreater(dlg.text_block.get_abs_rect().height, default_text_height)

        html = dlg.text_block.html_text
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'>Income ", html)
        self.assertIn(f"<font color='{ECONOMY_UPKEEP_HEADER_COLOR}'>Upkeep ", html)
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'>Net +", html)
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'><b>Income from colonies</b></font>", html)
        self.assertIn(
            f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'><b>Income from civilian habitats</b></font>",
            html,
        )
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'><b>Intelligence income</b></font>", html)
        self.assertIn(f"<font color='{ECONOMY_UPKEEP_HEADER_COLOR}'><b>Fleet upkeep</b></font>", html)

        # Colonies sorted highest credits -> lowest
        colonies_idx = html.index("<b>Income from colonies</b>")
        habitats_idx = html.index("<b>Income from civilian habitats</b>")
        colonies_section = html[colonies_idx:habitats_idx]
        self.assertLess(colonies_section.index("Capital Prime"), colonies_section.index("Mid Colony"))
        self.assertLess(colonies_section.index("Mid Colony"), colonies_section.index("Small Outpost"))
        self.assertIn("60.00 credits (includes +10.00 moon bonus)", colonies_section)
        self.assertNotIn("+0.00 moon bonus", colonies_section)

        # Civilian habitats sorted highest credits -> lowest
        upkeep_idx = html.index("<b>Fleet upkeep</b>")
        habitats_section = html[habitats_idx:upkeep_idx]
        self.assertLess(habitats_section.index("Grand Habitat"), habitats_section.index("Mid Habitat"))
        self.assertLess(habitats_section.index("Mid Habitat"), habitats_section.index("Small Habitat"))

        # Fleet upkeep sorted highest upkeep -> lowest
        upkeep_section = html[upkeep_idx:]
        self.assertLess(upkeep_section.index("Grand Habitat"), upkeep_section.index("Mid Habitat"))
        self.assertLess(upkeep_section.index("Mid Habitat"), upkeep_section.index("Small Habitat"))

        # Negative net colors Net red while keeping Income green and Upkeep red
        deficit_html = format_economy_breakdown_html(
            {
                "income": 10.0,
                "upkeep": 25.5,
                "income_breakdown": {"colonies": [], "habitats": [], "siphoned_credits": 0.0},
                "upkeep_breakdown": [],
            }
        )
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'>Income 10.00</font>", deficit_html)
        self.assertIn(f"<font color='{ECONOMY_UPKEEP_HEADER_COLOR}'>Upkeep 25.50</font>", deficit_html)
        self.assertIn(f"<font color='{ECONOMY_UPKEEP_HEADER_COLOR}'>Net -15.50</font>", deficit_html)

        # Zero net uses green (non-negative)
        even_html = format_economy_breakdown_html(
            {
                "income": 12.0,
                "upkeep": 12.0,
                "income_breakdown": {"colonies": [], "habitats": [], "siphoned_credits": 0.0},
                "upkeep_breakdown": [],
            }
        )
        self.assertIn(f"<font color='{ECONOMY_INCOME_HEADER_COLOR}'>Net +0.00</font>", even_html)
