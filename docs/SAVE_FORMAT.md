# Campaign persistence

See the [current formats and protocols](DEVELOPMENT.md#current-formats-and-protocols) for the supported save
version and independent component schemas. New saves preserve the installed component
inventory and its configuration and runtime state. Loading does not reconstruct
current-format units from templates, so refits, removed components, empty weapon
bays, and changes to template files cannot silently change an existing ship.

Only the current save version is supported. Unversioned, older, unknown and future saves
are rejected with the expected version before hydration. Alpha schema changes
require a new campaign; no migrations or automatic conversions are provided.
Rejected files are never modified.

## Testing campaign catalogue

Loading any save uses the normal construction catalogue plus custom designs, even when the saved campaign started with the Testing profile. Existing Testing ships retain their saved components. The original spawn profile is retained only in initial setup metadata and does not reactivate the Testing catalogue on load.

After order restoration on the isolated load candidate, active Testing-only construction is cancelled without promoting queued work. Recorded charges are refunded once to the original payer; orphaned jobs without recorded charges are rejected during validation. A load warning reports each cancellation. Queued Testing-only construction remains queued and fails through normal unavailable-template handling when attempted. Failed loads preserve the running campaign, its resource balances, and its active catalogue.

## Initial setup metadata

`game_state.setup_metadata` is required and nullable. New campaigns store an object
with validated initial `settings` (including optional seed, profile and player
configuration) and boolean `pregenerated_map_used`. Test/embedded campaigns without
a setup record serialize null. The loader validates and preserves the metadata
without regenerating maps, respawning fleets or replaying randomness. Seeded setup
preserves the caller's global RNG state even if preparation fails. Identity strings
remain freshly generated; a preview map is not reconstructed from its seed alone.

## Design validation

Campaign saves preserve installed equipment, HP, speed, field radii, component
hull costs and subsystem HP. Unit hull capacity follows current hull rules.
Changing catalogue balance does not rebuild saved ships from templates.

Custom design libraries must pass current equipment and field validation before
loading. Duplicate JSON keys, unknown fields, old field aliases and invalid designs
reject the entire library. A rejected load preserves the disk and registered
designs and blocks writes until a successful reload. Errors identify the template
and field to repair. Editing uses the same equipment rules; opening a design does
not repair it. See [design validation](REFERENCE.md#external-design-validation).

## Component and ability schemas

The current Strikecraft Wing schema persists `turns_outside` (an integer in 0–80),
`last_endurance_round`, and the existing `recovery_ready_round` launch deadline.
Docked wings require zero outside turns; the processed round cannot be in the future.
The registered `RETURN_FOR_SERVICE` root preserves its carrier reference and approach
subtree. It is only valid as the current order of a deployed wing at the endurance
limit. Loading rebinds navigation without ticking endurance, docking, expiring wings,
or replaying briefing events. Orphans retain their elapsed endurance. Earlier save formats are unsupported;
start a new campaign.

Saves include carrier participant IDs and deadlines, Attack Run and Emergency
Recovery phases, recovery launch locks and Flak phase markers. Commander roots
restore before carrier effects reconcile. Loading never replays activation costs,
salvos, docking or Flak damage. Antimatter Storage uses component schema 2 and
stores capacity and current fuel; passive regeneration is not part of the model.

The current Strikecraft Bay schema stores exactly `max_slots` ordered slot records,
each containing nullable `production_template_name`, `turret_type_override`,
`defense_type_override`, and occupant `wing_id`. Slots start unselected; null designs
require null overrides. Non-null designs must be built-in wings with valid overrides.
Slot indices stay stable when wings launch, return, transfer or disappear.

The bay stores nullable `construction_slot_index`, construction/replenishment
progress, the replenishing-wing reference, the independent `production_enabled`
toggle, and docked child units. Slot wing IDs reference the existing ownership graph;
launched wings remain sector-owned. Active construction reserves an empty selected
slot and excludes concurrent replenishment. Idle construction requires zero progress.

Loading validates exact slot count, unique assignments, valid wing references,
matching carrier associations and consistent paid-work progress. Invalid state
rejects the load transactionally. Loading never replays payment, assembly or repair,
and installed wings retain their actual equipment. Previous bay-wide fields and
save versions are unsupported; there is no migration.

Every registered component owns its persistence through `UnitComponent.to_state()`
and `restore_state()`. Each component declares its configuration, runtime fields,
object references, and owned children. Specialized codecs handle turrets,
abilities, and Commander orders. A component entry has this envelope:

```json
{
  "type": "Engines",
  "schema_version": 1,
  "hull_cost": 2.5,
  "current_hit_points": 3,
  "max_hit_points": 25,
  "configuration": {"speed": 50.0},
  "runtime": {}
}
```

Hit points (`current_hit_points`, `max_hit_points`), unit `experience_points`, and
deployable `hit_points` are finite non-negative **real numbers** and may be fractional.
Saves written before fractional combat stored whole numbers; they remain valid and load
unchanged. Hull `max_hit_points` must be positive and `current_hit_points` may not exceed it.
Cooldowns, round deadlines and counts stay integers.

Enums, positions, tuples, and sets use explicit JSON tags in `state_codec.py`.
Component names come from a registry; save data cannot import arbitrary classes.
Unknown types, unsupported schema versions, missing component fields, invalid
types, and non-finite or out-of-range numbers fail validation.

Weapons save the complete turret inventory, turret statistics, variants,
and current cooldowns, and restore them verbatim.
Each ability has its own type and schema version, a saved definition, and separate
runtime state: active flag, cooldown, remaining duration, target ID/position, and
spawned-unit IDs. Restoration never calls ability activation.

Ability schema **2** adds `activation_mode` (`cast` or `toggle`) and
`ongoing_antimatter` to each definition. Loading validates these against the
registered ability; upkeep must also be finite and non-negative. Environmental
resistances persist their active flag with zero timers and no targets or
deployments. Active toggles survive loading when eligible, without payment or
activation replay. Ineligible toggles reconcile to disabled. No previous-save
migration is provided.

Tactical activation checks the current shared equipment requirements in
`tactical_balance.py`. Nebula Catalyst therefore requires operational Sensors and
Antimatter Storage even when a saved definition retains the historical Harvester
prerequisite. Loading preserves installed components, saved definitions and runtime
state.

Commander stores its stance in `configuration` and explicit `current_order` and
`orders_queue` in `runtime`. Public order UUIDs, descendants, charges/refunds, and
bounded outcome history remain persistent.
Completed colonist-load events can include numeric `loading_outcome` facts
(`requested_amount`, `loaded_amount`, `retained_population`). These are execution
snapshots, with no source references or subsequent live population updates.
Failed jump payments may retain `jump_fuel_failure` containing required, available
and shortfall antimatter at execution. Older history entries omit this field.
Briefing state includes bounded private `fuel_waits` by owned unit ID, retaining
the last movement fuel/storage problem across windows and loading. Only a changed
problem or recovery records another event; observations do not advance this state.
Loading preserves the current/queued split, including an empty current slot.
Active orders rebind their actuators without executing startup again.
Transient stance engagement trees and their
actuators are reacquired through normal play.

After all equipment is restored, an unarmed unit's saved stance is normalized to
Do Nothing without changing its explicit orders. This includes empty Weapons
components and recursively docked units. Installed turrets preserve an armed
unit's saved stance even when Weapons HP is zero, regardless of component load
order. Reconciliation does not acquire targets, advance orders, spend resources
or replay gameplay outcomes. Commander stores three-resource order payment state;
its current schema is listed in the generated format table.

Order UUIDs and payment state are required, including on recursively stored units.
Payment state contains `charged_credits`, `charged_metal`, `charged_crystal` and
`charged_player_id`. Amounts must be finite non-negative numbers; a positive charge
requires a valid payer. Loading paid construction never deducts resources again.
Testing-only construction cancellation refunds the recorded resource bundle.
Dismantling members persist frozen `resource_cost` and `estimated_resource_refund`
bundles alongside their credit valuations. Completion uses the frozen costs and
current hull HP; loading cannot settle salvage or change progress.
Restoration retains terminal-recording state and history counters without replaying
outcomes or refunds; pending orders start on a subsequent update. Runtime cancellation,
refund ownership and receipts follow the [shared lifecycle guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).
The [Testing-catalogue exception](#testing-campaign-catalogue) settles unavailable
active construction only on the isolated load candidate.

`ATTACK_LONG_RANGE` uses the same order envelope as `ATTACK`, retaining its distinct
type, target/subsystem, UUID and approach descendants. Restoring it rebinds firing
and navigation without replaying execution.

When adding a component or ability, register it, declare every persistent field,
and extend its independent round-trip fixture. An incompatible schema change
advances the save version and the affected component schema. Only the current
versions are accepted.

## Transactional load

The save loader parses JSON and rejects duplicate keys before calling
`campaign_persistence.prepare_campaign()` with the decoded document. Preparation
completes these steps on an isolated candidate before changing the running game:

1. Reject invalid JSON values and excessive nesting.
2. Require the current save version.
3. Validate the current document and hydrate players and the ownership graph.
4. Resolve references, rebuild derived state, and validate graph invariants.
5. Calculate allocator high-water marks and prepare the committed state.

`commit_campaign()` then installs the prepared graph without GUI or AI callbacks.
`Game.load_game()` resets and schedules AI and refreshes the interface only after
commit. A rejected save preserves the existing graph, selection, conversations,
global allocators, random state, and AI scheduling. A presentation failure after
commit is logged as a refresh failure; it is not reported as a rejected save.

Constructors use context-local counters while staging. Outside staging, the game
still uses process-global allocators; this implementation does not introduce
independent concurrently running campaigns.

### Player identities and configuration

Campaign, persistent-player and AI-agent string IDs must be nonempty and contain
only ASCII letters, digits, underscores and hyphens. Windows device names such as
`CON`, `NUL`, `COM1` and `LPT1` are rejected ignoring case. Generated IDs remain
8-character hexadecimal strings; readable IDs such as `integrity` remain valid.
Saving and loading preserve identities exactly and never coerce, sanitize or
regenerate them. Memory and communication exports apply the same checks and verify
resolved directory, destination and temporary-file containment before creating or
writing anything, including when existing symlinks or junctions are present.

Saved player names must already be trimmed, contain 1–80 characters without control
characters, and be unique ignoring case. Numeric player IDs are unique non-negative
integers; zero is valid. Persistent-player IDs and AI-agent IDs are unique ignoring
case in separate namespaces, preventing sidecar collisions across platforms.

Teams require positive integer IDs; controllers must be `human`, `openai` or
`codex`; reasoning must be exactly `low`, `medium` or `high`; repair retries must
be integers from 1–5. Homeworld references are null or non-negative integer object
IDs and must resolve when present. Booleans are not integers for these rules.
Validation runs before player construction and reports the offending field.
Restoration does not supply new-game defaults or normalize corrupted configuration.
The existing load rules for player count, map and ownership remain separate from
new-game setup restrictions. These validation rules apply to the current save format.

## References, indexes, and timers

Each player stores `planetary_intel`, an array of records containing `body_id`,
nullable `owner_id`, and `observed_turn`. Records are unique by colonizable-body ID;
IDs must resolve to existing colonizable planets, moons or asteroids and existing
players. Turns are positive integers no later than the saved round. Booleans,
duplicates and malformed records are rejected transactionally. An observed owner
may differ from the live owner: that is valid historical intelligence.

These records retain only ownership, including observed uninhabited status.
Freshness is derived from current sensor coverage and friendly ownership, never
from timestamp equality. Reconciliation preserves the saved records without
backfilling unseen ownership. Only the current save format is supported; older
saves are rejected rather than reconstructing observations from live state.

`campaign_graph.iter_objects()` follows ownership edges across celestial bodies,
minefields, deployed units, gas-giant storage, and recursively nested hangars and
strikecraft bays. Duplicate ownership, cycles, duplicate IDs, and inconsistent
container locations are invalid. Carrier links, targets, and agent sources are
references rather than additional ownership edges.

Reconciliation rebuilds celestial lookup tables, reciprocal wormhole links and
the system graph, static and dynamic inhibition zones, carrier/wing associations,
deployed-agent lists, homeworld mappings, and visibility. Visibility reconstruction
does not rewrite saved historical intel. Active deployed inhibitors block jumps
immediately after load. Invalid active zone geometry is rejected.

For objects, players, and agents the allocator becomes
`max(serialized_counter, observed_max_id + 1)`. The object scan includes minefields
and every stored unit. The message counter retains its existing last-issued-ID
convention and reconciles against saved messages.

Timed buffs/debuffs are owned by their source unit and ability. Hull status flags
are rebuilt from active instances, so one source expiring cannot remove another
source's contribution. Cleanup is idempotent on expiry, component destruction or
replacement/removal, source/target destruction, and load reconciliation. Expired
missile batteries remove their temporary platforms. Missing targets terminate
active targeted effects. Docked and hidden units still tick ability timers and
temporary lifetimes on their owner's turn; stored units do not apply ongoing
external ability actions.

## Verification

`tests/test_persistence_integrity.py` covers all 28 registered components and all
registered abilities, including non-default definitions and dynamically installed
components. Its canonical snapshot inspects runtime objects independently of the
serialization field declarations. It exercises a deliberately mutated mid-game
campaign through the actual file writer/reader, repeated loads, and idempotent
reconciliation. Separate tests cover unsupported format rejection, minefield IDs, queued
orders, paid construction/refit/replenishment, next-turn continuation, overlapping
effects, stored timers, and injected failures throughout loading.

Run the regression suite from the repository root:

```powershell
./.venv/Scripts/python.exe -m pytest -q -o cache_dir=.codex_test_cache
```

## Tactical state

Each sector stores `deployables` and `catalyst_patches` arrays. Deployables store
owner, immutable historical deploying-ship ID, ghost-emitter kind, position, HP
and identification. Emitters have no lifetime or expiry field.
Patches store original owner, source ID, nebula ID, radius and finite deadline.

New ability runtime persists owner-round readiness/expiry deadlines, active
targets, source allegiance, processed pull phase and Guardian split/cap/mitigation
tuning. Antimatter exchange, depot transport, and celestial-targeted orders retain typed references and UUIDs.
Loading restores these without activation, fuel charges, spawns or repeated pulls,
and reconciles expired effects according to each owner's last started turn.

Counts are rebuilt galaxy-wide from surviving objects. Source destruction, capture
and equipment changes do not erase provenance or reset caps. Duplicate object IDs
and invalid patch references are rejected. Historical deploying-ship references
may point to destroyed units; they still raise the object allocator's high-water
mark so their IDs cannot be reused. See `tests/test_tactical_abilities.py` for
independent gameplay, round-trip and fake-provider acceptance coverage.


## Retrofit settlement

Active Constructor refit jobs persist `payer_id`, `salvage_due`, `resource_cost`
and `resource_salvage` alongside the target, action, configuration, paid credit
cost and duration. Credit fields must agree with their resource bundles.
Installation has no salvage; removal has no upfront charge. The active owning
order must match the job's target, action, equipment, payer and recorded payment.
The original order retains its charge ownership. Settlement follows the
[shared refund guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback)
and the installation/removal rules in [field refitting](REFERENCE.md#field-refitting).

All jobs restore their recorded payer, salvage, costs and progress. Loading does not
recharge a job, apply equipment changes, or reject historical equipment merely
because it fails current Designer rules. Active jobs are revalidated against the
complete resulting equipment when they complete. Pending jobs use current rules
and prices when they start. No new retrofit AI or socket command is introduced.


## Turn briefings

The current save requires each player's `briefing` state: initialization/collection flags,
reporting boundary, event sequence, bounded pending entries and omission count,
economic baseline, discovery keys, frozen current report and human acknowledgement.
Pending entries may include private fortification upgrades committed during planning.
The current report contains its start/end rounds, grouped entries, net economy
changes and omission count. Reports and pending collections are limited to 128
entries and 32,000 serialized characters including reserved report overhead.

The optional `low_antimatter_at_turn_start` field maps low ship IDs from the last
owner-turn start to booleans marking which ships were newly low. IDs are canonical
nonnegative integer strings. Current-format files that omit the field start
tracking with an empty baseline on the next owner-turn start. The displayed list
uses the ships' restored fuel state.

The loader validates field shapes, flags, finite amounts, counters, locations and
retention limits on the isolated candidate. Historical references may identify
objects that no longer exist and are not rebound to live targets. Hydration does
not emit briefing events or refresh the frozen report. Unacknowledged human
reports follow the selected display mode on load. Acknowledged reports remain
available from Turn Summary.
Unsupported saves, including 4.4, require a new campaign.

## Antimatter state

Unit schema 3 requires nonnegative integer `multiply_cast_ready_round` and
`multiply_receive_ready_round` fields, including for docked units and units with
no Ability component. They survive equipment replacement and ownership changes.
New units initialize both to zero. A successful pulse at round R sets the caster
deadline and each positive recipient's shared deadline to R + 30. Loading never
replays the pulse or its 20 AM charge.

`TAKE_ANTIMATTER` and `TRANSFER_ANTIMATTER` persist typed target references.
`CONTINUOUS_ANTIMATTER_TRANSPORT` stores `source_unit_id` and nullable
`target_unit_id`; `CONTINUOUS_RESUPPLY` stores typed `source_body_id` and nullable
`target_unit_id`. Null targets mean Automatic; non-null targets mean Manual.
Both orders also store validated `recipient_priority` (`nearest` or
`service_urgency`) and `minimum_load_fraction` (finite and in `(0, 1]`) parameters.
Omitted settings use nearest and a full tank. Invalid settings reject loading
transactionally; loading neither chooses a recipient nor changes a delivery phase.
Both require runtime `active_destination_unit_id` (nullable and separate from the
configured target), phase, bounded waiting reason, return reserve, and an active
approach subtree. Source phases are `loading` for transport and `harvesting` for
resupply; both use `delivering`. Waiting reasons are null, `source_empty`,
`destination_full`, `insufficient_load`, or `no_destination`. Movement children
retain a private location anchor to follow moving depots after restoration.

Loading resumes without extra transfer ticks, recipient selection, or harvesting.
Invalid IDs, phases, reserves, and inconsistent manual active recipients reject
transactionally. The current save format is required; older saves and legacy resupply source
fields have no migration or aliases. Fuel-cache deployables, recovery orders and
the old ability identifier remain unsupported.


## Planetary warfare state

The current save uses unit schema 3. Every unit stores the nonnegative integer
`last_planetary_action_round`, bounded by the saved campaign round. This survives
refits, cancellation and capture, preventing replay or an extra action after load.
Troop Transport schema 1 stores integer `capacity` and current `troops`; destroyed
cargo must contain zero troops. Siege Battery schema 1 uses fixed siege rules.

Planets, moons and colonizable asteroids require `fortification_level` (0–3),
`defense_readiness` (0.25–1), `last_hostile_action_round` and
`last_defense_upgrade_round` (nonnegative integers no later than the saved round).
The campaign stores tagged `invasion_rng_state`, restored into an independent
`random.Random`. Invalid colony, cargo, RNG or action-marker state rejects the
whole candidate transactionally.

The three planetary orders preserve typed targets, amounts, UUIDs and approach
subtrees through ordinary order serialization. Restore does not recruit, charge,
bombard or roll. The next End Turn rechecks authoritative eligibility; completed
orders and unit markers prevent repeated attacks. Identical restored state and
action sequences produce identical invasion rolls. Older saves, including 4.7,
are unsupported under the Alpha policy.

## Wormhole support state

The current format registers `WormholeStabilizerComponent`,
`WormholeDestabilizerComponent`, `STABILIZE_WORMHOLE` and `DESTABILIZE_WORMHOLE`.
Each component stores its last paid round and payer ID. Its order stores a typed
wormhole target, UUID, approach descendants, powered flag and phase. After reference
restoration, the loader validates payment markers and unpowers ineligible orders.
Live eligible orders supply the connection's effective stability. Fuel payment and
order progression resume at the next applicable turn phase.


## Fixed destination validation

The current save requires complete fixed destinations recursively in positional orders
and patrol waypoints. System names must resolve, hexes must exist and use integer
coordinates, and positions must contain finite numbers. Missing coordinates are
never replaced with a unit's location. Constructor component schema 3 stores its
active job as `template_name`, `system_name`, `hex_coord`, `position`,
`turret_type_override` and `defense_type_override`, with the
existing progress, charge and owning-order identity. Loading rejects a job without
a matching active Construct order; site validation does not charge, refund, or replay execution.
Older save versions and Constructor schemas are rejected without migration.

Both override fields are present and nullable in saved Construct parameters and
active jobs. Non-null values must be supported weapon/defense choices, and active
job choices must match the owning Construct order. Pending and approaching orders
retain their choices; loading never restarts construction or charges again.
Completed ships persist their actual equipment through existing Weapons and
Defenses component state, without reconstructing it from the catalogue.

## Dismantling persistence

The current save stores queued, approaching, waiting and active `DISMANTLE_UNIT` roots,
including owner, phase, member IDs, frozen design values, duration, progress,
last processed round and settlement state. The current Strikecraft Bay schema stores
`production_enabled`, independent of design selection and replenishment.

After all orders restore, the loader validates ownership, containment, overlapping
claims, required equipment, active range, membership and valuations, then rebuilds
transient worker/bay reservations and offline markers. It never replays target
order cancellation, payments, progress or completion briefings. Inconsistent saved
relationships reject the candidate campaign. Production pause persists across
cancellation and loading until explicitly resumed. Older saves are not migrated.

See the [current formats and protocols](DEVELOPMENT.md#current-formats-and-protocols) for the separate AI and socket identifiers.

## Titan persistence

Unit schema 4 persists `titan_cooldowns` (ability ID to absolute ready round) and
`last_titan_action_round`, independently of the Abilities component. Titan ability
instances persist active deadlines, source ownership, scan system/hex, and Lance
charge round, origin position and stable public order ID. Loading never pays or
replays a cast. Effects with invalid sources terminate rather than restarting.

Constructor schema 5 and every accepted Construct order persist
`construction_hull_size`. A template edit that changes hull class fails construction
instead of changing the reservation. Completion converts the reservation to
ownership. No mutable Titan slot counter is saved: the complete ownership graph,
accepted roots and paid jobs reconstruct capacity, deduplicating approach children.
Invalid Titan Core cost/hull, missing prerequisites, over-capacity loadouts and
multiple surviving/reserved acquisitions reject the isolated load candidate before
commit. The save format remains current-format-only; there is no migration.
