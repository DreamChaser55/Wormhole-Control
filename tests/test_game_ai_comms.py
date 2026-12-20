import pytest
from player_controller import PlayerController
import unittest
from geometry import Position
from domain.players import Player
from game_ai.contracts import Command, CommandBatch, TurnPlan
from game_ai.observation import build_observation
from game_ai.commands import CommandGateway
from galaxy import Galaxy, StarSystem


@pytest.mark.usefixtures("game_factory")
class TestGameAIComms(unittest.TestCase):

    def setUp(self):
        self.game = self.make_game()
        self.galaxy = Galaxy()
        sys1 = StarSystem("Sol", Position(0, 0), radius=3)
        self.galaxy.systems["Sol"] = sys1
        self.game.galaxy = self.galaxy

        self.player0 = Player("Player 1", (0, 128, 255), controller=PlayerController.HUMAN)
        self.player1 = Player("Player 2", (255, 0, 0), controller=PlayerController.OPENAI)
        self.player2 = Player("Player 3", (0, 255, 0), controller=PlayerController.OPENAI)
        self.game.players = [self.player0, self.player1, self.player2]
        self.game.current_player_index = 1
        self.game.turn_number = 2


    def test_observation_conversations(self):
        self.player0.team_id = self.player1.team_id

        # Transmissions on Turn 1
        self.game.turn_number = 1
        self.game.send_message(self.player0, self.player1.id, "Hello AI from Turn 1")
        self.game.send_message(self.player1, self.player0.id, "Greetings human commander")
        self.game.send_message(self.player1, self.player2.id, "Message to Player 3")

        # Transmission on Turn 2 (current turn)
        self.game.turn_number = 2
        self.game.send_message(self.player0, self.player1.id, "Message from Turn 2 (current turn)")

        obs = build_observation(self.game, self.player1)
        self.assertIn("conversations", obs)
        conversations = obs["conversations"]
        
        # Player 1 has 2 conversations (with Player 0 and Player 2)
        self.assertEqual(len(conversations), 2)
        
        # Check conversation with Player 0
        p0_conv = next(c for c in conversations if c["partner_id"] == self.player0.id)
        self.assertEqual(p0_conv["partner_name"], "Player 1")
        # Should include Turn 1 messages (both incoming and outgoing), and the current Turn 2 message
        self.assertEqual(len(p0_conv["messages"]), 3)
        self.assertEqual(p0_conv["messages"][2]["text"], "Message from Turn 2 (current turn)")
        self.assertEqual(p0_conv["messages"][0]["text"], "Hello AI from Turn 1")
        self.assertEqual(p0_conv["messages"][0]["sender_id"], self.player0.id)
        self.assertEqual(p0_conv["messages"][1]["text"], "Greetings human commander")
        self.assertEqual(p0_conv["messages"][1]["sender_id"], self.player1.id)

        third_party_observation = build_observation(self.game, self.player2)
        self.assertEqual(
            [conv["partner_id"] for conv in third_party_observation["conversations"]],
            [self.player1.id],
        )

        # Check command_reference includes send_message
        self.assertIn("send_message", obs["command_catalog"]["commands"])


    def test_command_gateway_send_message_execution(self):
        gateway = CommandGateway(self.game)
        cmd = Command(
            type="send_message",
            unit_ids=(),
            target_id=self.player0.id,
            message="We propose open borders and trade.",
        )
        batch = CommandBatch(commands=(cmd,), end_turn=True)

        result = gateway.apply_batch(self.player1, batch)
        self.assertTrue(result.accepted)
        self.assertEqual(result.applied_count, 1)
        self.assertIn("Sent transmission to Player 1: 'We propose open borders and trade.'.", result.receipts[0])

        # Verify message added to conversation
        conv = self.game.get_conversation(self.player1.id, self.player0.id)
        self.assertIsNotNone(conv)
        self.assertEqual(len(conv.messages), 1)
        msg = conv.messages[0]
        self.assertEqual(msg.sender_id, self.player1.id)
        self.assertEqual(msg.recipient_id, self.player0.id)
        self.assertEqual(msg.text, "We propose open borders and trade.")

    def test_builtin_pending_question_filter_keeps_warnings_and_material_updates(self):
        from game_ai.diplomacy import DialogueReview
        from game_ai.memory import AgentMemory

        partner = self.player0.id
        self.game.send_message(self.player1, partner, "Can you confirm your intentions?")
        memory = AgentMemory()
        obs = build_observation(self.game, self.player1)
        review = DialogueReview(obs, memory)
        cmd = Command(type="send_message", target_id=partner, message="Please clarify your plans.")
        gateway = CommandGateway(self.game, review.review)
        result = gateway.apply_batch(self.player1, CommandBatch(commands=(cmd,)))
        assert result.accepted and result.applied_count == 0
        assert review.receipts and len(self.game.get_conversation(partner, self.player1.id).messages) == 1
        assert review.review(partner, "Please withdraw. Let us know your intentions.") == "Please withdraw."
        assert review.review(self.player2.id, cmd.message) == cmd.message
        obs["units"].append({"id": 38, "relation": "enemy", "owner_id": partner, "components": ["Weapons"]})
        changed = DialogueReview(obs, AgentMemory.from_dict(memory.to_dict()))
        assert changed.review(partner, cmd.message) == cmd.message
        self.game.send_message(self.player0, self.player1.id, "We're withdrawing.")
        replied = DialogueReview(build_observation(self.game, self.player1), memory)
        assert not memory.pending_questions
        assert replied.review(partner, cmd.message) == cmd.message

    def test_command_gateway_send_message_validation(self):
        gateway = CommandGateway(self.game)

        # Missing target_id
        cmd_no_target = Command(type="send_message", target_id=None, message="Hello")
        res1 = gateway.apply_batch(self.player1, CommandBatch(commands=(cmd_no_target,)))
        self.assertFalse(res1.accepted)
        self.assertEqual(res1.errors[0].code, "invalid_command_contract")

        # Invalid target_id (non-existent)
        cmd_invalid_target = Command(type="send_message", target_id=999, message="Hello")
        res2 = gateway.apply_batch(self.player1, CommandBatch(commands=(cmd_invalid_target,)))
        self.assertFalse(res2.accepted)
        self.assertEqual(res2.errors[0].code, "invalid_recipient")

        # Self target_id
        cmd_self_target = Command(type="send_message", target_id=self.player1.id, message="Hello")
        res3 = gateway.apply_batch(self.player1, CommandBatch(commands=(cmd_self_target,)))
        self.assertFalse(res3.accepted)
        self.assertEqual(res3.errors[0].code, "invalid_recipient")

        # Empty message
        cmd_empty_msg = Command(type="send_message", target_id=self.player0.id, message="")
        res4 = gateway.apply_batch(self.player1, CommandBatch(commands=(cmd_empty_msg,)))
        self.assertFalse(res4.accepted)
        self.assertEqual(res4.errors[0].code, "invalid_command_contract")


