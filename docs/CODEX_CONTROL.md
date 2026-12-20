# Codex Control Protocol

Wormhole Control exposes a loopback-only JSON service so Codex can play one visible GUI campaign without calling the OpenAI API. The game remains authoritative: socket workers parse and queue requests, while `Game.update()` performs every read and mutation on the Pygame thread.

See the [current formats and protocols](DEVELOPMENT.md#current-formats-and-protocols) for the independent
save, observation, command and transport identifiers.

The global `action_catalogs.colonization_target_ids` lists confirmed vacancies.
Use each ship's `command_options.colonize.target_ids` for reachable sites including
unvisited bodies. Source rows separate `current_population` from
`exportable_population` after the reserve. The ship's maximum also accounts for cargo space.

For colonizable bodies, inspect `ownership_status` before acting. `current`
authorizes colony actions; `last_known` describes `ownership_observed_turn` and
requires renewed sensor contact. `unknown` does not mean uninhabited. Remote
colonizable counts describe physical capacity, not available colony sites. Move
scouts toward known locations to update intelligence; historical reports do not
grant current command access.

## Strikecraft servicing

Inspect owned/allied `wing_service` for endurance, return availability and launch
readiness; docked wings expose it in the carrier's bay details. Mandatory
`return_for_service` orders are system-controlled. Only renaming remains legal
while returning; conflicting commands return `wing_service_required`.
See the [servicing rules](REFERENCE.md#strikecraft-endurance-and-servicing) and
[observation contract](AGENTIC_AI.md#strikecraft-endurance-contract).

## Quick start

Run commands from the repository root. `game_control.py` connects to an existing game or launches `game.py` with the same Python interpreter, waits up to 15 seconds, and retries the request.

Pipe one UTF-8 JSON object through stdin (`-`), which avoids Windows PowerShell 5.1 stripping inner double quotes from native-binary arguments. Set PowerShell's pipeline encoding before sending non-ASCII text (Windows PowerShell defaults to ASCII):

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"action":"status"}' | python .\game_control.py -
```

To start a two-Codex playtest from the main menu, pipe a single-quoted here-string
through stdin:

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{
  "action": "new_game",
  "settings": {
    "players": [
      {"name": "Codex A", "controller": "codex", "team_id": 1},
      {"name": "Codex B", "controller": "codex", "team_id": 2}
    ]
  }
}
'@ | python .\game_control.py -
```

The CLI adds `protocol_version: 4` and a random `request_id` when omitted. Supplying request IDs yourself is recommended for mutating actions so an identical request can be retried safely.

## Transport and process behavior

- Address: `127.0.0.1:47653` by default. The listener never binds to a non-loopback address.
- `ControlService(host=...)` rejects any host other than `127.0.0.1` with
  `ValueError` before creating a socket.
- Port: pass `--port PORT` to either script or set `WORMHOLE_CONTROL_PORT`. An explicit CLI flag wins.
- One game process may run per user, across ports and checkouts. A second launch
  fails before opening logs or windows; `game.py` exits with code `3` and the CLI
  reports the existing game. Close it before launching on another port.
- An OS-held lease releases on normal exit or a crash. Its stale temporary file
  is harmless and must not be deleted to bypass a running process.
- Framing: one UTF-8 JSON object followed by a newline, with one response per connection.
- Request limit: 1 MiB. Protocol responses may be larger because observations contain visible game state.
- Version: every direct socket request must contain `"protocol_version": 4`.
- Shutdown: exiting the GUI closes the listener and resolves pending requests with `server_stopping`.

`game_control.py` reads stdin as strict UTF-8 and writes exactly one compact UTF-8
JSON response followed by a newline to stdout, preserving readable Unicode.
This applies on every platform, including redirected Windows streams, independently
of the locale and `PYTHONIOENCODING`. Callers must encode piped requests and decode
responses as UTF-8. Malformed UTF-8 or invalid Unicode request text produces an
`invalid_cli_input` response before connecting or launching the game.
Launch and error diagnostics go to UTF-8 stderr. Its exit statuses are:

| Exit | Meaning |
|---:|---|
| `0` | The game accepted the request (`ok: true`). |
| `1` | The game or protocol rejected it (`ok: false`). |
| `2` | CLI input, launch, handshake, timeout, or transport failure. |

Use `--no-launch` when a missing listener should be reported instead of starting the GUI.
The connection probe allows **3 seconds**, including Windows hosts that take about
two seconds to report a missing listener. Override it with `--connect-timeout 5`
(a finite positive number of seconds). If cold start reports `connect_timeout`,
try a longer probe; `--startup-timeout` instead controls waiting after launch.
Only connection refusal triggers automatic launch. A timeout does not establish
that the game stopped. CLI transport errors distinguish `connection_refused`,
`connect_timeout`, `send_timeout` and `read_timeout`, with payload-free
`error.transport` phase, exception class, OS error number, elapsed time and timeout.
`execution_uncertain` is true after sending begins. Follow `error.retry`: resend
the exact original request with its original ID and token to obtain the cached
result safely. Never create a new mutating request to recover a missing response.
Launched games append UTF-8 startup/runtime stderr to `saves/control_stderr.log`;
launch failures include its path as `error.diagnostic_log`.
Before a new launch, accumulated stderr of at least 5 MiB rotates with three
backups. Rotation is between processes; one run's raw stderr can exceed that
threshold. `game.log` rotates during play at 5 MiB with three backups. Normal
logging omits detailed movement/order traces; set `DEBUG_LOG=true` in
the launching environment for movement and order diagnostics. Set
`DEBUG_ROUTE_PREVIEWS=true` as well for speculative route calculations. HTTP payload suppression and sensitive-header redaction apply in
both modes.

## Common envelope

Request:

```json
{
  "protocol_version": 4,
  "request_id": "stable-client-generated-id",
  "action": "status"
}
```

Every response contains the echoed protocol version, request ID, action, success flag, and a public state summary:

```json
{
  "service": "wormhole-control",
  "protocol_version": 4,
  "request_id": "stable-client-generated-id",
  "action": "status",
  "ok": true,
  "state": {
    "game_started": true,
    "view_mode": "galaxy",
    "campaign_id": "a1b2c3d4",
    "turn_number": 1,
    "current_player": {
      "id": 0,
      "name": "Codex",
      "team_id": 1,
      "controller": "codex"
    },
    "codex_ready": true,
    "campaign_token": "opaque-campaign-turn-token",
    "attention_required": false,
    "ai_lifecycle": null
  },
  "data": {}
}
```

Rejected requests set `ok` to `false` and add:

```json
{"error":{"code":"stale_turn_token","message":"The turn token is missing or stale."}}
```

Malformed socket input is queued back to the Pygame thread before its error response is built, so it also receives the public state summary without allowing socket workers to read live game state.

## Actions

### `status`

Returns the common public state. It is also the handshake used by the CLI to distinguish this service from another process using the same port.

```json
{"action":"status"}
```

### `new_game`

Creates a campaign only while the GUI is at the main menu. `settings.players`
must contain 2–6 players, at least one `codex` controller, and at least two
distinct positive `team_id` values. Every seat can use the Codex controller.

Each player requires `name`, `controller`, and `team_id`. Optional fields are `color` (three RGB integers), and—for `openai` controllers only—`ai_reasoning_effort` (`low`, `medium`, or `high`) and `ai_repair_retries` (1–5). Controller values are `human`, `openai`, and `codex`.

Optional galaxy/economy fields use `GameSettings` defaults when absent. `seed` may be
null or an integer from 0 to 4294967295. A fixed seed repeats initial map, homes and
fleets, and seeds planetary invasion randomness; campaign/agent identities remain
fresh. It does not reproduce subsequent unrecorded gameplay randomness. A supplied
map preview requires that original map as well as its settings for replay.

```json
{
  "action": "new_game",
  "request_id": "new-game-001",
  "settings": {
    "players": [
      {"name":"Codex","controller":"codex","team_id":1,"color":[30,120,255]},
      {"name":"Adversary","controller":"openai","team_id":2,"color":[220,40,40],
       "ai_reasoning_effort":"high","ai_repair_retries":3}
    ],
    "num_systems": 15,
    "min_system_distance": 50,
    "max_system_distance": 350,
    "wormhole_density": 0.3333333333,
    "system_radius_min": 6,
    "system_radius_max": 10,
    "starting_credits": 10000,
    "starting_metal": 1000,
    "starting_crystal": 500,
    "starting_population": 50,
    "equal_starting_population": false
  }
}
```

Unknown setup or player fields are rejected. An active campaign is never replaced.

### `observe`

Requires the active player to be controlled by Codex. It returns a new opaque turn token when the active turn changes, plus the existing fog-of-war-safe observation used by built-in AI players.

```json
{"action":"observe","request_id":"observe-001"}
```

```json
{"data":{"turn_token":"opaque-value","observation":{"schema_version":64}}}
```

Treat the observation as the only permitted source of game facts. Never infer hidden targets from saves, source files, logs, rendered pixels, or previous campaigns. IDs and available options in an old observation may be stale.

### `command`

Requires the current `turn_token` and a batch satisfying the
[shared order contract](AGENTIC_AI.md#shared-order-contract) and
[commit guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).
Validation rejection leaves the Codex turn active. A successful call does not end
the turn, so several calls may build the turn incrementally.

```json
{
  "action": "command",
  "request_id": "turn-1-orders-a",
  "turn_token": "opaque-value",
  "commands": [
    {"type":"move","unit_ids":[17],"system_name":"Sol","hex_coord":[1,0],"position":[3500,0]},
    {"type":"set_stance","unit_ids":[17],"stance":"attack_weapon_range"}
  ]
}
```

`data` carries the gateway result fields described in the
[commit contract](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback), plus the
turn token. Rejected commands expose indexed errors in `error.details`. Success
and preflight rejection retain the token. A commit failure invalidates it and
returns `turn_token: null`; a successful fresh observation is required before
another command or socket end-turn. See [recovery distinctions](#recovery-distinctions)
for request-ID handling after transport uncertainty.

Choose travel coordinates from disclosed geometry. Move, positional Defend and
Patrol must stay within radius 5000 and outside solid bodies plus 50 units of
clearance. Ordinary Move cannot land inside a solid body. Known impossible
destinations reject before replacing paid or queued work. Observe after issuance:
unknown obstacles or other execution conditions can still cause synchronous failure.

### `end_turn`

Requires the current token. It processes all accumulated orders and advances to the next player.

```json
{"action":"end_turn","request_id":"turn-1-end","turn_token":"opaque-value"}
```

The End Turn button remains available in the GUI during a Codex turn. If it is clicked manually, any prior token becomes stale.

### `wait_for_turn`

Accepts a timeout from 1 to 600 seconds and returns as soon as any Codex player
is active. While waiting, it holds the connection without blocking the Pygame loop.

```json
{"action":"wait_for_turn","request_id":"wait-002","timeout_seconds":120}
```

When ready, `data` contains `ready: true`, the active player's observation, and
their current turn token. A normal timeout is a successful response with
`data.ready: false`. If separate sessions play different Codex seats, each can
poll `status` and call `observe` when `state.current_player.id` matches its seat.

A final AI failure returns immediately with `data.ready: false` and
`data.attention_required: true`, including for connections already waiting.
Every envelope carries `state.ai_lifecycle` while an OpenAI player is active:
`phase` is `scheduled`, `planning`, `repairing`, `applying`, `cancelling`, `failed`
or `manual_recovery`. The bounded object includes `repair_attempt`, `repair_limit`,
`error_category`, `manual_recovery_available`, `recovery_actions` and a nullable
`recovery_token`. Error categories identify certificate trust/configuration,
connection, timeout, authentication, quota, rate limit, invalid output, preflight,
commit or provider failure without exception messages, credentials or hidden state.

### `retry_ai_turn` and `skip_failed_ai_turn`

These actions require a fresh request ID and the failed turn's advertised
`recovery_token`. They are available only for a final failure belonging to the
current AI player/campaign/round. Retry takes a fresh observation and starts a new
attempt with the configured repair budget. Skip explicitly ends that AI turn.
A partial commit advertises only skip because automatically replaying committed
commands could apply effects twice. Busy, human and Codex turns cannot be recovered
through these actions, and stale recovery tokens are rejected.

```json
{"action":"retry_ai_turn","request_id":"recover-001","recovery_token":"opaque-failed-turn-token"}
```

### Replay and campaign lifecycle

`export_setup` returns `data.setup`, containing the initial `settings` (including
seed/profile) and `pregenerated_map_used`, or null when no setup record exists.
It is reproducibility metadata, not additional current game intelligence.
`export_state` requires a Codex turn and returns the same fair observation/token as
`observe`, together with that setup record. Neither exports hidden enemy state.

`list_saves` lists up to 64 manual saves and autosaves by modification time, newest
first. Entries contain a `save_name`, compatibility flag, and saved round number.
The response includes `omitted_count`. Autosave names use the read-only form
`@autosave-<campaign-key>-<generation>.json`. Pass the returned name verbatim to
`load_game`. An evicted autosave returns `load_failed`.

`save_game` requires the current status `campaign_token` and an explicit manual
`save_name`. Manual names are short ASCII basenames ending in `.json`, resolved
inside the configured saves directory. Traversal, reserved Windows names and
escaping filesystem links are rejected. Existing files require an explicit boolean
`overwrite: true`.

`return_to_menu` requires the current `campaign_token`. It explicitly leaves the
campaign and cancels pending planning without saving; save first when needed.
`load_game` accepts a `save_name` only from the main menu. An active campaign must
be left explicitly before either loading or creating another. Successful loads use
the normal transactional loader and refresh scheduling/UI. Errors return bounded
codes rather than file contents or raw exceptions.

```json
{"action":"save_game","request_id":"save-001","campaign_token":"opaque-campaign-turn-token","save_name":"playtest.json"}
```

```json
{"action":"return_to_menu","request_id":"menu-001","campaign_token":"opaque-campaign-turn-token"}
```

```json
{"action":"load_game","request_id":"load-001","save_name":"playtest.json"}
```

## Gas-giant queues

Built-in AI and socket commands share projected atmospheric-state validation.
Use Enter, queued Leave, then queued Move; all three may be submitted together:

```json
{"action":"command","request_id":"gas-route-001","turn_token":"opaque-value","commands":[{"type":"enter_gas_giant","unit_ids":[12],"target_id":200},{"type":"leave_gas_giant","unit_ids":[12],"queue":true},{"type":"move","unit_ids":[12],"system_name":"Sol","hex_coord":[1,0],"position":[4000,0],"queue":true}]}
```

Replace example IDs and locations with disclosed, eligible targets. Enter → Move →
Leave rejects the complete batch with `invalid_state`, applying zero operations.
Human controls and loaded engine queues can contain outside work blocking Leave;
inspect the queue and cancel that work or replace it with Leave. Safe exit placement
is checked at execution and can still fail with `path_unavailable`.

## Idempotent retries

The server caches the last 256 responses to mutating actions (`new_game`, `command`,
`end_turn`, both failed-AI recovery actions, `save_game`, `load_game`, and
`return_to_menu`). Retrying the exact same JSON payload with the same non-empty
`request_id` returns the cached response without applying it again. Reusing that ID
for different JSON returns `request_id_conflict`.

Keep the same request ID only when recovering from an uncertain transport result. Use a fresh ID for each intentional mutation, including each incremental command batch.

## Errors

Common codes include:

| Code | Cause |
|---|---|
| `unsupported_protocol`, `unknown_action` | Invalid envelope or protocol version. |
| `request_id_required`, `request_id_conflict` | Missing mutating ID or unsafe ID reuse. |
| `game_not_started`, `campaign_active` | Action conflicts with campaign lifecycle. |
| `not_codex_turn`, `no_codex_player` | Codex cannot act or wait in the current campaign state. |
| `stale_turn_token` | Missing token, advanced turn, reload, or manual End Turn. Observe again when ready. |
| `ai_recovery_unavailable`, `stale_recovery_token` | No eligible failed AI turn, partial commit retry, or stale recovery token. |
| `stale_campaign_token`, `invalid_save_name`, `save_exists` | Lifecycle token, save containment/name, or explicit overwrite requirement. |
| `save_failed`, `load_failed`, `invalid_lifecycle_request` | Campaign persistence failure or malformed lifecycle fields. |
| `invalid_settings`, `invalid_players`, `invalid_codex_count`, `invalid_teams` | New-game schema or bounds violation. |
| `invalid_commands`, `invalid_command_contract`, `commands_rejected` | Batch shape or game-rule validation failure. |
| `invalid_timeout` | Wait duration is outside 1–600 seconds. |
| `request_too_large`, `invalid_json` | Socket framing or request-size error. |
| `server_stopping`, `server_timeout`, `internal_error` | Lifecycle or unexpected processing failure. |

## Codex sandbox permissions

The normal control command starts a visible local GUI process and connects to a localhost socket. A restricted Codex environment may ask the user to approve those actions. Request approval for the specific Python launch/control command and port; do not disable the sandbox, bind a public interface, inspect saves to recover game state, or substitute an OpenAI API key. The controller itself makes no OpenAI API call and requires no API key.

## Command discovery and order control

Read `observation.command_catalog`: it contains the current command contract version, shared field
schemas, required fields, defaults, group/batch limits, capability requirements, and queue
semantics. Do not inspect implementation code to discover commands. Sparse commands
default `queue` to false; optional unused fields must be absent or null. Validation
and queue semantics follow the [shared contract](AGENTIC_AI.md#shared-order-contract).
Unsupported transport versions are rejected with an explicit client-upgrade error.

Read `observation.intelligence` for controllable owned agents and discovered hostile agents,
and `observation.player_commands` for legal player-level `sabotage` and `relocate_agent`
options. These two commands use `unit_ids: []`, execute immediately, require `queue: false`,
and never disturb ship orders. Allied agents can extend sensor vision but are not identified
or controllable. Intelligence and CI ship command options list only currently actionable
infiltration, extraction, sweep, and elimination choices.

Read friendly `standing_order`, `current_order` and `queued_orders`; use observed
public UUID `order_id` values for editing. The [order contract](AGENTIC_AI.md#shared-order-contract)
defines stance, Stop and individual cancellation behavior. Use `order_history` for
terminal outcomes under the [lifecycle contract](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).

Example command objects (wrap in a `command` request with a fresh request ID and token):

```json
{"type":"patrol","unit_ids":[17],"waypoints":[
  {"system_name":"Sol","hex_coord":[0,0],"position":[500,0]},
  {"system_name":"Sol","hex_coord":[0,1],"position":[100,200]}
]}
```

```json
{"type":"append_patrol_waypoints","unit_ids":[17],"order_id":"observed-public-uuid","waypoints":[
  {"system_name":"Sol","hex_coord":[0,1],"position":[400,200]}
]}
```

```json
{"type":"cancel_order","unit_ids":[17],"order_id":"observed-public-uuid"}
```

```json
{"type":"clear_explicit_orders","unit_ids":[17]}
```

```json
{"type":"infiltrate_unit","unit_ids":[17],"target_id":42}
```

```json
{"type":"infiltrate_planet","unit_ids":[17],"target_id":73}
```

```json
{"type":"sabotage","unit_ids":[],"agent_id":9,"sabotage_type":"engines","queue":false}
```

```json
{"type":"relocate_agent","unit_ids":[],"agent_id":9,"target_id":43,"queue":false}
```

```json
{"type":"extract_agent","unit_ids":[17],"agent_id":9}
```

```json
{"type":"ci_sweep","unit_ids":[21],"queue":false}
```

```json
{"type":"eliminate_agent","unit_ids":[21],"agent_id":12}
```

Use the [shared patrol and cancellation rules](AGENTIC_AI.md#shared-order-contract)
when choosing between appending waypoints and queueing a new root. If an edit
returns `order_unavailable`, observe current roots rather than guessing identities.

### Controller lifecycle example

This sketch assumes `rpc(request)` returns a decoded response and implements
transport retries using the identical request ID and payload. Keep the event
cursor per campaign, and reset it when switching campaigns. Use only currently
observed IDs and options; the numeric coordinates above are examples.

```python
from uuid import uuid4

event_cursor = 0

def observe():
    global event_cursor
    data = rpc({'protocol_version': 4, 'action': 'observe', 'request_id': str(uuid4())})['data']
    history = data['observation']['order_history']
    if (history['oldest_event_id'] or 1) > event_cursor + 1:
        print('Older outcomes were omitted; reconcile current orders.')
    for event in history['events']:
        if event['event_id'] > event_cursor:
            print(event['order_id'], event['outcome'], event['reason'])
    event_cursor = history['latest_event_id']
    return data

def issue_then_observe(state, commands):
    result = rpc({'protocol_version': 4, 'action': 'command', 'request_id': str(uuid4()),
                  'turn_token': state['turn_token'], 'commands': commands})
    if not result['ok']:
        print(result['error'])
    return observe()  # Includes orders that failed/completed during issuance.

def preserve_travel(unit):
    root = unit['current_order'] or {}
    journey = root.get('progress', {}).get('journey')
    return root.get('status') == 'in_progress' and journey and not journey['waiting_reason']

def launch_then_configure(state, carrier, craft_id):
    state = issue_then_observe(state, [
        {'type': 'deploy_unit', 'unit_ids': [carrier['id']], 'target_id': craft_id}])
    craft = next((u for u in state['observation']['units'] if u['id'] == craft_id), None)
    if craft and 'set_stance' in craft['legal_commands']:
        stance = craft['command_options']['set_stance']['values'][0]
        state = issue_then_observe(state, [
            {'type': 'set_stance', 'unit_ids': [craft_id], 'stance': stance}])
    return state
```

Preserve useful advancing journeys when planning new work; a long estimate alone
does not justify replacing a mission. Select launch IDs from the carrier's
`command_options.deploy_unit.target_ids`. Deployment options advertise
`requires_observation_after`: newly launched actors become commandable only in
a later batch after deployment is observed. Blocked craft can remain docked.

## Recovery distinctions

- **Preflight/output rejection:** no command effects occurred. Correct the plan using the
  indexed errors and submit a new intentional request ID. The token remains valid.
- **Partial commit failure:** inspect the [operation results](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback)
  and observe successfully before another mutation or end-turn
  (`observation_required` otherwise).
- **Uncertain transport outcome:** replay the identical payload with its original request
  ID; never retry changed content under that ID. Cached failure responses are replayed too.
  Cache retention is the last 256 mutation responses in this running service; after restart
  or eviction, observe/reconcile before attempting an uncertain action again.

New campaigns share the wizard's [setup limits](REFERENCE.md#setup-limits) and
[validation contracts](DEVELOPMENT.md#campaign-setup-contracts). The control
interface additionally requires at least one Codex player.

## Unit names and covert ships

Use `rename_unit` to change the displayed name of one owned unit without interrupting
orders or spending resources:

```json
{"type":"rename_unit","unit_ids":[42],"new_name":"Patrol Escort 7","queue":false}
```

Replace 42 with an observed owned ID. Names are trimmed, must contain 1–30 characters,
and cannot contain control characters. Duplicate names are allowed. Renaming remains
legal while submerged or equipment is damaged and persists through save/load.

The Covert Intelligence Ship is constructed under the safe name **Patrol Escort**,
matching an ordinary warship with identical visible equipment. Catalog entries expose
`default_unit_name` as the effective initial name. Optional later names should remain
generic; an already safe name requires no change. Enemy observations omit all three
order-layer fields and never expose design identity, actual hull usage, upkeep or
construction/refit details. These rules apply to all enemy units, preserving owners'
and allies' existing access.

## Attack range commands

Select `attack` or `attack_long_range` and targets from the unit's command options.
Both support visible enemy units/deployables and optional public subsystem targets.
See [attack rules](REFERENCE.md#queues-and-stances) for turret eligibility, approach
distance and the subsystem range modifier.

```json
{"type":"attack_long_range","unit_ids":[101],"target_id":102,"queue":false}
{"type":"attack_long_range","unit_ids":[101],"target_id":102,"target_component":"Weapons","queue":true}
```

These are separate examples; substitute observed IDs and omit coordinates. The
public order type is `attack_long_range`; eligibility, queueing, cancellation and
target redaction follow the [shared order contract](AGENTIC_AI.md#shared-order-contract).

## Tactical ability commands

Environmental resistance abilities use a separate immediate command:

```json
{"type":"toggle_ability","unit_ids":[101],"ability":"hazard_shielding","queue":false}
```

The other values are `radiation_hardening` and `antimatter_containment`. Select
exactly one owned unit; omit target fields. The command flips that equipped
resistance without replacing orders. Read `command_options.toggle_ability`,
`ability_states` and `environmental_resistances` for legality and state.
Upkeep is charged before environmental hazards each owner turn, even in safe
space; enabling checks the combined bill but does not reserve fuel. These toggles
cannot be issued through `use_ability` or `cancel_ability`.

Observations expose a deduplicated `ability_catalog`,
visible deployables/patches, public links and authorized per-unit readiness, costs,
targets and persistent deployment counts. Unused OpenAI command fields stay null.


```json
{"type":"use_ability","unit_ids":[101],"ability":"ghost_fleet","system_name":"Sol","hex_coord":[0,0],"position":[200,0]}
{"type":"use_ability","unit_ids":[101],"ability":"tractor_tether","target_id":102}
{"type":"use_ability","unit_ids":[101],"ability":"mine_clearing_sweep","system_name":"Sol","hex_coord":[0,0],"position":[900,0]}
{"type":"use_ability","unit_ids":[101],"ability":"guardian_link","target_id":102}
{"type":"use_ability","unit_ids":[101],"ability":"multiply_antimatter"}
{"type":"use_ability","unit_ids":[101],"ability":"nebula_catalyst","target_id":201,"system_name":"Sol","hex_coord":[0,0],"position":[200,0]}
{"type":"give_antimatter","unit_ids":[101],"target_id":102}
{"type":"take_antimatter","unit_ids":[101],"target_id":102,"queue":true}
{"type":"continuous_antimatter_transport","unit_ids":[101],"source_id":102,"target_id":103,"queue":false}
{"type":"continuous_antimatter_transport","unit_ids":[101],"source_id":102,"target_id":null}
{"type":"continuous_resupply","unit_ids":[101],"source_id":201,"target_id":103}
{"type":"continuous_resupply","unit_ids":[101],"source_id":201,"target_id":null}
{"type":"cancel_ability","unit_ids":[101],"ability":"guardian_link","queue":false}
```

These are separate command examples, not an executable batch; substitute IDs from
a fresh observation. Position casts require local range, while unit-targeted
casts and antimatter exchange approach automatically. Nebula Catalyst's `target_id` is a known nebula. Only active Tractor/Guardian links are cancellable. Ghost emitters persist indefinitely with one surviving emitter per deploying ship across the galaxy.

Transfer and Take need functional storage and a friendly/allied target. Take moves
the recipient; Transfer moves the donor. See [antimatter logistics](REFERENCE.md#antimatter-logistics)
for exchange rates, range, reserve and waiting rules.

Both continuous commands require `source_id`: a star/hydrogen nebula for
`continuous_resupply`, or a loading unit for `continuous_antimatter_transport`.
The transport command takes one mobile actor. Optional `target_id` pins an
owned/allied recipient; null or omission enables automatic delivery to nearest
reachable owned units galaxy-wide. Current orders expose configured mode/target separately from
`progress.active_destination_id`, plus phase, waiting reason and reserve. Source,
recipient and approach geometry are redacted when unavailable. See
[antimatter logistics](REFERENCE.md#antimatter-logistics) for route rules.

For Multiply Antimatter, read projected gains and net AM in ability state. Its
[command integration](AGENTIC_AI.md#cast-abilities) explains immediate versus queued
funding; the [ability rules](REFERENCE.md#deployment-and-link-abilities) own costs,
radius and recovery deadlines. Unused strict-response fields, including `source_id`,
remain null. Observe newly deployed emitter IDs before targeting them. Cast
reservations follow the [commit guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).

### Strikecraft production

Read `action_catalogs.wing_templates` and the carrier's
`command_options.set_wing_production` for templates, editable zero-based slot
indices and override choices. Supply exactly one carrier, `slot_index`, an explicit
`template_name`, and `queue=false`. Use `template_name: null` to clear a slot;
omitting that field is invalid. Omitted/null overrides restore template presets.

These are separate examples; replace the carrier ID and slot with observed values:

```json
{"type":"set_wing_production","unit_ids":[101],"slot_index":0,"template_name":"FIGHTER_WING","queue":false}
{"type":"set_wing_production","unit_ids":[101],"slot_index":1,"template_name":"LONG_RANGE_BOMBER_WING","turret_type_override":"beam","defense_type_override":"armor","queue":false}
{"type":"set_wing_production","unit_ids":[101],"slot_index":2,"template_name":null,"queue":false}
```

The [production command contract](AGENTIC_AI.md#strikecraft-production) owns field
semantics and observation details. See the [production rules](REFERENCE.md#built-in-unit-catalog)
for slot assignment, payment, replenishment and the independent bay-wide pause.
Validation and results follow the [shared order contract](AGENTIC_AI.md#shared-order-contract)
and [commit guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).

## Turn-start event summary

Every observation includes `turn_summary`: reporting rounds (`from_turn`
and `to_turn`), grouped event `entries`, net `economy` changes, and `omitted_count`.
Read this briefing before choosing orders. It covers the previous End Turn's
resolution and intervening activity through this turn's opening effects. It is
player-scoped and fixed for the entire turn; repeated observations do not consume
or regenerate it. Empty entries indicate no important events. Historical subject
IDs and sectors grant no authority to command currently hidden targets.

The same briefing appears in the human modal and built-in AI prompt. Conversation
history includes all messages received so far, including the current round.
No acknowledgement command is required from Codex.
The optional `turn_summary.low_antimatter_ships` lists currently deployed owned
ships and strikecraft at or below 10% tank capacity. See the
[turn-start briefing contract](AGENTIC_AI.md#turn-start-briefing) for row fields.
The human modal additionally shows current authorized travel summaries. Read
`current_order.progress.journey` for that context; it is separate from historical
events and includes conditional remaining travel, recharge and fuel waits.


## Planetary commands

Discover target choices and blockers in per-unit `command_options` and
fortification choices in player-level options.

| Command | Fields beyond `type` |
|---|---|
| `recruit_troops` | One `unit_ids` entry, colony `target_id`, positive integer `amount`, `queue` |
| `bombard_planet` | One `unit_ids` entry, colony `target_id`, `queue` |
| `invade_planet` | One `unit_ids` entry, colony `target_id`, positive integer `amount`, `queue` |
| `upgrade_planetary_defenses` | Empty `unit_ids`, owned colony `target_id`, `queue=false` |

For example, replace the IDs with observed IDs:

```json
{"type":"recruit_troops","unit_ids":[42],"target_id":7,"amount":40,"queue":false}
{"type":"invade_planet","unit_ids":[42],"target_id":19,"amount":40,"queue":true}
```

Approach is automatic. Only End Turn resolves recruitment, bombardment and assault;
upgrades pay immediately, once per colony per round. The queue preserves recruited
troops as a prerequisite. Each ship acts at most once per round. Invasion previews
are estimates at arrival, and failed assaults require new orders. See the
[planetary command contract](AGENTIC_AI.md#planetary-warfare-contract) for projection
constraints and the [shared order contract](AGENTIC_AI.md#shared-order-contract) for
target disclosure and validation.

Read `planetary_defenses` on exact colonies and `troop_cargo` on own/allied ships.
The [warfare reference](REFERENCE.md#planetary-warfare) covers range, costs,
casualties and capture. The current save preserves cargo, approach orders and invasion RNG;
reload does not repeat payments or rolls.

## Wormhole stabilization

Use `stabilize_wormhole` or `destabilize_wormhole` with one owned unit,
`target_id` naming a disclosed wormhole, and optional `queue` (default false).

```json
{"type":"destabilize_wormhole","unit_ids":[42],"target_id":17,"queue":false}
```

Check command options for eligible endpoints. Stations require local range and
mobile units approach automatically. Each device consumes 5 AM per owner turn from
End Turn. A destabilizer lowers stability by 30 points for all factions in both
directions. Powered stabilizers and destabilizers cancel each other. Fuel shortages
wait for resupply. Cancel the continuous order to release queued work. Read
`stability_status`, `effective_stability` and `crossing_fuel_loss` on disclosed
endpoints before routing a ship. See [complete rules](REFERENCE.md#wormhole-stabilization).


### Construction equipment overrides

The shared command contract supports optional nullable `turret_type_override` and
`defense_type_override` on `construct` and `set_wing_production`, independently. Turret choices are
`mass_driver`, `beam`, `missile`; defense choices are `armor`, `shields`,
`point_defense`. Omission/null retains the template preset.

```json
{"type":"construct","unit_ids":[101],"template_name":"ARTILLERY_DREADNOUGHT","system_name":"Sol","hex_coord":[0,0],"position":[200,0],"turret_type_override":"beam","defense_type_override":"shields","queue":true}
```

See [customization rules](REFERENCE.md#automated-construction-customization) for
equipment requirements and preserved stats, and the
[command integration](AGENTIC_AI.md#construct-customization-and-combat-inspection)
for group choices, order parameters and validation.

Observations include public enemy `capability_details.weapons` and `.defenses`
only for detailed visible contacts. Use their actual equipment to choose counters:
Armor counters Mass Drivers, Shields counter Beams, and Point Defense counters
Missiles. Enemy orders, template identity, accounting and covert components remain
private. Wing production uses the same override choices for future builds; existing units are unchanged.

### Complete positional destinations

Construct, Move, positional Defend, Patrol waypoints, and position-targeted abilities
require `system_name`, integer `hex_coord: [q, r]`, and finite `position: [x, y]`.
Missing/null fields and nonexistent systems or sectors are rejected before commit.
Entity-targeted and self-centered commands retain their target-ID/no-location forms.
Local-only abilities still require the caster to be in the specified sector.

```json
{"type":"construct","unit_ids":[101],"template_name":"CRYSTAL_REFINERY_STATION","system_name":"Epsilon Eridani","hex_coord":[10,-4],"position":[-431.75,-557.65],"queue":false}
```

Destinations stay fixed across queues, approach and saves. See
[fixed construction sites](REFERENCE.md#fixed-construction-sites) for displacement
behavior and the [commit guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback)
for job settlement.

## Unit dismantling

Select an observed executor and target from `command_options.dismantle_unit.targets`:

```json
{"type":"dismantle_unit","unit_ids":[101],"target_id":202,"queue":false}
{"type":"set_wing_production_enabled","unit_ids":[303],"enabled":true,"queue":false}
```

These are separate examples. Dismantling requires one owned executor; the production
toggle requires a strict boolean and `queue=false`. Observe docking/deployment
results before issuing dismantling. Inspect target blockers, recursive members,
refund estimates, duration and paid-work waits before choosing a job. Use the
executor's ordinary `cancel_order` to cancel it.

The [dismantling command contract](AGENTIC_AI.md#unit-dismantling) describes projection
constraints and disclosure; [gameplay rules](REFERENCE.md#unit-dismantling) own
eligibility, work timing, salvage and interruptions. Results follow the
[commit guarantees](AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback).

## Titan commands

Read `titan_capacity`, construction blockers, Titan ability state and jump
participants before issuing commands. Rules and initial balance are in
[Titans](TITANS.md). The socket transport remains unchanged.

```json
{"type":"use_ability","unit_ids":[101],"ability":"fleet_jump","system_name":"Sol","hex_coord":[4,-2],"position":[500,300],"queue":true}
{"type":"use_ability","unit_ids":[101],"ability":"deep_scan","system_name":"Sol","hex_coord":[5,-3],"queue":true}
{"type":"use_ability","unit_ids":[101],"ability":"aegis_field"}
{"type":"use_ability","unit_ids":[101],"ability":"siege_lance","target_id":202}
{"type":"use_ability","unit_ids":[101],"ability":"carrier_supremacy"}
{"type":"cancel_ability","unit_ids":[101],"ability":"deep_scan","queue":false}
```

These are independent examples. Deep Scan is a hex target: position and target ID
are unused/null. Fleet Jump requires an explored hex and explicit arrival but no
range limit within the current system. It accepts Basic and Advanced Hyperdrive.
Issuing these powers does not pay or execute them immediately: the next owner End
Turn rechecks and executes before movement. Siege Lance then waits until the
following owner End Turn. Invalid issuance preserves current orders/resources.
