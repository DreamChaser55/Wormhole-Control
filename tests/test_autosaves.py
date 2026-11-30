"""Round checkpoints, retention, and recovery through the application."""
from concurrent.futures import Future
from hashlib import sha256
from itertools import count
import json
import os
from pathlib import Path
import subprocess

import pygame
import pygame_gui
import pytest

from app_preferences import AppPreferences, save_preferences
from campaign_graph import iter_units
from game_ai.adapters.fake import FakePlanningProvider
from game_ai.contracts import CommandBatch, TurnPlan
from game_ai.coordinator import AgentTurnCoordinator
from game_control_protocol import PROTOCOL_VERSION
from game_settings import GameSettings, PLAYER_COLOR_PALETTE, PlayerConfig
from player_controller import PlayerController
import save_manager
from tests.support.ai import EMPTY_PATCH
from tests.support.campaigns import campaign


def settings(*controllers):
    players = [
        PlayerConfig(f"Faction {index}", PLAYER_COLOR_PALETTE[index - 1][1], controller=controller, team_id=index)
        for index, controller in enumerate(controllers, start=1)
    ]
    return GameSettings(num_systems=len(players), system_radius_min=3, system_radius_max=3,
                        starting_population=10, seed=42, player_configs=players)


def checkpoints():
    return sorted(save_manager.list_autosave_files(), key=lambda save: save["generation"])


def test_checkpoint_follows_completed_round_and_restores_handoff(game_factory):
    game = game_factory()
    setup = settings(*([PlayerController.HUMAN] * 3))
    assert game.start_new_game(setup)
    assert [save["turn_number"] for save in checkpoints()] == [1]
    assert not game.gui.active_dialogs
    homeworld = game.galaxy.get_celestial_body_by_id(game.current_player.homeworld_id)
    population_after_round = homeworld.population * (1 + homeworld.population_growth_rate)
    sensors = next(unit.sensors_component for unit, _ in iter_units(game.galaxy)
                   if unit.owner is game.current_player and unit.sensors_component)
    sensors.long_range_hexes = 2

    game.players[-1].defeated = True
    game.end_turn()
    assert (game.turn_number, game.current_player_index) == (1, 1)
    assert [save["turn_number"] for save in checkpoints()] == [1]
    game.end_turn()
    assert (game.turn_number, game.current_player_index) == (2, 0)

    initial, new_round = checkpoints()
    assert (initial["turn_number"], new_round["turn_number"]) == (1, 2)
    assert homeworld.population == pytest.approx(population_after_round)
    briefing = game.current_player.briefing.current
    intel = dict(game.current_player.sector_intel)
    assert briefing.to_turn == 2
    assert 2 in intel.values()
    raw = json.loads(Path(new_round["filepath"]).read_text(encoding="utf-8"))
    assert 2 in raw["players"][0]["sector_intel"].values()
    assert game.load_game(new_round["filepath"])
    assert (game.turn_number, game.current_player_index) == (2, 0)
    assert game.players[-1].defeated
    restored_homeworld = game.galaxy.get_celestial_body_by_id(game.current_player.homeworld_id)
    assert restored_homeworld.population == pytest.approx(population_after_round)
    assert game.current_player.briefing.current == briefing
    assert game.current_player.sector_intel == intel

    setup.starting_population = -1
    assert not game.start_new_game(setup)
    for player in game.players:
        player.defeated = True
    game.end_turn()
    assert checkpoints() == [initial, new_round]


def test_preference_pauses_writes_and_keeps_published_checkpoints(game_factory):
    save_preferences(AppPreferences(autosave_enabled=False))
    game = game_factory()
    assert game.start_new_game(settings(PlayerController.HUMAN, PlayerController.HUMAN))
    game.end_turn()
    game.end_turn()
    assert checkpoints() == []

    game.preferences = AppPreferences()
    game.end_turn()
    assert checkpoints() == []
    game.end_turn()
    saved, = checkpoints()
    assert saved["turn_number"] == 3

    game.preferences = AppPreferences(autosave_enabled=False)
    game.end_turn()
    game.end_turn()
    assert game.turn_number == 4
    assert checkpoints() == [saved]