class TestCommsContracts(unittest.TestCase):
    def test_command_contract_and_schema(self):
        raw_command = {
            "type": "send_message",
            "unit_ids": [],
            "target_id": 1,
            "system_name": None,
            "hex_coord": None,
            "position": None,
            "template_name": None,
            "amount": None,
            "stance": None,
            "queue": False,
            "ability": None,
            "minefield_type": None,
            "target_component": None,
            "message": "Alliance proposal.",
        }
        cmd = Command.from_dict(raw_command)
        self.assertEqual(cmd.type, "send_message")
        self.assertEqual(cmd.target_id, 1)
        self.assertEqual(cmd.message, "Alliance proposal.")
        self.assertEqual(cmd.unit_ids, ())

        cmd_dict = cmd.to_dict()
        self.assertEqual(cmd_dict["message"], "Alliance proposal.")
        self.assertEqual(cmd_dict["unit_ids"], [])

        # Test turn plan contract
        raw_plan = {
            "plan": ["Transmit diplomatic proposal to Player 1"],
            "commands": [raw_command],
            "memory_patch": {
                "strategy": "Form alliance",
                "objectives": [],
                "commitments": [],
                "beliefs": [],
                "lessons": [],
                "important_events": None,                "misc": [],
            },
            "end_turn": True,
        }
        plan = TurnPlan.from_dict(raw_plan)
        self.assertEqual(len(plan.batch.commands), 1)
        self.assertEqual(plan.batch.commands[0].message, "Alliance proposal.")


def test_agreement_fields_survive_rewrites_and_expire_after_inclusive_turn():
    from game_ai.diplomacy import DialogueReview
    from game_ai.memory import AgentMemory
    from game_ai.contracts import ContractError
    from tests.support.ai import EMPTY_PATCH

    terms = dict(partner_id=0, subject="truce", action="agree", through_turn=35,
                 scope="No armed patrols in each other's systems", exclusions="Unarmed scouts")
    plan = TurnPlan((), CommandBatch(), dict(EMPTY_PATCH, agreement_changes=[terms]))
    assert TurnPlan.from_dict(plan.to_dict(), strict=True) == plan
    for bad in [dict(terms, through_turn=True), dict(terms, action="proposal"), dict(terms, exclusions=1)]:
        with pytest.raises(ContractError):
            TurnPlan.from_dict(dict(plan.to_dict(), memory_patch={"agreement_changes": [bad]}))

    obs = dict(active_player={"id": 1}, turn_number=2, conversations=[
        dict(partner_id=0, messages=[dict(sender_id=0, turn_sent=2, text="Truce through R35?")])])
    memory = AgentMemory()
    review = DialogueReview(obs, memory)
    review.commit(memory, [terms])
    assert not memory.agreements
    review.review(0, "Agreed.")
    review.commit(memory, [terms])
    assert memory.agreements[0]["participants"] == [1, 0]
    memory = AgentMemory.from_dict(memory.to_dict())
    memory.apply_patch({"important_events": ["Truce"], "commitments": []}, turn=30)
    review = DialogueReview(dict(obs, turn_number=30), memory)
    review.review(0, "Still observing truce.")
    review.commit(memory, [dict(terms, scope="All ships", exclusions="")])
    DialogueReview(dict(obs, turn_number=35), memory)
    assert memory.agreements[0]["exclusions"] == "Unarmed scouts"
    DialogueReview(dict(obs, turn_number=36), memory)
    assert not memory.agreements
