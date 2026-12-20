from domain.players import Player
from display_config import DisplayConfig


from player_controller import PlayerController
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from game_ai.adapters.base import (
    PlanningRequest,
    RepairContext,
    RepairIssue,
)
from game_ai.contracts import Command, CommandBatch, ContractError, TurnPlan
from game_ai.memory import AgentMemory, write_memory_sidecar
from game_ai.runtime import (
    DEFAULT_REASONING_EFFORT,
    DEFAULT_REPAIR_RETRIES,
    LUNA_MODEL,
    MAX_REPAIR_RETRIES,
    MIN_REPAIR_RETRIES,
    SUPPORTED_REASONING_EFFORTS,
    get_runtime_config,
    normalize_repair_retries,
)
from tests.support.ai import EMPTY_PATCH


class TestRuntimeConfiguration(unittest.TestCase):
    def test_supported_efforts_share_the_luna_runtime_envelope(self):
        for effort in SUPPORTED_REASONING_EFFORTS:
            runtime_config = get_runtime_config(effort)
            self.assertEqual(runtime_config.model, LUNA_MODEL)
            self.assertEqual(runtime_config.reasoning_effort, effort)
            self.assertEqual(runtime_config.max_output_tokens, 7000)
            self.assertEqual(runtime_config.timeout_seconds, 120.0)
            self.assertEqual(runtime_config.max_commands, 40)

    def test_missing_and_invalid_efforts_default_to_medium(self):
        for effort in (None, "", "unsupported"):
            self.assertEqual(
                get_runtime_config(effort).reasoning_effort,
                DEFAULT_REASONING_EFFORT,
            )

    def test_repair_retries_are_normalized_and_bounded(self):
        self.assertEqual(normalize_repair_retries(None), DEFAULT_REPAIR_RETRIES)
        self.assertEqual(normalize_repair_retries("invalid"), DEFAULT_REPAIR_RETRIES)
        self.assertEqual(normalize_repair_retries(True), DEFAULT_REPAIR_RETRIES)
        self.assertEqual(normalize_repair_retries(-10), MIN_REPAIR_RETRIES)
        self.assertEqual(normalize_repair_retries(99), MAX_REPAIR_RETRIES)
        self.assertEqual(normalize_repair_retries("4"), 4)