def test_openai_turn_writes_checkpoint_at_round_boundary(game_factory):
    game = game_factory()
    game.ai_coordinator.shutdown()
    provider = FakePlanningProvider([TurnPlan((), CommandBatch((), end_turn=True), EMPTY_PATCH)])
    game.ai_coordinator = AgentTurnCoordinator(game, provider=provider)
    assert game.start_new_game(settings(PlayerController.HUMAN, PlayerController.OPENAI))
    game.end_turn()
    assert [save["turn_number"] for save in checkpoints()] == [1]

    assert game.ai_coordinator.start_current_turn()
    game.ai_coordinator._future.result(timeout=5)
    game.ai_coordinator.update()

    assert provider.requests[0].turn_number == 1
    assert (game.turn_number, game.current_player_index) == (2, 0)
    assert [save["turn_number"] for save in checkpoints()] == [1, 2]


def test_retention_uses_generation_across_campaigns_and_replayed_rounds():
    first = campaign()
    first.campaign_id = "First-Campaign"
    second = campaign()
    second.campaign_id = "first-campaign"
    second_checkpoint = save_manager.save_autosave(second)
    manual = Path(save_manager.save_game_to_file(first, "manual.json"))
    manual_contents = manual.read_bytes()

    originals = []
    for turn in range(1, 5):
        first.turn_number = turn
        originals.append(save_manager.save_autosave(first))
    assert not originals[0].exists()
    assert save_manager.load_game_from_file(first, str(originals[1]))
    first.turn_number += 1
    replayed = save_manager.save_autosave(first)

    assert set(replayed.parent.iterdir()) == {originals[2], originals[3], replayed}
    assert [save["turn_number"] for save in checkpoints() if save["campaign_id"] == first.campaign_id] == [3, 4, 3]
    assert replayed.parent != second_checkpoint.parent
    assert second_checkpoint.is_file()
    assert manual.read_bytes() == manual_contents


def test_write_failure_preserves_published_checkpoints_and_allows_turn(game_factory, monkeypatch, caplog):
    game = game_factory()
    assert game.start_new_game(settings(PlayerController.HUMAN, PlayerController.HUMAN))
    for _ in range(4):
        game.end_turn()
    published = {Path(save["filepath"]): Path(save["filepath"]).read_bytes() for save in checkpoints()}
    assert len(published) == 3

    def fail_replace(source, target):
        raise OSError("disk failure")

    with monkeypatch.context() as patch:
        patch.setattr(save_manager.os, "replace", fail_replace)
        game.end_turn()
        game.end_turn()

    assert (game.turn_number, game.current_player_index) == (4, 0)
    assert "Could not autosave campaign" in caplog.text
    assert not game.gui.active_dialogs
    for path, contents in published.items():
        assert path.read_bytes() == contents
        assert set(path.parent.iterdir()) == set(published)


def test_prune_failure_hides_old_checkpoint_and_retries(monkeypatch, caplog):
    game = campaign()
    oldest, second, third = [save_manager.save_autosave(game) for _ in range(3)]
    unlink = Path.unlink

    def refuse_oldest(path, *args, **kwargs):
        if path == oldest:
            raise PermissionError("checkpoint is in use")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse_oldest)
        fourth = save_manager.save_autosave(game)
    assert "Could not remove old autosave" in caplog.text
    assert oldest.exists()
    assert [Path(save["filepath"]) for save in checkpoints()] == [second, third, fourth]

    fifth = save_manager.save_autosave(game)
    assert set(fifth.parent.iterdir()) == {third, fourth, fifth}


@pytest.mark.parametrize("redirect", ["root", "campaign"])
def test_managed_directory_rejects_redirects(tmp_path, redirect):
    game = campaign()
    key = sha256(game.campaign_id.encode("ascii")).hexdigest()
    root = Path(save_manager.SAVES_DIR) / "autosaves"
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = (outside / key if redirect == "root" else outside) / "1.json"
    sentinel.parent.mkdir(exist_ok=True)
    sentinel.write_text("untouched", encoding="utf-8")
    link = root if redirect == "root" else root / key
    link.parent.mkdir(parents=True)
    if os.name == "nt":
        result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                                capture_output=True, text=True)
        if result.returncode:
            pytest.skip(f"Junction creation unavailable: {result.stderr.strip()}")
    else:
        link.symlink_to(outside, target_is_directory=True)

    try:
        with pytest.raises(ValueError, match="expected locations"):
            save_manager.save_autosave(game)
        with pytest.raises(ValueError, match="expected locations"):
            save_manager.resolve_autosave(f"@autosave-{key}-1.json")
        errors = []
        assert not save_manager.load_game_from_file(game, str(root / key / "1.json"), on_error=errors.append)
        assert "expected locations" in errors[0]
        assert checkpoints() == []
        assert list(outside.rglob("*.json")) == [sentinel]
        assert sentinel.read_text(encoding="utf-8") == "untouched"
    finally:
        if os.name == "nt":
            os.rmdir(link)


