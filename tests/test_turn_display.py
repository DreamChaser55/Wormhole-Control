from display_config import DisplayConfig
from player_controller import PlayerController
from unittest.mock import MagicMock
from pygame import Color
from game import Game
from domain.players import Player

class DummyGame(Game):
    display_config = DisplayConfig()
    def __init__(self):
        self.players = []
        self.current_player_index = 0
        self.gui = MagicMock()
        self.gui.display_config = DisplayConfig()

def test_update_player_turn_display():
    game = DummyGame()
    player1 = Player("Player 1", (0, 0, 255)) # BLUE
    game.players = [player1]
    game.current_player_index = 0
    
    game.update_player_turn_display()
    
    # Color is carried by the adjacent indicator.
    game.gui.update_turn_label.assert_called_once_with("Turn 1: Player 1")
    # Assert player color indicator called
    game.gui.update_player_color_indicator.assert_called_once_with(Color(0, 0, 255))
    # Assert update_resource_display called
    game.gui.update_resource_display.assert_called_once_with(player1)

def test_update_player_turn_display_missing_color():
    game = DummyGame()
    # Mock player that has no color attribute
    class MockPlayerNoColor:
        def __init__(self):
            self.name = "Mock No Color"
            self.controller = PlayerController.HUMAN
    
    player = MockPlayerNoColor()
    game.players = [player]
    game.current_player_index = 0
    
    game.update_player_turn_display()
    
    # Assert default white color is used
    game.gui.update_turn_label.assert_called_once_with("Turn 1: Mock No Color")

def test_update_player_turn_display_multiplayer():
    game = DummyGame()
    p1 = Player("Federation", (0, 0, 255))
    p2 = Player("Empire", (255, 0, 0))
    game.players = [p1, p2]
    game.turn_number = 3
    
    # Player 1 turn in round 3
    game.current_player_index = 0
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 3: Federation")
    
    # Player 2 turn in round 3
    game.current_player_index = 1
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 3: Empire")

def test_update_player_turn_display_ai_status():
    game = DummyGame()
    ai_player = Player("AI Opponent", (255, 0, 0), controller=PlayerController.OPENAI)
    game.players = [ai_player]
    game.turn_number = 2
    game.ai_coordinator = MagicMock()

    # Case 1: thinking
    game.ai_coordinator.status_message = "thinking…"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (thinking…)")

    # Case 2: revising (legacy plain string)
    game.ai_coordinator.status_message = "revising…"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (revising…)")

    # Case 2b: revising with retry counters (e.g. retry 1/2, 2/2)
    game.ai_coordinator.status_message = "revising... retry 1/2"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (revising... retry 1/2)")

    game.ai_coordinator.status_message = "revising... retry 2/2"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (revising... retry 2/2)")

    # Case 3: issuing
    game.ai_coordinator.status_message = "issuing…"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (issuing…)")

    # Case 4: attention
    game.ai_coordinator.status_message = "attention"
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (attention)")

    # Case 5: default AI status fallback
    game.ai_coordinator.status_message = ""
    game.update_player_turn_display()
    game.gui.update_turn_label.assert_called_with("Turn 2: AI Opponent (AI)")