class TestContracts(unittest.TestCase):
    def test_turn_plan_round_trip_and_command_limit(self):
        raw = {
            "plan": ["Move the scout."],
            "commands": [
                {
                    "type": "move",
                    "unit_ids": [3],
                    "system_name": "Sol",
                    "hex_coord": [0, 1],
                    "position": [10, 20],
                }
            ],
            "memory_patch": EMPTY_PATCH,
            "end_turn": True,
        }
        plan = TurnPlan.from_dict(raw)
        self.assertEqual(plan.batch.commands[0].hex_coord, (0, 1))
        self.assertTrue(plan.batch.end_turn)
        with self.assertRaises(ContractError):
            TurnPlan.from_dict({**raw, "commands": raw["commands"] * 2}, max_commands=1)

    def test_unknown_command_is_rejected(self):
        with self.assertRaises(ContractError):
            Command.from_dict({"type": "teleport", "unit_ids": [1]})

    def test_defend_and_precision_attack_contracts_roundtrip(self):
        raw = {
            "plan": ["Defend post and snipe engines."],
            "commands": [
                {
                    "type": "attack",
                    "unit_ids": [1],
                    "target_id": 2,
                    "target_component": "Engines",
                },
                {
                    "type": "defend",
                    "unit_ids": [1],
                    "system_name": "Sol",
                    "hex_coord": [0, 0],
                    "position": [100.0, 200.0],
                },
            ],
            "memory_patch": EMPTY_PATCH,
            "end_turn": True,
        }
        plan = TurnPlan.from_dict(raw)
        self.assertEqual(plan.batch.commands[0].target_component, "Engines")
        self.assertEqual(plan.batch.commands[1].type, "defend")
        self.assertEqual(plan.batch.commands[1].position, (100.0, 200.0))
        serialized = plan.to_dict()
        self.assertEqual(serialized["commands"][0]["target_component"], "Engines")
        self.assertEqual(serialized["commands"][1]["type"], "defend")

    def test_planning_request_serializes_repair_context_separately(self):
        plan = TurnPlan((), CommandBatch((), True), EMPTY_PATCH)
        request = PlanningRequest(
            "campaign",
            "agent",
            "AI",
            1,
            {"schema_version": 2},
            {},
            RepairContext(plan, (RepairIssue(0, "invalid", "Fix command 0."),)),
        )
        payload = request.to_dict()
        self.assertEqual(payload["observation"], {"schema_version": 2})
        self.assertEqual(payload["repair_context"]["rejected_plan"], plan.to_dict())
        self.assertEqual(
            payload["repair_context"]["validation_errors"][0]["command_index"],
            0,
        )

    def test_system_instructions_include_strategic_and_tactical_guidance(self):
        from game_ai.prompts import SYSTEM_INSTRUCTIONS

        for phrase in (
            "Orbital Bastions",
            "support.orbital_defense_component",
            "orbital_defense_radius",
            "orbital_defense_attack_bonus",
            "orbital_defense_defense_bonus",
            "combined-arms fleets",
            "standard warships",
            "anti-strikecraft escorts",
            "recon/sensor units",
            "strikecraft carriers",
            "long-range attack units",
            "ability/buff support units",
            "minelayers",
            "mobile repair and antimatter resupply units",
            "other special-purpose ships",
            "chokepoints",
            "wormhole sectors",
            "Preferentially fortify sectors, wormholes, and colonies where enemies\nhave been sighted or have approached",
            "historical enemy sightings, radar presences, and approach/entry locations",
            "active enemy sighting and approach locations",
            "possible enemy arrival sectors",
            "long-range sensor units",
            "Exploit multiple available metal asteroids and crystal comets concurrently",
            "parallel continuous_mine orders",
            'relation="ally" and defeated=false',
            "player_commands.options.send_message.target_ids",
            "Propose joint plans",
            "Ask for help early",
            "Offer help proactively",
            "construct automatically approaches out-of-range build coordinates",
            "prioritize immediate\nmobilization",
            "Avoid building only light escorts",
            "Build Antimatter Harvesters early",
            "active_player.home_system_name",
            "at least 6 active harvesters at 0.3× and at least 3 at 1.0×",
            "Above 1.0×, 2 can suffice",
            "Build Antimatter Transporters",
            "Antimatter Storage Stations",
            "stays fuel-stalled for more than\n3 turns",
            "Do not record turn-by-turn repeats",
        ):
            self.assertIn(phrase, SYSTEM_INSTRUCTIONS)