@pytest.mark.parametrize("ingame", [False, True])
def test_load_game_picker_lists_sorted_and_restores_checkpoint(game_factory, ingame):
    game = game_factory()
    assert game.start_new_game(settings(PlayerController.HUMAN, PlayerController.HUMAN))
    saved, = checkpoints()
    manual = save_manager.save_game_to_file(game, "manual.json")
    os.utime(manual, (1_700_000_000, 1_700_000_000))
    campaign_id = game.campaign_id
    credits = game.current_player.credits
    game.current_player.credits += 500

    gui = game.gui
    if ingame:
        gui.show_ingame_menu()
        open_picker = gui.ingame_load_game_button
    else:
        game.quit_to_main_menu()
        open_picker = gui.load_game_button
    gui.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, ui_element=open_picker))
    selected, manual_label = gui.save_file_paths
    assert selected.startswith("Autosave · Round 1")
    assert saved["timestamp"][:10] in selected and campaign_id in selected
    assert manual_label.startswith("manual.json")

    selection = gui.load_save_selection_list
    button = selection.item_list[0]["button_element"]
    selection.process_event(pygame.event.Event(pygame_gui.UI_BUTTON_PRESSED, ui_element=button))
    load_action = gui.process_event(pygame.event.Event(
        pygame_gui.UI_BUTTON_PRESSED, ui_element=gui.load_save_confirm_button))
    game.handle_gui_action(load_action)

    assert game.game_started
    assert game.current_player.credits == credits
    assert checkpoints() == [saved]


def test_codex_lists_and_loads_read_only_checkpoint_names(game_factory):
    game = game_factory()
    request_ids = count(1)

    def send(action, **fields):
        payload = {"action": action, "protocol_version": PROTOCOL_VERSION,
                   "request_id": str(next(request_ids)), **fields}
        return game.control_service._dispatch_or_wait(payload, Future())

    assert game.start_new_game(settings(PlayerController.HUMAN, PlayerController.CODEX))
    before, = send("list_saves")["data"]["saves"]
    game.end_turn()
    token = send("observe")["data"]["turn_token"]
    assert send("end_turn", turn_token=token)["ok"]
    latest, initial = send("list_saves")["data"]["saves"]
    assert initial == before and latest["turn_number"] == 2 and latest["compatible"]
    assert latest["save_name"].startswith("@autosave-")

    campaign_token = send("status")["state"]["campaign_token"]
    response = send("save_game", campaign_token=campaign_token, save_name=latest["save_name"], overwrite=True)
    assert response["error"]["code"] == "invalid_save_name"
    assert send("load_game", save_name=latest["save_name"])["error"]["code"] == "campaign_active"

    for _ in range(2):
        save_manager.save_autosave(game)
    save_root = Path(save_manager.SAVES_DIR)
    for index in range(64):
        manual = save_root / f"manual-{index}.json"
        manual.write_text(json.dumps({"game_state": {"turn_number": 1}}), encoding="utf-8")
        os.utime(manual, (1_700_000_000, 1_700_000_000))
    listing = send("list_saves")["data"]
    assert len(listing["saves"]) == 64 and listing["omitted_count"] == 3
    assert latest in listing["saves"] and initial not in listing["saves"]
    assert send("return_to_menu", campaign_token=campaign_token)["ok"]
    assert send("load_game", save_name=initial["save_name"])["error"]["code"] == "load_failed"
    assert send("load_game", save_name="@autosave-../1.json")["error"]["code"] == "invalid_save_name"
    assert send("load_game", save_name=latest["save_name"])["ok"]
    assert (game.turn_number, game.current_player_index) == (2, 0)