class TestMemory(unittest.TestCase):
    def test_memory_is_bounded_and_sidecar_is_derived(self):
        memory = AgentMemory()
        memory.apply_patch(
            {
                "strategy": "Expand",
                "objectives": [f"Objective {index}" for index in range(20)],
                "misc": [f"Misc Note {index}" for index in range(20)],
            },
            turn=4,
        )
        memory.add_receipt("Scout moved.", turn=4)
        self.assertEqual(len(memory.objectives), 12)
        self.assertEqual(len(memory.misc), 16)
        with tempfile.TemporaryDirectory() as directory:
            path = write_memory_sidecar(
                Path(directory),
                campaign_id="campaign",
                agent_id="agent",
                player_name="AI",
                memory=memory,
            )
            text = path.read_text(encoding="utf-8")
            self.assertIn("# AI — Agent Memory", text)
            self.assertIn("## Misc\n\n- Misc Note 0", text)
            self.assertIn("- Turn 4:\n  - Scout moved.", text)

    def test_confirmed_loss_reconciles_combat_commitments_and_preserves_other_work(self):
        memory = AgentMemory(commitments=[
            'Flak Escort 50: continue attacking Long Range Bomber Wing 45 (6 HP); Flak Escort 53: continue attacking Escort Carrier 42.',
            'Patrol Escort 36: attack [target:45].',
            'Escort 54: attack [target:51].',
            'Harvester 33: deliver fuel to Constructor 31.',
        ], important_events=['Turn 92: Confirmed enemy strikecraft at the gateway.'])
        summary = {'entries': [{'category': 'enemy_losses', 'detail': 'Destroyed', 'subject_id': 45,
                                'name': 'Long Range Bomber Wing 45', 'turn': 99, 'system_name': 'Procyon',
                                'hex_coord': [2, -3]}]}
        memory.reconcile_combat_losses(summary)
        memory.reconcile_combat_losses(summary)
        self.assertEqual(memory.commitments, [
            'Flak Escort 53: continue attacking Escort Carrier 42.', 'Escort 54: attack [target:51].',
            'Harvester 33: deliver fuel to Constructor 31.',
        ])
        self.assertEqual(memory.important_events, [
            'Turn 99: Long Range Bomber Wing 45 (id:45) destroyed in Procyon [2, -3].',
            'Turn 92: Confirmed enemy strikecraft at the gateway.',
        ])

    def test_confirmed_combat_identity_survives_replacement_and_reload(self):
        memory = AgentMemory(commitments=["Escort 52: continue intercepting Artillery Frigate 47."])
        memory.reconcile_combat_losses({}, units=[{"id": 52, "relation": "self",
            "current_order": {"type": "attack", "target_id": 47}}])
        self.assertIn("[target:47]", memory.commitments[0])
        memory.commitments = ["Escort 52: continue interception of Artillery Frigate 47."]
        memory.reconcile_combat_losses({}, units=[{"id": 47, "relation": "enemy", "name": "Artillery Frigate"}])
        self.assertIn("[target:47]", memory.commitments[0])
        loss = dict(category="enemy_losses", detail="Destroyed", subject_id=47, name="Artillery Frigate",
                    turn=117, system_name="Betelgeuse", hex_coord=[3, -1])
        memory.reconcile_combat_losses({"entries": [loss]})
        self.assertEqual(memory.commitments, [])
        memory = AgentMemory.from_dict(memory.to_dict())
        memory.apply_patch({"important_events": ["Turn 120: enemy Artillery Frigate 47 destroyed.",
            "Turn 117: Artillery Frigate (id:47) destroyed.", "Turn 77: Frigate 47 appeared.",
            "Turn 120: Bomber Wing 45 destroyed."]}, turn=120)
        memory.reconcile_combat_losses({"entries": [dict(loss, turn=120, name="Bomber Wing", subject_id=45),
                                                    dict(loss, turn=120)]})
        self.assertEqual(len(memory.important_events), 3)
        self.assertTrue(memory.important_events[1].startswith("Turn 117: Artillery Frigate (id:47) destroyed"))
        attack = dict(loss, category="combat", detail="Attacked by Patrol Escort", subject_id=32,
                      name="Colonizer", turn=144, hex_coord=[2, -1])
        memory.reconcile_combat_losses({"entries": [attack]}, systems=[{"name": "Betelgeuse",
            "celestial_bodies": [{"name": "Moon 23", "hex_coord": [2, -1]}]}])
        memory.apply_patch({"important_events": ["Turn 149: previously attacked Moon 23 (Turn 144)."]}, turn=149)
        self.assertIn("Turn 144: Colonizer (id:32) attacked in Betelgeuse [2, -1] near Moon 23.",
                      memory.important_events)
        memory.apply_patch({"important_events": []}, turn=150)
        self.assertEqual(len(memory.important_events), 2)
        memory.reconcile_combat_losses({"entries": [dict(loss, turn=i, subject_id=i) for i in range(151, 175)]})
        self.assertEqual(len(memory.important_events), 16)
        self.assertEqual(memory.combat_events[0].turn, 174)

    def test_memory_misc_field_roundtrip_and_defaults(self):
        memory = AgentMemory()
        self.assertEqual(memory.misc, [])
        markdown = memory.to_markdown(
            player_name="AI", campaign_id="camp", agent_id="ag"
        )
        self.assertIn("## Misc\n\n- None recorded.", markdown)

        memory.apply_patch({"misc": ["Important reminder.", "Enemy spotted."],
                            "important_events": ["Round 1: Home colony captured."]}, turn=2)
        self.assertEqual(memory.misc, ["Important reminder.", "Enemy spotted."])
        serialized = memory.to_dict()
        assert AgentMemory.from_dict(serialized).important_events == ["Round 1: Home colony captured."]
        assert AgentMemory.from_dict({}).important_events == []
        assert "Important events in previous turns" in memory.to_markdown(
            player_name="One", campaign_id="test", agent_id="agent",
        )
        self.assertEqual(serialized["misc"], ["Important reminder.", "Enemy spotted."])

        restored = AgentMemory.from_dict(serialized)
        self.assertEqual(restored.misc, ["Important reminder.", "Enemy spotted."])

    def test_receipts_markdown_formatting_multiline(self):
        memory = AgentMemory()
        memory.add_receipts(("Move Scout.", "Colonize Planet 1.", "Sent transmission: 'Stay back; we are scouting.'."), turn=1)
        memory.add_receipt("No commands issued.", turn=2)
        memory.add_receipts(("Attack Enemy A.", "Defend Base."), turn=3)
        memory = AgentMemory.from_dict(memory.to_dict())

        markdown = memory.to_markdown(
            player_name="Player 2",
            campaign_id="test-campaign",
            agent_id="test-agent",
        )

        expected_receipts_block = (
            "## Recent receipts\n\n"
            "- Turn 1:\n"
            "  - Move Scout.\n"
            "  - Colonize Planet 1.\n"
            "  - Sent transmission: 'Stay back; we are scouting.'.\n"
            "- Turn 2:\n"
            "  - No commands issued.\n"
            "- Turn 3:\n"
            "  - Attack Enemy A.\n"
            "  - Defend Base."
        )
        self.assertIn(expected_receipts_block, markdown)

    def test_receipts_markdown_empty_and_fallback(self):
        memory = AgentMemory()
        markdown = memory.to_markdown(
            player_name="Player 2",
            campaign_id="test-campaign",
            agent_id="test-agent",
        )
        self.assertIn("## Recent receipts\n\n- None recorded.", markdown)

        memory.receipts = ["Direct Action 1; Direct Action 2"]
        markdown_custom = memory.to_markdown(
            player_name="Player 2",
            campaign_id="test-campaign",
            agent_id="test-agent",
        )
        self.assertIn("## Recent receipts\n\n- Direct Action 1; Direct Action 2", markdown_custom)

    def test_receipts_individual_turns_retained_in_full(self):
        memory = AgentMemory()
        # Build a turn receipt with 20 commands that significantly exceeds the old 600-char limit
        actions = [f"Attack Player 2 Ship {idx} with Player 1 Destroyer {idx}." for idx in range(20)]
        long_receipt = "; ".join(actions)
        self.assertGreater(len(long_receipt), 800)

        memory.add_receipts(actions, turn=16)
        self.assertEqual(memory.receipts, [f"Turn 16: {action}" for action in actions])

        markdown = memory.to_markdown(
            player_name="Player 1",
            campaign_id="camp",
            agent_id="ag",
        )
        for act in actions:
            self.assertIn(f"  - {act}", markdown)

    def test_receipts_total_size_bounded_evicts_oldest_turns_entirely(self):
        memory = AgentMemory()
        # Create 10 turns of 1,500 characters each (15,000 characters total)
        for turn in range(1, 11):
            body = f"Action for turn {turn}: " + ("x" * 1400)
            memory.add_receipt(body, turn=turn)

        total_chars = sum(len(r) for r in memory.receipts)
        self.assertLessEqual(total_chars, 10_000)
        # Verify older turns were removed completely in FIFO order
        first_turn_str = memory.receipts[0]
        self.assertTrue(first_turn_str.startswith("Turn "))
        # The latest turns must be preserved in full
        self.assertTrue(memory.receipts[-1].startswith("Turn 10: Action for turn 10: "))
        self.assertEqual(len(memory.receipts[-1]), len("Turn 10: ") + len("Action for turn 10: " + ("x" * 1400)))
        # Turn 1 and Turn 2 should have been evicted entirely
        surviving_turns = [r.split(":")[0] for r in memory.receipts]
        self.assertNotIn("Turn 1", surviving_turns)
        self.assertNotIn("Turn 2", surviving_turns)

    def test_receipts_from_dict_total_bounding(self):
        # Deserializing raw receipts exceeding 10k chars should evict oldest turns entirely
        raw_receipts = [
            f"Turn {turn}: " + ("y" * 2000)
            for turn in range(1, 8)  # 7 * ~2008 chars = ~14,056 chars
        ]
        memory = AgentMemory.from_dict({"receipts": raw_receipts})
        total_chars = sum(len(r) for r in memory.receipts)
        self.assertLessEqual(total_chars, 10_000)
        self.assertNotIn("Turn 1: ", memory.receipts[0])
        self.assertTrue(memory.receipts[-1].startswith("Turn 7: "))
        self.assertEqual(len(memory.receipts[-1]), len(raw_receipts[-1]))

    def test_player_identity_reasoning_and_memory_survive_save_round_trip(self):

        from domain.players import Player
        from save_manager import deserialize_player, serialize_player

        player = Player(
            "Luna High",
            (12, 34, 56),
            controller=PlayerController.OPENAI,
            persistent_id="player-stable",
            agent_id="agent-stable",
            ai_reasoning_effort="high",
            ai_repair_retries=4,
            ai_memory={"strategy": "Hold Sol."},
        )
        restored = deserialize_player(serialize_player(player))
        self.assertEqual(restored.persistent_id, "player-stable")
        self.assertEqual(restored.agent_id, "agent-stable")
        self.assertEqual(restored.ai_reasoning_effort, "high")
        self.assertEqual(restored.ai_repair_retries, 4)
        self.assertEqual(restored.ai_memory["strategy"], "Hold Sol.")
        serialized = serialize_player(player)
        self.assertEqual(serialized["ai_reasoning_effort"], "high")
        self.assertEqual(serialized["ai_repair_retries"], 4)
        self.assertNotIn("ai_profile", serialized)

    def test_colonizer_jump_fuel_failure_surfaces_warning_in_command_options(self):
        from constants import HullSize, PlanetType
        from domain.celestials import Planet
        from game_ai.rules import command_guidance
        from tests.support.campaigns import campaign, ship
        from unit_components.antimatter import AntimatterStorage
        from unit_components.colony import ColonyComponent
        from unit_components.movement import Engines, Hyperdrive
        from unit_components.enums import HyperdriveType
        game = campaign()
        owner = game.players[0]
        home = Planet((0, 0), 'Sol', planet_type=PlanetType.TERRAN)
        home.owner = owner
        home.population = 50.0
        home.population_capacity = 100
        target = Planet((1, 0), 'Sol', planet_type=PlanetType.TERRAN)
        game.galaxy.systems['Sol'].add_celestial_body(home)
        game.galaxy.systems['Sol'].add_celestial_body(target)
        colonizer = ship(game, 'Colonizer', hull=HullSize.MEDIUM)
        colonizer.add_component(Engines(colonizer, speed=175))
        colonizer.add_component(Hyperdrive(colonizer, drive_type=HyperdriveType.ADVANCED, jump_range=5))
        colonizer.add_component(AntimatterStorage(colonizer, max_capacity=150))
        colonizer.antimatter_component.current_amount = 5.75
        colonizer.add_component(ColonyComponent(colonizer))
        owner.order_history.append({
            'event_id': 1, 'turn': 1, 'player_id': owner.id, 'unit_id': colonizer.id,
            'order_id': 'abc', 'type': 'colonize', 'outcome': 'failed',
            'reason': 'insufficient_antimatter',
            'jump_fuel_failure': {'required_antimatter': 10.0, 'available_antimatter': 5.75, 'shortfall_antimatter': 4.25},
        })
        _, options, _ = command_guidance(game, owner, colonizer, exact_bodies=[home, target], visible_units=[colonizer])
        self.assertIn('fuel_warning', options['colonize'])
        self.assertIn('fuel_warning', options['load_colonists'])
        self.assertIn('5.75', options['colonize']['fuel_warning'])
        self.assertIn('10', options['colonize']['fuel_warning'])
        # Refueling clears the warning automatically.
        colonizer.antimatter_component.current_amount = 15.0
        _, options_after, _ = command_guidance(game, owner, colonizer, exact_bodies=[home, target], visible_units=[colonizer])
        self.assertNotIn('fuel_warning', options_after['colonize'])
        self.assertNotIn('fuel_warning', options_after['load_colonists'])

    def test_self_centered_combat_abilities_expose_local_tactical_readiness_without_leaking_hidden(self):
        from constants import HullSize
        from game_ai.rules import ability_states
        from geometry import Position
        from tests.support.campaigns import campaign, ship
        from unit_components.abilities import AbilityComponent
        from unit_components.defenses import Defenses
        from unit_components.enums import AbilityType, TurretType
        from unit_components.repair import RepairComponent
        from unit_components.weapons import Weapons, Turret
        game = campaign()
        caster = ship(game, 'Flak Escort', hull=HullSize.MEDIUM, sector=(0, 0))
        caster.position = Position(0, 0)
        weapons = Weapons(caster)
        weapons.turrets.append(Turret(turret_type=TurretType.MASS_DRIVER, damage=5, range=400, cooldown=2, parent_unit=caster))
        caster.add_component(weapons)
        caster.add_component(Defenses(caster, armor=5))
        caster.add_component(RepairComponent(caster, repair_rate=10, repair_range=200))
        caster.add_component(AbilityComponent(caster, [
            AbilityType.FLAK_BARRAGE, AbilityType.ADAPTIVE_FORCEFIELD, AbilityType.REPAIR_CLOUD,
        ]))
        caster.sensors_component.short_range_radius = 600.0

        # Empty sector: zero counts and wait notes.
        by_name = {s['ability']: s for s in ability_states(caster)}
        self.assertEqual(by_name['flak_barrage']['enemies_in_ability_radius'], 0)
        self.assertIn('No visible enemy wings in this sector', by_name['flak_barrage']['tactical_readiness_note'])
        self.assertEqual(by_name['adaptive_forcefield']['enemies_in_sector'], 0)
        self.assertEqual(by_name['repair_cloud']['damaged_allies_in_ability_radius'], 0)

        # Hidden enemy wing out of short-range sensor radius must not leak.
        hidden_wing = ship(game, 'Hidden Wing', owner=1, hull=HullSize.STRIKECRAFT_WING, sector=(0, 0))
        hidden_wing.position = Position(2000, 0)
        by_name = {s['ability']: s for s in ability_states(caster)}
        self.assertEqual(by_name['flak_barrage']['enemies_in_sector'], 0)
        self.assertEqual(by_name['adaptive_forcefield']['enemies_in_sector'], 0)

        # Visible enemy wing within 500 units and damaged ally within 350 units surface immediately.
        hidden_wing.position = Position(300, 0)
        ally = ship(game, 'Damaged Ally', owner=0, hull=HullSize.SMALL, sector=(0, 0))
        ally.position = Position(200, 0)
        ally.current_hit_points = 10
        by_name = {s['ability']: s for s in ability_states(caster)}
        self.assertEqual(by_name['flak_barrage']['enemies_in_ability_radius'], 1)
        self.assertEqual(by_name['adaptive_forcefield']['enemies_in_sector'], 1)
        self.assertEqual(by_name['repair_cloud']['damaged_allies_in_ability_radius'], 1)

    def test_player_deserialization_preserves_only_canonical_reasoning_effort(self):

        from save_manager import deserialize_player, serialize_player

        for raw_effort in ("low", "medium", "high"):
            data = serialize_player(Player("AI Player", (1, 2, 3), controller=PlayerController.OPENAI))
            data["ai_reasoning_effort"] = raw_effort
            restored = deserialize_player(data)
            self.assertEqual(restored.ai_reasoning_effort, raw_effort)
        for raw_effort in ("LOW", "HIGH", "fast", "balanced", "strategic", "unknown", "max", None):
            data = serialize_player(Player("AI", (1, 2, 3)))
            data["ai_reasoning_effort"] = raw_effort
            with self.assertRaisesRegex(ValueError, "ai_reasoning_effort"):
                deserialize_player(data)

    def test_new_save_schema_rejects_missing_controller_and_invalid_repair_retries(self):

        from save_manager import deserialize_player, serialize_player

        data = serialize_player(Player("AI", (1, 2, 3)))
        del data['controller']
        with self.assertRaisesRegex(ValueError, 'controller'):
            deserialize_player(data)
        for retries in (0, 100, "bad", False):
            data = serialize_player(Player("AI", (1, 2, 3)))
            data['ai_repair_retries'] = retries
            with self.assertRaisesRegex(ValueError, 'ai_repair_retries'):
                deserialize_player(data)

    def test_game_state_uses_save_version_4(self):

        from save_manager import serialize_game_state

        game = SimpleNamespace(
            players=[],
            galaxy=None,
            turn_number=1,
            current_player_index=0,
            view_mode="galaxy",
            current_system_name=None,
            current_sector_coord=None,
            campaign_id="campaign",
        )
        game.display_config = DisplayConfig()
        self.assertEqual(serialize_game_state(game)["version"], "4.23")
