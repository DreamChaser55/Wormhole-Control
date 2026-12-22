# Wormhole Control — Reference Manual

Current gameplay rules, ship equipment, and operating guidance. Start with the
[README](../README.md) for installation and a short introduction. Technical details
live in [Development](DEVELOPMENT.md), [Agentic AI](AGENTIC_AI.md),
[Codex Control](CODEX_CONTROL.md), and [Campaign persistence](SAVE_FORMAT.md).

## Contents

- [Campaign setup](#campaign-setup)
- [Controls and views](#controls-and-views)
- [Economy and logistics](#economy-and-logistics)
- [Ships and construction](#ships-and-construction)
- [Orders and combat](#orders-and-combat)
- [Abilities](#abilities)
- [Exploration and environments](#exploration-and-environments)
- [Intelligence and teams](#intelligence-and-teams)
- [Storage and troubleshooting](#storage-and-troubleshooting)

## Campaign setup

Click **New Game** to open the two-stage wizard:

1. **Galaxy Setup & Preview:** Configure the map, then click **Generate Map** to
   inspect systems and wormhole routes. Regenerate until satisfied and choose
   **Next: Players & Economy ➔**.
2. **Factions & Starting Conditions:** Choose a spawn profile, configure players,
   teams and resources, and assign home systems. The controller button cycles
   through Human, Codex, AI: Medium, AI: High, and AI: Low.
3. Choose **Random** or **Specified** homes. For specified homes, use the ◀/▶
   buttons or select a system in the preview.
4. Click **Start Game** to begin turn 1. **◀ Back to Map** preserves player choices.

See [automated player setup](#automated-player-setup) for controller configuration.

### Automated player setup

**Built-in OpenAI players:** Choose an AI controller in the New Game Wizard.
Set `OPENAI_API_KEY`, or place the raw key in the ignored `API_keys/OpenAI.key`
file; the environment variable takes precedence. Choose **Low** reasoning for
faster turns, **Medium** for the default, or **High** for more strategic reasoning.
The in-game **AI Settings** menu controls repair retries. See the
[OpenAI adapter](AGENTIC_AI.md#openai-adapter) for model configuration and runtime
limits, and [failure behavior](AGENTIC_AI.md#failure-behavior) for retries and recovery.

**Codex-controlled players:** Choose the **Codex** controller. Codex can launch
the visible game, create a campaign, observe its player's state, issue orders,
and end turns through the local control bridge. No API key is required for this
controller. Follow the [Codex Control guide](CODEX_CONTROL.md#quick-start) for
bridge setup and the play loop.

### Spawn profiles

**Normal** gives each player a distinct home system, an owned homeworld, and four
starter units: a Shipyard, Constructor, Colonizer, and Antimatter Harvester.
The Shipyard, Constructor and Harvester start about 200 units inside the
homeworld's inhibition boundary, shortening departure for them and newly built
ships. The empty Colonizer starts near the homeworld to load population first.
There must be at least as many generated systems as players. Specified homes must
be unique, with enough unclaimed systems left for random assignments.

**Testing** supplies ships and stations across Tiny through Huge hulls, including
a carrier plus one Titan Flagship (12 units per player). Unassigned players share Sol, or the first available system; specified
homes may also be shared. Testing designs become buildable only after a Testing
campaign starts. Starting Normal, loading a save, or returning to the main menu
removes them from the construction catalogue while preserving custom designs.
Loading a Testing save keeps existing ships but uses the normal catalogue; see
[Testing campaign saves](SAVE_FORMAT.md#testing-campaign-catalogue) for unfinished builds.

Both profiles choose unowned colonizable planets without changing their types.
If none is available, setup creates a Terran world in an empty noncentral sector;
without such a sector, setup fails. Starting population is capped to the world's
capacity. In Starting Economy, click **Population capped separately per home**
to switch to **Equal population for all**. Everyone then starts at the lower of
the requested population and the smallest assigned homeworld capacity. Terrain,
growth rates and neighboring worlds remain unchanged. For paired comparisons
swap specified home systems on the same map. A failed start leaves the current campaign and map preview intact.

### Setup limits

| Setting | Accepted values |
|---|---|
| Players / systems | 2–6 players; 2–30 systems |
| System radii | Integer minimum and maximum in 3–12; minimum ≤ maximum |
| Inter-system distances | Finite, positive minimum and maximum; minimum < maximum |
| Wormhole density | 0–100% in the wizard; 0–1 in the control interface |
| Starting resources / population | Finite non-negative resources; non-negative integer population |
| Player names | Trimmed, 1–80 characters, unique ignoring case, no control characters |
| Colors | Three integer RGB channels in 0–255; repeated colors are allowed |
| Teams | Positive integer IDs; at least two distinct teams |
| AI settings | Low, Medium or High reasoning; 1–5 repair retries |

Home assignments must refer to generated systems; blank/Random means unassigned.
These limits apply to new campaigns. Loading uses the separate
[save validation rules](SAVE_FORMAT.md#transactional-load).

## Controls and views

| Input | Action |
|---|---|
| Left click | Select a unit, solid body, or destination. Click again to cycle through visible units at the same position. |
| Shift + left click | Add or remove a unit from the selection |
| Left drag | Box-select units |
| Right click | Open contextual actions or issue a direct command |
| Shift + order | Queue behind existing explicit orders |
| Middle drag / arrow keys | Pan the Galaxy, System or Sector camera |
| Mouse wheel | Zoom the Galaxy, System or Sector camera toward the cursor |
| G / S | Switch to Galaxy / System View |
| R | Reset Galaxy camera to fitted overview (Galaxy View) |
| E | End Turn |
| Enter during turn playback | Skip the remaining animation |
| Esc | Open the in-game menu, cancel targeting, or deselect |

When a selection change leaves one unit selected, its sidebar opens on **Basic Info**.

All three maps have a black background. The panels, active tab, turn label and
**End Turn** button follow the active player's color. The square beside the
turn number shows the exact color. Playback keeps the departing player's
colors until the sequence ends.

**Galaxy View** shows known systems, wormhole links, disclosed home-system faction markers,
and a faint tactical grid framed by a subtle coordinate boundary.
Shared homes have concentric markers. **System View** shows sector hexes, bodies,
routes and fog of war. Hexes within sensor range are black. Dark gray shading marks
hexes outside long-range coverage. A red-tinted hex indicates a radar return. It
reveals neither the number of ships nor whether the signal is a Ghost Fleet decoy.
Newly opened systems fit the available map area. Unit icons fit inside their hex and leave space
around solid bodies. Crowded hexes use smaller icons and a **+N** badge for additional
visible units. A **+** marks additional units when space is too tight for the count.
**Sector View** shows individual units, weapon ranges, minefields, hyperspace
inhibition fields, tactical movement, and a circular-clipped tactical grid.
Sector icons retain a minimum on-screen size when zoomed out so units,
construction sites, deployables, minefields, and solid bodies remain visible.
Ship triangles, station squares and three-triangle wings use faction colors. Hull
dots show size when they fit. Brackets mark the selection. The selected ship's
short-range sensor boundary is solid blue-green and weapon ranges are dashed
orange. The active movement course is cyan, with ticks for successive turns.

At 1.5× zoom and above, names move into free space around contacts. Selected
and hovered units get priority. A short line can connect an offset name to its
symbol. If the area is crowded, some names disappear. Hover over the symbol or
select it to read the name in the sidebar. Click the symbol itself to select it.
Construction labels include build turns, and their progress bars remain visible
at every zoom level.
All three views have independent zoom and pan controls. Middle-click a system in
Galaxy View to enter it. Middle-click a hex in System View to inspect its individual
units in Sector View. Drag with the middle button to pan.
Galaxy markers, rings, tactical grid lines and links scale with zoom while text labels stay the same size.
The galaxy camera is retained across view switches and turns, and resets to the
fitted overview when starting or loading a campaign. Camera positions are not saved.
In Galaxy View, click **Reset View** in the top bar or press `R` to restore the
fitted overview at any time.
During an automated turn, a neutral dashboard replaces the map and blocks map
and HUD controls. Built-in AI turns show the player, round, model, reasoning
effort, live elapsed timers, and phases: scheduled, preparing the observation,
requesting a plan, checking/applying orders, and resolving the turn. Repairs show
their retry number; cancellation and failures have their own status.

Each completed request reports its duration and available input, output, total,
cached/uncached input and reasoning-token counts. The request history includes
repairs, and reported totals mark missing data as partial. Token counts arrive
after each response; unavailable statistics show a dash. Cached input and
reasoning output are parts of the input and output counts, respectively.
AI plans, orders, messages and memory remain private.

After resolution, a completion summary stays visible for two seconds. Press
**Enter** to dismiss it immediately; this does not end the next player's turn or
acknowledge their briefing. The next built-in AI request waits until the summary
closes. Defeat notices take priority, and an ended campaign replaces the summary.
If the built-in AI stops with an error, press **E** to skip its turn. Codex turns
show **Waiting for Codex**; external inference statistics are unavailable.
The New Game map preview remains fitted and static.
Selected objects have corner brackets using their disclosed owner's faction color.
Enemy home-system markers appear only while the associated homeworld is currently
inside shared sensor coverage; the setup preview retains its assignment markers.

Inspect non-solid bodies—fields, nebulae and storms—through their hex sidebar.
Clicking inside these regions remains available for movement and targeting.
Their boundary circles show the affected area. The hex sidebar groups sector
contents into **Wormholes**, **Celestial Bodies**, **Resource Bodies**,
**Environment**, **Units** (split into **Ships** and **Stations**),
**Submerged Ships** (friendly vessels hidden in a gas giant), **Construction
Sites**, **Deployables**, and **Minefields**, omitting empty sections.

Body sidebars show compact effect summaries: green for benefits, amber for
restrictions, red for damage or fuel drain, and neutral text for geometry and
facts. Expand **Full rules** below the body's information and actions for exact
timing, stacking, and exceptions. Active Catalyst summaries identify the patch
owner and affected allies or enemies relative to that owner. Expansion is
remembered per body and campaign during the application session, not in saves.

### Turn playback

After **End Turn**, each human watches the visible results of their own actions
before handing over to the next player. The camera keeps its position and zoom.
Events outside the view add no delay. Press **Enter** to skip the rest of the
sequence. This leaves the next notice, briefing and turn untouched.

| View | What you see |
|---|---|
| Sector | Fading trails follow actual ship paths. Portals contract at departure and expand at arrival. A tractor line leads to the visible tug. |
| System | Hexes pulse as ships move or fire. Symbols mark major events and the sidebar identifies the affected hex. |
| Galaxy | Symbols mark affected stars. The sidebar lists outcomes by system. Wormholes show departure and arrival separately. |

Ordinary moves share one second. A volley takes 0.8 seconds regardless of fleet
size. A short glow marks engines, portals, firing points and impacts. A hit from
an unseen source lights the target without showing a firing point or bearing.
Mass drivers throw fragments, missiles produce shock waves and beams light
up their point of contact. Guardian Link redirects damage at impact. A destroyed
ship explodes once, after its last visible hit. A ship lost to mines never fires
a later volley.

Watch for Titan abilities before movement, tractor pulls after travel, flak
and environmental damage before firing, and planetary actions afterward.
Sensors still limit what you see. A hidden attacker can damage a visible ship
without giving away its location.

**Planetary actions.** Bombardment takes 0.8 seconds when visible. Landings
share a further 0.6 seconds. A flag and a change of ownership mark a capture.
A shield means the defenders held. The result appears when the troops land.
The first delivery to an unowned body establishes a colony. Later deliveries
to that colony leave its ring in place.

**Construction.** A completed ship or station replaces its scaffold at the
build site. A wing symbol at a carrier means a wing is ready in the bay.

**Abilities.** Ion Bolt arcs to a disabled ship. Capture Unit changes its
allegiance after boarding. Missile Batteries fan out together. Cluster Warhead
produces one blast and highlights visible hits. A Siege Lance charge precedes
a shot on a later owner turn, provided the charge survives. Aegis Field expands
around the Titan. Deep Scan highlights the chosen sector. Scan for Minefields
marks only new discoveries. “Scan complete” means the sweep revealed nothing new.

When a ship acts while you issue orders, you can keep giving commands during
the effect. This includes Microjump, launching, docking and gas giant entry
or exit. A queued action waits until it executes. Effects play once.
AI and Codex turns keep their dashboards.

### Turn-start briefing

The briefing also shows current ship, station and wing construction progress in
owner turns. Current travel appears in the ship's order sidebar and briefing: leaving an
inhibition field, drive recharge, approach, or waiting for antimatter. The next
waypoint, sector jump or wormhole crossing shows its sector and estimated time
at current speed or recharge, alongside the estimate for the full journey. Remaining
travel estimates use current equipment and known terrain, assuming enough fuel
and unchanged conditions. Loading, mission actions and later queued orders add
time. Preserve advancing work unless a replacement is worth the lost progress.
Arrival estimates exclude recharge after the final jump and overlap recharge
with sublight travel; fuel-service reserves retain their separate safety margin.

A scrollable briefing opens at the start of each human turn according to
**Settings → Turn summary mode**, available from the main and in-game menus:

| Mode | Automatic display |
|---|---|
| Always show turn summary | Every human turn, including quiet and economy-only turns |
| Automatic (default) | When significant events occurred or an owned ship is newly very low on antimatter |
| Do not show turn summary | Never opens automatically; manual access remains available |

Choose **Apply** to save the preference for all human players and campaigns,
including after restarting. Changes affect subsequent turn starts and campaign
loads without immediately opening a report. **Cancel**, **Esc**, or **X** discards
pending changes. If saving fails, the previous preference remains active and the
dialog stays open with an error.

The report's window begins immediately before the previous **End Turn** resolves
and ends after the next turn's opening effects. Immediate fortification upgrades
issued during planning carry forward into that report. On a player's first turn,
the briefing covers events since campaign setup and omits starting ships and colonies.

The briefing groups combat and hazards, **Friendly and allied losses**,
**Enemy losses**, captures, your completed
construction/refits/colonies, failed or involuntarily cancelled orders, fuel and
upkeep problems, new contacts and explored sectors, revealed mines, authorized
intelligence outcomes, and incoming-message counts by sender. Combat and sensor
discoveries include shared allied information. Production, orders and economy
remain personal. Repeated hits are aggregated; ordinary movement, successful
support orders, voluntary cancellations and normal temporary-unit expiration are
omitted. The economy footer shows changes in credits, metal, crystal and total
colony population since End Turn. From the second recorded opening, a second
line for each balance includes planning expenses and immediate population loads.

A surviving owned unit that finishes its orders and becomes idle appears once
in the next briefing. It stays quiet on later turns until it finishes new work.

Fuel-blocked movement reports entry into the wait, a different fuel/storage
problem, and recovery. An unchanged wait stays visible in current journey progress
without repeating a significant briefing event, including after saving/loading.

**Very low antimatter** lists your deployed ships and strikecraft with working
tanks at 10% capacity or below, including idle ships. Each row shows the unit's
name, ID, sector, and current and maximum AM. The list updates whenever you open
the briefing. Automatic mode alerts when a ship first appears on the list at an
owner-turn start. A ship that stays on the list at consecutive turn starts stays
quiet. Starting a turn above 10% re-arms its alert.

Use **Continue**, **Esc**, or **X** to acknowledge the report. Game controls are
blocked while it is open. **Open Comms** closes the briefing and opens conversations;
acknowledgement alone does not mark messages read. Comms no longer opens automatically
at turn start. **Esc → Turn Summary** reopens the current report in every mode,
even on quiet turns.

Reports retain what you could know when an event happened, including names,
sectors and the owners of units mentioned in combat or losses. They do not expose hidden attackers, covert equipment or
undiscovered agents. Anonymous radar presence has no identity or count, and a
vanished contact is not a confirmed loss. Historical contacts are not necessarily
currently visible or valid targets.

The event and economy recap remains fixed throughout the turn, including after
loading. Acknowledged reports are available from **Esc → Turn Summary** after a
load. Collections and historical reports retain at most 128 entries and 32,000
serialized characters, prioritizing losses and failures and stating omitted counts
if necessary.

## Economy and logistics

The bottom bar shows total population across all colonies you own. Click
**Credits** for a scrollable popup with each colony's income and any included
moon bonus, active habitat bonuses, and individual unit upkeep for the next
income phase.

Press **E** or **End Turn** when finished issuing orders. The hot-seat sequence
resolves the active player's movement, mine contacts, income, upkeep, growth and
combat before advancing to the next player. A faction is defeated once it has
neither surviving units nor owned colonies. A defeat screen appears at the turn
handoff, and the faction's later turns are skipped. Docked and submerged ships
still count as surviving units.

| Resource | Source and use |
|---|---|
| Credits | Colony taxes, moon bonuses, active Civilian Habitats and trade. Pay for construction, equipment, upkeep and operations. |
| Metal | Mine Metal Asteroids and unload at a Metal Refinery; passive colony yields and salvage also supply construction, equipment installation and fortifications |
| Crystal | Mine Comets and unload at a Crystal Refinery; passive colony yields and salvage also supply construction, equipment installation and fortifications |
| Antimatter (AM) | Per-ship fuel for movement and equipment; harvest near stars or inside hydrogen nebulae, then transfer to other ships |

### Industrial resources

Credits, metal and crystal are empire-wide stockpiles. Raw mined cargo becomes
spendable only after unloading at the corresponding refinery. Default starts give
20,000 credits, 1,000 metal and 500 crystal; custom setup values take precedence.
Starter units are free. Every system contains both mineral sources. Ships still need suitable routes to access them.

All three resources are mandatory and paid together. Credit prices and build times
are independent of material prices. For hull capacity `H` and installed hull usage `U`:

| Industrial activity | Metal | Crystal | Payment |
|---|---:|---:|---|
| Construct a ship, station or wing | `ceil(H / 2 + U)` | `ceil(U / 2)` | When work starts |
| Install equipment occupying `u` hull | `ceil(u)` | `ceil(u / 2)` | When work starts |
| Upgrade fortifications to level `L` | `25 × L` | `5 × L` | Immediately |
| Remove equipment | Recover 50% of its installation material valuation | Same | Successful completion |
| Dismantle a unit | Recover 50% of its build valuation × remaining hull-HP fraction | Same | Successful completion |

Salvage retains fractional amounts and also returns the existing credit salvage.
A dedicated stationary refinery with supporting fuel storage, sensors or defenses
costs 5 units of its own mineral and zero of the other. On a mixed-purpose design,
each refinery contributes 5 matching minerals in place of its normal equipment
materials. Installing a refinery consumes the same 5 matching minerals. Each
refinery adds 600 credits to the usual hull-based price. Identical hull usage
costs the same materials regardless of weapon or defense type.
Repairs, wing replenishment, upkeep, recruitment and abilities have no mineral charge.
Each construction progress turn costs the builder or strikecraft bay 1 AM. Repairs
and wing replenishment cost the worker 0.25 AM per HP restored. Paid jobs wait when
the worker lacks fuel and resume after resupply.
There is no credit substitution for missing minerals.

Queued and approaching construction reserve the full three-resource price in the
command validation budget. Reservations do not remove stockpiles or protect them
from later operating costs; work rechecks actual balances when it starts. Failed
payment charges nothing. Cancellation releases unpaid reservations; eligible paid
construction/refit refunds return all recorded resources once to the original payer.

### Antimatter logistics

Every unit with functional Antimatter Storage can donate or receive fuel. **Give Antimatter** moves the donor toward the recipient; **Take Antimatter** moves the recipient toward the donor without changing the donor's orders or stance. Both work with owned/allied ships and stations, within 200 units in the same sector, at up to 25 AM per acting unit's owner turn. They conserve fuel and finish when the recipient fills, the donor empties, or an optional positive `amount` cap is reached. Shift queues either order. Standalone manual transfers may empty harvesters; Continuous Resupply retains its 60 AM reserve, and queuing Continuous Resupply or Continuous Antimatter Transport directly behind Give Antimatter automatically retains the fuel needed to reach that route's source. Harvesters remain necessary for stellar and hydrogen-nebula collection.

Select a ship or station with a functional tank and choose **Resupply Nearby**
from its context menu or an empty sector position. It stays in place and shares
fuel among all owned and allied units within 200 units, up to 25 AM per recipient
each owner turn. It waits for fuel or demand and continues until cancelled.

For unattended deliveries, harvesters and transports both offer **Automatic** and
**Manual** destinations. Sources always remain explicitly selected:

- Select harvesters, right-click a star or hydrogen nebula, and open **Resupply
  (continuously)...**. The clicked body is the fixed harvest source; destination
  defaults to Automatic. By default, harvesters fill their tanks at the source and retain
  **60 AM** when donating. When a manual depot fills, they return to harvest and
  wait at their source until that depot needs fuel again.
- Select one mobile transporter and open **Continuous Antimatter Transport...**
  on a friendly depot. The clicked unit starts selected as Source; destination
  defaults to Manual and starts unselected. Transports load to capacity, or depart
  partially loaded after their source empties when they can cover travel, reserve
  their return fuel, and deliver positive cargo. A full manual depot causes waiting
  in the current phase until space becomes available.

**Automatic** chooses the nearest eligible **owned** unit galaxy-wide, excluding
the actor and the transport source. Proximity uses local distance, sector distance,
and wormhole distance, with unit ID breaking ties. Unreachable or unaffordable
recipients are skipped. Recipients must be alive, deployed, outside gas-giant
atmospheres, and have functional storage with spare capacity. Non-urgent units at
or above 90% tank missing less than one transfer (`25 AM`) are skipped as trivial
top-offs to avoid self-feeding escort or 1–2 AM drip loops; once selected, a
recipient is still filled to capacity. A route keeps its chosen recipient while
the delivery is viable, subject to the overlap and urgency rules below. Routes
can serve several recipients per load, returning to their source when no
productive delivery remains and retrying each owner turn. Automatic routes can
be started even when nobody currently needs fuel.

Automatic routes skip recipients already covered by another supplier you own.
A Manual or Automatic continuous route covers its recipient while traveling to
it or transferring fuel, as long as the supplier can still deliver fuel and keep
its return reserve. Loading, returning and queued routes leave recipients available.
If deliveries overlap, a viable Manual leg takes priority. If only Automatic legs
overlap, the supplier with the lowest unit ID keeps the delivery.

**Priority: Fuel service urgency** optionally serves active equipment/support with
the fewest remaining owner turns of fuel first, including maintaining or fuel-starved
wormhole stabilizers and destabilizers, active or stalled construction and strikecraft
bay production/replenishment, and movement-stalled ships. Distance and unit ID break ties. Idle depots follow active
services. A newly more urgent eligible recipient can interrupt an automatic
delivery. **Nearest** is the default. Manual destinations stay pinned regardless
of priority.

**Depart at** selects 25%, 50%, 75% or 100% tank in the route dialog. The control
interface accepts any fraction above zero through one as `minimum_load_fraction`.
100% is the default; lower thresholds allow earlier partial deliveries only when
the load also covers the full travel/return reserve and positive delivery cargo.

**Manual** pins one owned or allied recipient by unit ID and follows its current
position. Destroyed, hostile, docked, submerged, or storage-inoperable destinations
fail the order with a reason; they are never silently replaced. Source loss and
actor capability failures also fail the order. Stop either mode with Cancel Orders;
work queued behind these continuous orders waits until they end.

Use **Start route**, **Queue route**, or **Cancel** in the dialog. Manual unit
pickers have independent System and Hex filters and a live case-insensitive search
by partial name or ID (with or without `#`). Choose a system to enable its Hex
filter. Changing filters clears a selection that no longer matches. Automatic mode
disables destination pickers; their filters do not limit the automatic search.
**Swap source and destination** exchanges units and filters only for manual
transports with two distinct eligible endpoints. Filters reset when the window opens.

Journey estimates account for operational engines/hyperdrive, wormhole topology,
collision detours, terrain drag, and active equipment consumption. Transport legs
reserve `ceil(1.25 × estimated AM) + 10` when travel costs fuel, otherwise zero;
equipment upkeep is also retained for the delivery turn. Each new automatic delivery
is checked from the ship's current position. Future harvesting and multiplication
never finance an estimate. Invalid manual routes or insufficient tank capacity fail;
temporary shortages wait. The sidebar shows source, destination mode, configured or
active recipient, phase, waiting reason, and reserve. Harvesters retain their fixed
60 AM reserve; they do not use the transporter's calculated return reserve.
Source-bound travel appears as **Returning to source**, with its return reason
separate from a wait. Loading/harvesting and any remaining wait appear after arrival.

| Logistics design | Hull | AM capacity | Hull used | Credits | Build turns |
|---|---|---:|---:|---:|---:|
| Antimatter Harvester | Medium | 300 | 48.25/50 | 1948 | 20 |
| Local Antimatter Harvester | Medium | 300 | 41.5/50 | 1745 | 18 |
| Antimatter Transporter | Medium | 600 | 49/50 | 1970 | 20 |
| Local Antimatter Transporter | Medium | 600 | 41.5/50 | 1745 | 18 |
| Antimatter Storage Station | Large | 1600 | 90/100 | 3700 | 29 |
| Antimatter Cache Station | **Small** | **460** | 25/25 | 1000 | 12 |

The Antimatter Harvester and Antimatter Transporter have five-hex Advanced
Hyperdrives and base speeds of 175 and 100, respectively. Both local variants have
speed 150, five-hex Basic Hyperdrives for travel within one system, and the default
200-unit short-range coverage. The two storage stations are stationary. All these
designs start with full tanks when built.

The built-in Colonizer has a base speed of 175 and the Small Mining Ship 145.
Faster engines use more antimatter per movement turn.

**Continuous Mine** fills cargo, unloads at a compatible refinery and repeats.
Its root progress and sidebar identify approaching the mine, mining, waiting for
a refinery, delivering, or unloading; show raw cargo and capacity; and name the
selected or next compatible reachable owned refinery. When cargo fills before a
compatible reachable refinery exists, the miner waits in `waiting_for_refinery`
(naming the required metal/crystal type) and resumes delivery automatically once
one becomes available. Raw cargo becomes spendable only after delivery.
**Continuous Resupply** alternates harvesting at a star or hydrogen nebula and
refueling automatically chosen owned ships or one manually chosen owned/allied depot. **Continuous Trade** travels between active Civilian Habitats in
different sectors; payout scales with distance. A Trade Module requires Engines.

Colony ships settle habitable planets, moons and colonizable asteroids, or load
population from your colonies. Choose **Load Colonists…** and enter an amount,
then issue or queue the order. Exports leave at least 5 population or 20% of the
world's capacity rounded up, whichever is larger. The ship checks the reserve
and cargo space again on arrival. See [planetary traits](#planetary-traits)
for growth and passive yields. Each populated colony supports `max(1, floor(population / 25))`
modules of each kind: one at 25 population, two at 50. Civilian Habitats use their
owner's colony capacity and provide 12 credits/turn each while active. Colonies
earn 0.5 credits per population each owner turn. Orbital Defense shares capacity
across allied colonies and installations, providing its
[equipment bonuses](#component-catalogue) to allies in range.

Each populated, colonizable planet earns 20% of its base population tax per
populated moon of the same owner exactly one hex away in the same system. The
bonuses add together, and a moon contributes to every eligible planet it
borders. A planet with 40 credits in base tax earns another 16 credits from
two qualifying moons. Moons also earn their own population tax.

The bonus uses current ownership and population at the planet owner's income
phase. A colony established before that phase can contribute to the upcoming
payout. Captures and colonization that resolves later in End Turn first affect
the owner's following payout.

## Ships and construction

### Unit Designer

Click **Unit Editor** beside **Comms** in any strategic view. Choose a hull,
configure equipment and save a design to make it available for construction.
Custom designs use a separate [user-data library](#custom-design-storage) and are
available to human players only; automated players use public built-in designs.
The Designer and retrofit editor enforce the same complete equipment rules.
Turret damage and range must be finite and nonnegative; cooldown must be a
nonnegative integer. Editable fixed component hull costs must also be nonnegative.
Zero values are allowed where the equipment minimum permits them; fractional values
remain legal for numeric fields that do not require integers. Integer fields accept
whole-number text (for example, `2`, not `2.0` or `2e0`).

Invalid text stays in its field, marked with a red border and an explanatory tooltip.
The Design Summary lists affected components, fields and accepted values as you edit.
Correcting a field clears its error. Save Design and Save as New remain disabled until
the draft and complete equipment configuration are valid. Invalid settings still block
saving when their component is turned off; its details remain accessible for correction.
Switching component panels or dismissing help preserves the current draft. Closing
the Designer discards unsaved edits without prompting. Each opening starts with a
blank name, Medium hull, Antimatter Storage enabled, and no turrets or abilities.
Saved designs remain available to load. Loading a different design replaces the
draft and resets the unadded turret's numeric fields.

Previews use the last valid numeric values while a field is invalid. Values that
overflow cost calculations show an unavailable preview. Over-capacity designs show
**Over by X hull**, including fractional excess. Changing hulls rechecks the antimatter
minimum without increasing the entered capacity; wing long-range Sensors remain locked
to zero. Turrets enter the design only through **Add Turret**. Invalid turret drafts
block that action and saving until corrected.
The Design Summary warns when an armed ship or station has no Antimatter Storage.

The retrofit editor uses the same numeric feedback and keeps confirmation disabled
for invalid input. Saving and refitting recheck the draft before publishing or charging,
so rejected actions preserve existing designs, equipment and credits.

Click **?** beside a component or ability toggle in the Unit Editor to read its
description and key rules, including requirements and costs. Help is available
even when that equipment cannot currently be selected. The dialog also covers
Counter-Intelligence. Scroll to read longer entries; use **Close**, the window's
**X**, or **Esc** to return to the unchanged design. While help is open, editor
controls and game actions are blocked; **Esc** dismisses help before the editor.

### Hull sizes

Hull capacity is the budget for installed equipment. Minimum AM applies when
Antimatter Storage is equipped; it does not require every design to carry a tank.

| Hull | Capacity | Base HP | Minimum AM storage | Base credits | Base build turns |
|---|---|---|---|---|---|
| `STRIKECRAFT_WING` | 7 | 30 | 40 | 50 | 1 |
| `TINY` | 10 | 20 | 60 | 100 | 3 |
| `SMALL` | 25 | 50 | 80 | 250 | 6 |
| `MEDIUM` | 50 | 100 | 100 | 500 | 10 |
| `LARGE` | 100 | 200 | 150 | 1000 | 15 |
| `HUGE` | 200 | 400 | 200 | 2000 | 20 |
| `TITAN` | 800 | 1600 | 1000 | 20000 | 60 |

- Build credits = base credits + `round(used hull × 30)`.
- Build metal = `ceil(capacity / 2 + used hull)`; crystal = `ceil(used hull / 2)`.
- Build turns = base turns + `round(used hull / capacity × base turns)`.
- Upkeep = `0.01 × used hull` credits/turn; strikecraft wings are exempt. Titan upkeep = `50 + 0.1 x used hull`.

### Component catalogue

<!-- BEGIN GENERATED: components -->
The Unit Designer provides **29 selectable component rows**. Commander is always present.

| # | Component Key | Label | Cost Type | Default Cost |
| --- | --- | --- | --- | --- |
| 1 | `has_titan_component` | Titan Core | Dynamic | 100.0 |
| 2 | `has_engine` | Engines | Dynamic | 5.0 |
| 3 | `has_antimatter_storage` | Antimatter Storage | Dynamic | 5.0 |
| 4 | `has_antimatter_harvester` | Antimatter Harvester | Fixed | 15.0 |
| 5 | `has_hyperdrive` | Hyperdrive | Dynamic | 5.0 |
| 6 | `has_weapon_bays` | Weapons | Dynamic | 10.0 |
| 7 | `has_defenses` | Defenses | Dynamic | 10.0 |
| 8 | `has_constructor_component` | Constructor | Fixed | 15.0 |
| 9 | `has_repair_component` | Repair | Dynamic | 15.0 |
| 10 | `has_colony_component` | Colony | Fixed | 10.0 |
| 11 | `has_civilian_habitat_component` | Civilian Habitat | Fixed | 15.0 |
| 12 | `has_orbital_defense_component` | Orbital Defense | Fixed | 20.0 |
| 13 | `has_trade_component` | Trade Module | Fixed | 10.0 |
| 14 | `has_mining_component` | Mining | Dynamic | 10.0 |
| 15 | `has_metal_refinery_component` | Metal Refinery | Fixed | 20.0 |
| 16 | `has_crystal_refinery_component` | Crystal Refinery | Fixed | 20.0 |
| 17 | `has_hangar` | Hangar | Dynamic | 20.0 |
| 18 | `has_strikecraft_bay` | Strikecraft Bay | Dynamic | 15.0 |
| 19 | `has_inhibitor` | Inhibitor Field | Dynamic | 2.0 |
| 20 | `has_wormhole_stabilizer_component` | Wormhole Stabilizer | Fixed | 15.0 |
| 21 | `has_wormhole_destabilizer_component` | Wormhole Destabilizer | Fixed | 15.0 |
| 22 | `has_ability_component` | Abilities | Dynamic | 10.0 |
| 23 | `has_sensors` | Sensors | Dynamic | 2.0 |
| 24 | `has_minelayer_component` | Minelayer | Fixed | 15.0 |
| 25 | `has_troop_transport_component` | Troop Transport | Dynamic | 20.0 |
| 26 | `has_siege_battery_component` | Siege Battery | Fixed | 20.0 |
| 27 | `has_marines_component` | Marines | Dynamic | 10.0 |
| 28 | `has_cloaking_device` | Cloaking Device | Dynamic | 10.0 |
| 29 | `has_intelligence_component` | Intelligence | Dynamic | 10.0 |
<!-- END GENERATED: components -->

Unless an exception is listed below, utility components require **Small or larger**
hulls. Dynamic costs follow configured performance; fixed costs appear in the table.

- **Engines:** All hulls. Cost is `speed / 20 × hull multiplier`: Wing 0.2,
  Tiny 0.6, Small 0.8, Medium 1, Large 1.5, Huge 2, Titan 4. Wing engines therefore provide
  100 base speed per hull point. XP, sabotage and abilities modify that base speed.
- **Antimatter Storage:** All hulls. Capacity determines cost and must meet the
  hull-specific minimum above. **Antimatter Harvester** collects fuel from stars
  and hydrogen nebulae.
- **Hyperdrive:** Basic requires Tiny or larger and permits intra-system hex
  jumps. Advanced requires Small or larger and also traverses wormholes.
  Wings cannot equip either type.
- **Weapons / Defenses:** All hulls. Weapon cost depends on turret count, damage,
  range and cooldown; defense cost depends on Armor, Shields and Point Defense.
- **Constructor:** Builds Tiny through Titan ships and stations and refits
  friendly/allied units. Wings are produced only by Strikecraft Bays.
- **Repair:** Cost scales with repair rate; restores friendly/allied ships.
- **Colony:** Colonizes habitable bodies and loads population from allied colonies.
- **Civilian Habitat:** Generates income when supported by its owner's populated colony.
- A supported **Orbital Defense** module's default aura grants +25% weapon damage
  and +25% defense mitigation to friendly and allied ships within 750 units in the
  same sector. Overlapping auras stack additively.
- **Trade Module:** Requires Engines; earns income between active habitats in
  different sectors.
- **Mining:** Tiny or larger; cost scales with mining rate and cargo capacity.
  **Metal Refinery / Crystal Refinery** process the corresponding mined cargo.
- **Hangar:** Large or larger only; cost scales with slots. Carries Tiny vessels,
  not strikecraft wings.
- **Strikecraft Bay:** Medium or larger; cost scales with wing slots. Builds,
  carries and replenishes built-in Fighter-role and Bomber-role wing designs.
- **Inhibitor Field:** Medium or larger. Cost is `radius / 50` hull; active fuel
  consumption is `radius × 0.01` AM per owner turn. The field must fit inside the
  sector and cannot overlap any natural or artificial inhibition zone.
  Insufficient fuel deactivates it.
- **Abilities:** Cost scales with equipped abilities; prerequisites must also be installed.
- **Sensors:** All hulls. Cost scales with short-range radius and long-range hex
  coverage. Designs with Sensors enabled and field refits require a base short-range
  radius of at least **200.0 logical units**. Sabotage and environmental effects can
  reduce the effective radius below this minimum. Disabled Sensors settings retain
  a nonnegative radius requirement. Wings must have zero long-range coverage.
- **Minelayer:** Deploys anti-ship or anti-strikecraft minefields.
- **Troop Transport:** Medium or larger mobile hull with Engines and Antimatter Storage. Configurable integer capacity costs 0.5 hull per troop; default 40 troops / 20 hull. Newly built transports are empty.
- **Siege Battery:** Same hull and equipment prerequisites; fixed 20 hull, 1,000 surface range, 10 defense damage for 10 AM per volley.
- **Marines:** Tiny or larger; cost scales with marine count and enables boarding.
- **Cloaking Device:** Basic requires Tiny or larger: 10 hull, 300 build credits,
  5 AM/turn to hide the ship from long-range sensors. Advanced requires Small or
  larger and extends that protection to allies within radius `R`: `R / (500/30)`
  hull, `hull × 30` build credits, and `R × 0.04` AM/turn.
- **Intelligence:** 10 hull for the first agent and 5 per additional agent.
  Counter-Intelligence adds 10 hull / 300 build credits and enables sweeps and elimination.

Destroyed Engines, or Engines with no positive effective speed, prevent sublight
movement until repaired. An operational Hyperdrive can still perform jumps.

### Built-in unit catalog

Constructors can build ordinary ships and stations from the catalogue below.
Select a Constructor, right-click a location, and choose **Construct...**. Each
row shows the design's hull size, name and price in credits, metal and crystal.
Search by name, role or ability and filter by category, hull, unit kind or price.
Select a design to read its summary and any role tags, then scroll through its
hull and construction costs, movement, fuel, sensors, weapons, defenses, support
equipment and abilities.
The specifications show installed components, their hull usage and settings, and
the effects, requirements and costs of equipped abilities.

**Build** replaces current orders and closes the catalogue. **Queue after existing
orders** appends one build per selected builder and also closes the catalogue. These
buttons work independently of Shift. Queued builds reserve resources and pay when
they start; idle builders start immediately. Multiple builders show their combined
credit, metal and crystal price. The window title shows the construction site.
The details panel shows any Build or Queue restrictions with the price, accounting
for existing reservations and refunds from work replaced by Build.

The Escort Carrier has two wing slots. The Large Strikecraft Carrier has four
and can coordinate bomber strikes with **Attack Run**. The Fleet Carrier has
eight and adds **Evasive Formation** and **Emergency Recovery**.

Wings are produced in Strikecraft Bays aboard mobile carriers and strikecraft
stations and are not listed in the Constructor catalogue. Each bay slot has its
own future wing design and optional
**Turret type** and **Defense type** overrides. In the component panel, choose
**Slot N: Select Production…** to inspect and configure that slot. Its status shows
whether it is empty, building, docked or launched, alongside the current wing and
its separately configured future production.

The bay sidebar groups each wing, its condition, production and available
actions under its slot. Bay-wide launch and production controls sit above
the slots.

The picker shows each wing's summary and the same grouped specifications, including
its combat role, effective weapon ranges and fractional defenses. Turret choices
are Mass Driver, Beam or Missile. Defense choices are Armor, Shields or Point
Defense. **Template Default** restores that
part of the design's presets. Turret overrides affect every turret; defense overrides
pool total strength into one type. Statistics, variants, role, hull use, costs and
build duration are preserved. The equipment preview updates immediately.

The picker opens with the selected slot's settings. Switching designs retains
pending override choices. **Select Production** commits the complete configuration;
Cancel, Esc or closing discards pending edits. Choose **No production** and apply
to clear that slot's design and overrides. Any existing wing remains unchanged and
can still dock, launch and replenish. Occupied-slot edits configure its replacement.
Only the slot currently building is locked; other slots remain editable.

New slots start with **Future production: None** and build nothing until explicitly
configured. Selection is free even when full, paused or short of resources. The bay
retains one shared worker and existing replenishment priority, then builds the first
affordable in all three resources, empty selected slot in ascending slot order. Unselected and unaffordable
slots are skipped. The bay pays when construction starts and reserves that slot
until completion. Launch and return retain the same assignment; loss, dismantling
or transfer frees it for the configured replacement. Incoming wings occupy the first
free unreserved slot regardless of its selected design, without changing that design.

**Pause/Resume new wings** controls the entire bay. Selecting or clearing a slot
never changes this pause state, and resuming does not select any designs. Paid work
finishes while paused. Docking and replenishment do not require a production selection.

Fighter, Interceptor and Recon Wings target enemy wings. Bomber and Long Range Bomber Wings
attack ships/stations and qualify for Attack Run. Interceptors trade firepower and
protection for speed 380. Long Range Bombers have speed 145, 292.5 effective weapon
range and a nine-turn cooldown. Recon Wings feature speed 330 and extended 1000 short-range
sensors for sector scouting. All five have 30 HP, two-turn construction, fractional
defenses and zero upkeep (Fighter, Interceptor, and Bomber Wings have 300 short-range sensors).
They have no antimatter tank or hyperdrive and travel between sectors aboard their carrier.
Production selection and replenishment never change existing wings' equipment.
Each wing uses one shared hull-HP pool to represent its condition. Bay replenishment
restores up to 10 hull HP per paid step for 35 credits, completing one turn after
the step starts.

### Strikecraft endurance and servicing

All wings have **80 owner turns outside a carrier**. The first End Turn resolution
that begins with the wing deployed counts as turn 1; other players' turns and time
spent docked do not count. At resolution 80, the wing cancels its current and queued
orders and automatically returns to its mother carrier **before movement and combat**.
It follows the carrier's current position at normal speed, holds fire, and ignores
new orders, Stop, stance changes, Attack Run and Emergency Recovery. Its selected
stance is preserved. Returning wings may still be renamed.

The return can take additional turns beyond 80 while the carrier remains reachable.
At 80 or more turns outside, a wing disappears if it cannot return: the mother
carrier is missing, destroyed, hostile, in another sector, or unavailable for docking;
the route is blocked; or disablement/equipment loss prevents return. Temporary
disablement also counts. These conditions are checked during the wing owner's turn
resolution. Orphaning never grants another 80 turns. There is no automatic adoption
or alternate-carrier selection; dock manually with another friendly carrier before
the limit to adopt it as the new mother carrier.

Every successful docking resets the counter and locks launch until the **next wing-owner
turn**. Newly built wings are already serviced and ready to launch. Servicing adds
no resource charge, ammunition inventory, hull healing or weapon-cooldown reset;
ordinary paid bay replenishment continues separately. Launch/return retain the same
slot. Wing and carrier sidebars show endurance, return availability and launch readiness.
Human, built-in AI and Codex players follow exactly the same engine rules. Briefings
report mandatory returns and endurance losses.

<!-- BEGIN GENERATED: unit-catalog -->
| Design | Category | Hull / kind | Hull used | Credits | Metal | Crystal | Turns | Upkeep | Role and operation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bomber Wing | Carriers | STRIKECRAFT_WING wing | 6.97/7 | 259 | 11 | 4 | 2 | 0.00 | Closes with ships and stations to deliver repeated strikes. A carrier can commit it to an Attack Run and recover it in a Strikecraft Bay. |
| Interceptor Wing | Carriers | STRIKECRAFT_WING wing | 6.97/7 | 259 | 11 | 4 | 2 | 0.00 | A fast-response fighter wing that rushes hostile strikecraft and screens nearby carriers. It uses a Strikecraft Bay for service and transport. |
| Recon Wing | Carriers | STRIKECRAFT_WING wing | 6.97/7 | 259 | 11 | 4 | 2 | 0.00 | A fast wing with extended tactical sensors for scouting a sector and screening its carrier. Its fighters can engage enemy wings they encounter. |
| Fighter Wing | Carriers | STRIKECRAFT_WING wing | 7.00/7 | 260 | 11 | 4 | 2 | 0.00 | A carrier-based fighter screen for intercepting enemy strikecraft around the fleet. Return it to a Strikecraft Bay for transport and replenishment. |
| Long Range Bomber Wing | Carriers | STRIKECRAFT_WING wing | 7.00/7 | 260 | 11 | 4 | 2 | 0.00 | A stand-off bomber wing for striking ships and stations with deliberate, widely spaced salvos. It qualifies for carrier Attack Run. |
| Light Strikecraft Station | Carriers | MEDIUM station | 27.70/50 | 1331 | 53 | 14 | 16 | 0.28 | A low-cost fixed base for a small wing detachment. It builds and replenishes strikecraft for local defense. |
| Medium Strikecraft Station | Carriers | MEDIUM station | 47.70/50 | 1931 | 73 | 24 | 20 | 0.48 | A fixed strikecraft base for maintaining a local patrol screen or bomber group. Its bays build and replenish wings on site. |
| Escort Carrier | Carriers | MEDIUM ship | 49.30/50 | 1979 | 75 | 25 | 20 | 0.49 | A compact mobile base that produces and replenishes wings for a patrol or escort group. Its own gun helps screen it against hostile strikecraft. |
| Large Strikecraft Station | Carriers | LARGE station | 87.20/100 | 3616 | 138 | 44 | 28 | 0.87 | A large fixed base for sustaining multiple strikecraft groups over an important sector. Its bays can support a mix of bomber and fighter production. |
| Large Strikecraft Carrier | Carriers | LARGE ship | 95.80/100 | 3874 | 146 | 48 | 29 | 0.96 | Builds and replenishes wings in four slots. Use Attack Run to coordinate bomber strikes and the mass driver to fend off enemy strikecraft. |
| Fleet Carrier | Carriers | HUGE ship | 166.60/200 | 6998 | 267 | 84 | 37 | 1.67 | A fleet command carrier that produces and replenishes wings. It coordinates bomber runs, helps individual wings evade fire and recalls them at speed. |
| Patrol Cutter | Combat | TINY ship | 9.88/10 | 396 | 15 | 5 | 6 | 0.10 | A Tiny gunboat for local patrols and convoy work. A Hangar transport can carry it to another sector. |
| Missile Platform | Combat | SMALL station | 12.40/25 | 622 | 25 | 7 | 9 | 0.12 | A compact fixed battery that covers local approaches with guided missiles. Its fire is best aimed at ships and stations. |
| Kinetic Emplacement | Combat | SMALL station | 19.93/25 | 848 | 33 | 10 | 11 | 0.20 | A compact armored gun position for protecting a local approach or convoy route. Its extended-range mass driver covers ships and stations. |
| System Defense Craft | Combat | SMALL ship | 23.20/25 | 946 | 36 | 12 | 12 | 0.23 | A compact armed patrol ship for policing trade lanes and protecting convoys. Its Basic Hyperdrive serves sectors within one system. |
| Interceptor | Combat | SMALL ship | 24.20/25 | 976 | 37 | 13 | 12 | 0.24 | A fast picket that tracks down hostile strikecraft with a specialized mass driver. Its Advanced Hyperdrive lets it redeploy with an inter-system fleet. |
| Patrol Escort | Combat | MEDIUM ship | 33.00/50 | 1490 | 58 | 17 | 17 | 0.33 | An economical armed escort for patrols and convoys. It can follow inter-system routes and engage ships or stations with its mass driver. |
| Beam Redoubt | Combat | MEDIUM station | 40.82/50 | 1725 | 66 | 21 | 18 | 0.41 | A shielded fixed position that covers approaches with a long-range beam lance. A standard beam adds fire when ships close in. |
| Beam Frigate | Combat | MEDIUM ship | 45.00/50 | 1850 | 70 | 23 | 19 | 0.45 | A shield-heavy line frigate that concentrates beam fire on ships and stations. Its own shields help it withstand comparable beam batteries. |
| Missile Frigate | Combat | MEDIUM ship | 45.00/50 | 1850 | 70 | 23 | 19 | 0.45 | A guided-missile frigate for ship and station engagements. Strong point defense helps it withstand return missile fire. |
| Kinetic Frigate | Combat | MEDIUM ship | 45.50/50 | 1865 | 71 | 23 | 19 | 0.46 | A line frigate whose paired mass drivers put steady kinetic fire on ships and stations. Its armor helps it hold up under return mass-driver fire. |
| Hazard Escort | Combat | MEDIUM ship | 48.00/50 | 1940 | 73 | 24 | 20 | 0.48 | An armed convoy escort for routes through dangerous sectors. Enable Hazard Shielding before exposure to plasma storms, debris, pulsars or black holes. |
| Siege Frigate | Combat | MEDIUM ship | 48.00/50 | 1940 | 73 | 24 | 20 | 0.48 | A dedicated bombardment ship that wears down a colony's defenses. Use it to prepare a landing for a separate troop transport. |
| Troop Transport | Combat | MEDIUM ship | 48.00/50 | 1940 | 73 | 24 | 20 | 0.48 | Carries troops for planetary invasions. Recruit at an owned colony before sending it against an enemy world. |
| Artillery Frigate | Combat | MEDIUM ship | 49.02/50 | 1971 | 75 | 25 | 20 | 0.49 | An economical mobile gun platform for long-range kinetic fire. A separate anti-strikecraft mount covers it against nearby wings. |
| Ranged Missile Frigate | Combat | MEDIUM ship | 49.02/50 | 1971 | 75 | 25 | 20 | 0.49 | A mobile missile platform for bringing stand-off fire to a small fleet. An anti-strikecraft mount gives it a close screen. |
| Flak Escort | Combat | MEDIUM ship | 49.80/50 | 1994 | 75 | 25 | 20 | 0.50 | Screens a moving fleet from hostile wings. Use Tracking Lock against a priority attacker or Flak Barrage to cover the space around the escort. |
| Artillery Battery | Combat | MEDIUM station | 49.92/50 | 1998 | 75 | 25 | 20 | 0.50 | A fixed long-range mass-driver platform for covering a perimeter or chokepoint. A separate anti-strikecraft weapon covers nearby wings. |
| Ranged Missile Battery | Combat | MEDIUM station | 49.92/50 | 1998 | 75 | 25 | 20 | 0.50 | A fixed missile battery that puts long-range guided fire over an approach. It also carries a dedicated mount for hostile strikecraft. |
| Flak Battery | Combat | MEDIUM station | 50.00/50 | 2000 | 75 | 25 | 20 | 0.50 | A fixed anti-strikecraft screen for assets and approaches. Tracking Lock focuses fire on one wing, and Flak Barrage covers nearby space. |
| Interdiction Station | Combat | MEDIUM station | 50.00/50 | 2000 | 75 | 25 | 20 | 0.50 | A fixed jump-denial post that can cover a local engagement from a prepared site. Plan fuel deliveries and room for its field, which also catches friendly jump traffic. |
| Assault Cruiser | Combat | LARGE ship | 90.17/100 | 3705 | 141 | 46 | 29 | 0.90 | A direct-assault ship with mass drivers, a beam and missiles. Its mixed battery can pressure opponents across all three defense types. |
| Lance Cruiser | Combat | LARGE ship | 90.24/100 | 3707 | 141 | 46 | 29 | 0.90 | A shielded long-range cruiser whose beam lances engage ships and stations from a distance. An anti-strikecraft mount helps it hold its firing position. |
| Railgun Cruiser | Combat | LARGE ship | 90.24/100 | 3707 | 141 | 46 | 29 | 0.90 | A long-range kinetic cruiser that concentrates railgun fire on ships or stations. Armor and an anti-strikecraft mount help protect its firing position. |
| Ranged Missile Cruiser | Combat | LARGE ship | 90.24/100 | 3707 | 141 | 46 | 29 | 0.90 | Supports a fleet from long range with guided missiles. An anti-strikecraft mount covers the cruiser against wings that reach its position. |
| Orbital Bastion | Combat | LARGE station | 95.50/100 | 3865 | 146 | 48 | 29 | 0.96 | Protects a colony sector with turrets, flak and an aura that strengthens nearby allies. It needs a friendly or allied colony with a free support slot. |
| Kinetic Battleship | Combat | HUGE ship | 183.93/200 | 7518 | 284 | 92 | 38 | 1.84 | Anchors the battle line with a heavy mass-driver battery and an anti-strikecraft screen. Adaptive Forcefield helps it weather concentrated return fire. |
| Siege Dreadnought | Combat | HUGE ship | 185.49/200 | 7565 | 286 | 93 | 39 | 1.85 | Bombards planetary defenses with a Siege Battery and supports the fleet with long-range missiles. It can also strike an area or deploy temporary missile platforms. |
| Combined Battleship | Combat | HUGE ship | 190.73/200 | 7722 | 291 | 96 | 39 | 1.91 | Anchors a fleet with kinetic, beam and missile batteries, plus anti-strikecraft mounts of all three types. Adaptive Forcefield helps it hold its position under heavy fire. |
| Interdiction Fortress | Combat | HUGE station | 194.40/200 | 7832 | 295 | 98 | 39 | 1.94 | Fortifies a clear sector with a wide jump-denial field, mines and heavy guns. Keep it supplied with fuel and leave space for its field, which also blocks friendly jumps. |
| Artillery Dreadnought | Combat | HUGE ship | 194.93/200 | 7848 | 295 | 98 | 39 | 1.95 | Delivers fleet-scale bombardment with long-range kinetic, beam and missile batteries. An anti-strikecraft screen helps it keep firing under wing attack. |
| Titan Citadel | Combat | TITAN station | 700.40/800 | 41012 | 1101 | 351 | 113 | 120.04 | A fixed Titan that anchors a fortified sector with heavy guns, wing production and strategic defenses. Keep it fueled and place its inhibition field clear of nearby fields and boundaries. |
| Titan Flagship | Combat | TITAN ship | 744.80/800 | 42344 | 1145 | 373 | 116 | 124.48 | A mobile Titan that leads fleet redeployments with Fleet Jump and protects allies with strategic powers. It also carries heavy guns, wings and repair equipment. |
| Mining Drone | Economy | TINY ship | 9.78/10 | 393 | 15 | 5 | 6 | 0.10 | A Tiny miner for deposits in its current sector. A Hangar transport can move it to another mining site, and a matching refinery turns its cargo into usable resources. |
| Civilian Habitat | Economy | SMALL station | 24.00/25 | 970 | 37 | 12 | 12 | 0.24 | Adds income when supported by a populated colony of your own in the same sector. An active habitat also gives freighters a trade destination. |
| Small Mining Ship | Economy | SMALL ship | 25.00/25 | 1000 | 38 | 13 | 12 | 0.25 | A miner for local asteroid and comet routes. Its Basic Hyperdrive lets it haul raw metal or crystal to the matching refinery within the system. |
| Colonizer | Economy | MEDIUM ship | 36.12/50 | 1584 | 62 | 19 | 17 | 0.36 | Carries colonists to habitable planets, moons and asteroids to establish settlements. Load colonists before sending it on an expedition. |
| Trade Freighter | Economy | MEDIUM ship | 37.00/50 | 1610 | 62 | 19 | 17 | 0.37 | Earns income hauling between active Civilian Habitats in different sectors. Its Basic Hyperdrive suits trade routes within one system. |
| Blockade Runner | Economy | MEDIUM ship | 49.00/50 | 1970 | 74 | 25 | 20 | 0.49 | A cloaked freighter for trade between active Civilian Habitats across systems. Cloaking helps it evade long-range detection along exposed routes. |
| Expedition Miner | Economy | MEDIUM ship | 49.00/50 | 1970 | 74 | 25 | 20 | 0.49 | A protected miner for distant asteroid and comet routes. Its Advanced Hyperdrive connects remote deposits to compatible refineries across wormhole routes. |
| Crystal Refinery Station | Economy | MEDIUM station | 32.00/50 | 2060 | 0 | 5 | 16 | 0.32 | A fixed refinery that turns comet cargo into spendable crystal. It gives miners a dedicated unloading point near their harvesting routes. |
| Metal Refinery Station | Economy | MEDIUM station | 32.00/50 | 2060 | 5 | 0 | 16 | 0.32 | A fixed delivery point that turns raw ore from metal asteroids into spendable metal. Place it along a route your miners can reach. |
| Industrial Hub | Economy | LARGE station | 92.99/100 | 4990 | 108 | 32 | 29 | 0.93 | Combines a yard, repair facilities and both refineries at one site. Use it to turn incoming ore and comet cargo into materials for local construction. |
| Shipyard | Logistics | SMALL station | 20.00/25 | 850 | 33 | 10 | 11 | 0.20 | A compact fixed yard for local construction and refitting. Place it within reach of the sites and ships it will service. |
| Small Repair Ship | Logistics | SMALL ship | 23.94/25 | 968 | 37 | 12 | 12 | 0.24 | A mobile repair crew for ships operating in one system. Its Basic Hyperdrive lets it move between sectors to reach damaged units. |
| Local Constructor | Logistics | SMALL ship | 24.88/25 | 996 | 38 | 13 | 12 | 0.25 | A mobile builder for outposts and field refits. Its Basic Hyperdrive lets it work across sectors within one system. |
| Antimatter Cache Station | Logistics | SMALL station | 25.00/25 | 1000 | 38 | 13 | 12 | 0.25 | A compact forward fuel cache for local refueling. Stock it ahead of fleet movements to shorten trips back to a main depot. |
| Constructor | Logistics | MEDIUM ship | 36.50/50 | 1595 | 62 | 19 | 17 | 0.36 | Builds ships and stations at remote sites and refits friendly or allied units in the field. Its Advanced Hyperdrive lets it take those services through wormholes. |
| Local Antimatter Harvester | Logistics | MEDIUM ship | 41.50/50 | 1745 | 67 | 21 | 18 | 0.42 | Collects fuel from stars and hydrogen nebulae for local depots and ships. Its Basic Hyperdrive serves routes within a single system. |
| Local Antimatter Transporter | Logistics | MEDIUM ship | 41.50/50 | 1745 | 67 | 21 | 18 | 0.42 | Shuttles fuel from a stocked depot to local ships. Its Basic Hyperdrive takes continuous delivery routes between sectors within one system. |
| Small Repair Station | Logistics | MEDIUM station | 41.99/50 | 1760 | 67 | 21 | 18 | 0.42 | A fixed maintenance station for fleets that can return to a repair point. Repair Cloud lets it restore several nearby friendly or allied units at once. |
| Wormhole Destabilizer Station | Logistics | MEDIUM station | 42.50/50 | 1775 | 68 | 22 | 18 | 0.42 | A fixed installation for keeping pressure on a nearby wormhole route. Its powered field destabilizes travel for every faction when uncontested. |
| Wormhole Stabilizer Station | Logistics | MEDIUM station | 42.50/50 | 1775 | 68 | 22 | 18 | 0.42 | A fixed support post for keeping a critical crossing stable. Build within reach of an endpoint and keep it fueled for continuous coverage. |
| Fuel Depot | Logistics | MEDIUM station | 43.00/50 | 1790 | 68 | 22 | 19 | 0.43 | A stationary depot that harvests antimatter near a star or hydrogen source. Place it where nearby ships can draw regularly from its reserves. |
| Wormhole Destabilizer Tender | Logistics | MEDIUM ship | 43.00/50 | 1790 | 68 | 22 | 19 | 0.43 | Moves between crossings to make a chosen wormhole costlier and riskier for every faction. Keep it supplied with antimatter while it maintains the effect. |
| Wormhole Stabilizer Tender | Logistics | MEDIUM ship | 43.00/50 | 1790 | 68 | 22 | 19 | 0.43 | A mobile support ship that keeps a chosen wormhole safe for everyone while powered and uncontested. It can redeploy through wormholes as fleet routes change. |
| Antimatter Harvester | Logistics | MEDIUM ship | 48.25/50 | 1948 | 74 | 25 | 20 | 0.48 | A mobile fuel collector for stars and hydrogen nebulae. It can take a harvesting or resupply route through wormholes. |
| Antimatter Transporter | Logistics | MEDIUM ship | 49.00/50 | 1970 | 74 | 25 | 20 | 0.49 | Carries fuel between depots and fleets across wormholes. Continuous Antimatter Transport runs repeated deliveries while reserving fuel for the return trip. |
| Pulsar Harvester | Logistics | LARGE ship | 70.25/100 | 3108 | 121 | 36 | 26 | 0.70 | A fuel collector built to work near pulsars and other damaging harvest sites. Hazard Shielding helps it withstand hull damage while gathering antimatter. |
| Utility Transport | Logistics | LARGE ship | 76.50/100 | 3295 | 127 | 39 | 26 | 0.77 | Ferries Tiny service craft and escorts through wormholes aboard a Hangar. Use it to deploy cutters and mining drones beyond their home sector. |
| Fleet Repair Ship | Logistics | LARGE ship | 87.99/100 | 3640 | 138 | 44 | 28 | 0.88 | A mobile maintenance ship that follows fleets through wormholes. It can repair a chosen unit or use Repair Cloud to restore several nearby allies. |
| Nebula Tender | Logistics | LARGE ship | 88.75/100 | 3662 | 139 | 45 | 28 | 0.89 | Harvests antimatter and uses Nebula Catalyst to shape local conditions for allies and enemies. Antimatter Containment helps it work in fuel-draining terrain. |
| Heavy Shipyard | Logistics | LARGE station | 89.69/100 | 3691 | 140 | 45 | 28 | 0.90 | A fortified base for building, refitting and repairing ships. Its Hangar shelters Tiny craft, and its anti-strikecraft mount helps defend the yard. |
| Antimatter Storage Station | Logistics | LARGE station | 90.00/100 | 3700 | 140 | 45 | 29 | 0.90 | A bulk fuel reservoir for a logistics base. Stock it with deliveries so friendly or allied ships can draw antimatter as needed. |
| Fleet Tanker | Logistics | LARGE ship | 100.00/100 | 4000 | 150 | 50 | 30 | 1.00 | A mobile fuel reserve that can harvest its own supply. Use it to refuel fleet groups and amplify available antimatter in nearby friendly tanks. |
| Sensor Outpost | Reconnaissance | SMALL station | 22.20/25 | 916 | 35 | 12 | 11 | 0.22 | A low-cost radar outpost for watching nearby sectors from a fixed position. Use it to extend early warning along a local approach. |
| Scout | Reconnaissance | SMALL ship | 24.40/25 | 982 | 37 | 13 | 12 | 0.24 | An unarmed explorer with an Advanced Hyperdrive and sensors for surveying beyond the home system. Use it to discover routes and track activity ahead of the fleet. |
| System Surveyor | Reconnaissance | SMALL ship | 24.68/25 | 990 | 38 | 13 | 12 | 0.25 | A small sensor ship for surveying several sectors within a system. Its Basic Hyperdrive lets it make successive local scouting jumps. |
| Radiation Surveyor | Reconnaissance | MEDIUM ship | 42.25/50 | 1768 | 68 | 22 | 18 | 0.42 | A scout for scanning and charting routes through radiation hazards. Activate Radiation Hardening to protect components while surveying. |
| Deep Survey Ship | Reconnaissance | MEDIUM ship | 43.65/50 | 1810 | 69 | 22 | 19 | 0.44 | Carries long-range radar into other systems to scout approaches and support fleet movements. Its Advanced Hyperdrive travels through wormholes. |
| Sensor Station | Reconnaissance | MEDIUM station | 46.00/50 | 1880 | 71 | 23 | 19 | 0.46 | A fixed long-range radar station for watching multiple approaches from one sector. Its coverage suits a permanent early-warning network. |
| Covert Intelligence Ship | Special Operations | MEDIUM ship | 48.00/50 | 1940 | 73 | 24 | 20 | 0.48 | An escort fitted with covert agents for infiltrating ships and colonies. It enters service as Patrol Escort to conceal its intelligence role. |
| Minelayer | Special Operations | MEDIUM ship | 49.50/50 | 1985 | 75 | 25 | 20 | 0.49 | Seeds approaches with anti-ship or anti-strikecraft minefields. An Advanced Hyperdrive lets it lay defenses across multiple systems. |
| Interdiction Frigate | Special Operations | MEDIUM ship | 50.00/50 | 2000 | 75 | 25 | 20 | 0.50 | A light mobile specialist for placing a focused jump-denial field near a battle. Deploy it in clear space and drop the field before moving by hyperdrive. |
| Intelligence Ship | Special Operations | LARGE ship | 75.00/100 | 3250 | 125 | 38 | 26 | 0.75 | A cloaked espionage platform that deploys agents against ships and colonies. Its Counter-Intelligence equipment also sweeps friendly assets for hostile agents. |
| Boarding Cruiser | Special Operations | LARGE ship | 82.00/100 | 3460 | 132 | 41 | 27 | 0.82 | Carries marines and tools for controlling the boarding approach. Use Ion Bolt and Tractor Tether to pin a target, then board once its required systems are disabled or destroyed. |
| Minesweeper | Special Operations | LARGE ship | 87.80/100 | 3634 | 138 | 44 | 28 | 0.88 | Reveals enemy minefields and clears a limited path through them. It can also lay friendly mines and engage hostile wings with an anti-strikecraft mount. |
| Command Cruiser | Special Operations | LARGE ship | 88.00/100 | 3640 | 138 | 44 | 28 | 0.88 | Directs allied fire onto a designated enemy and protects a nearby unit with Guardian Link. Its own mass drivers keep it useful in a battle line. |
| Raider | Special Operations | LARGE ship | 93.50/100 | 3805 | 144 | 47 | 29 | 0.94 | A cloaked raider with mass drivers and tools for short strikes. Drain Antimatter takes fuel from enemy tanks, and Microjump repositions it within the sector. |
| Stealth Tender | Special Operations | LARGE ship | 97.50/100 | 3925 | 148 | 49 | 30 | 0.97 | Conceals nearby allies from long-range sensors with an Advanced Cloaking Device. Ghost Fleet adds a persistent radar decoy to misdirect enemy scouts. |
| Interdictor | Special Operations | LARGE ship | 100.00/100 | 4000 | 150 | 50 | 30 | 1.00 | A mobile fleet ship that can lock down a broad area around an engagement. Activate its fuel-fed field in clear space and drop it before jumping because it also blocks friendly ships. |
<!-- END GENERATED: unit-catalog -->

### Automated construction customization

Built-in AI and Codex players can customize each Construct order or wing production
selection with independent
`turret_type_override` (`mass_driver`, `beam`, `missile`) and
`defense_type_override` (`armor`, `shields`, `point_defense`) choices.
Omitting a choice or passing null preserves that part of the template.

A turret override changes every installed turret's type, keeping its damage,
range, cooldown and Standard, Long Range or Anti-Strikecraft variant. A defense
override pools Armor + Shields + Point Defense into the chosen defense and sets
the other two to zero: 10 Armor / 20 Shields / 5 Point Defense becomes 35 Shields.
This changes combat matchups and sacrifices mixed defense coverage, while hull use,
component HP, build cost, build time, upkeep and other equipment stay the same.

Overrides require existing turrets or a positive total defense strength;
inapplicable overrides reject the command before orders or credits change.
Every constructor selected in one command uses the same choices. Construct choices
persist through queues, approach and saves. Wing selection requires one owned carrier, a slot index
and `queue=false`; each selection replaces that slot's settings, so omitted/null overrides
reset to template presets. Settings persist through builds and saves. Catalogue templates
and default unit names remain unchanged. Ability-created units, existing wings/ships
and human Constructor controls are unchanged. The human bay picker supports the same
wing overrides through its Turret type and Defense type controls.

Automated observations now include actual weapon and defense equipment on enemies
in detailed sensor view, matching human inspection. Hidden enemies, covert
Intelligence equipment, enemy orders and template/accounting details stay private.

### Fixed construction sites

Construction uses the system, sector `(q, r)`, and logical `(x, y)` position selected
when opening the catalogue. Build and Queue retain that site even when the view
or builder changes location. Mobile constructors approach the site; stationary
builders must already be in its sector and within build range.

After construction starts, leaving that sector or build range terminates the job
and refunds its recorded charge once to the original payer. The site never follows
the builder. Destruction and capture retain their existing settlement rules.

### Field refitting

A Constructor can install or remove equipment on friendly/allied units within
500 units, approaching automatically when necessary. Installation costs
`added hull × 30` credits, `ceil(added hull)` metal and `ceil(added hull / 2)` crystal,
and takes `max(1, round(added hull / 5))` turns. Removal takes one turn and pays
50% credit and material salvage only after successful completion.

The complete resulting design must satisfy hull capacity, component restrictions,
ability and Trade prerequisites, turret rules and numeric validation, with at
least one meaningful component. Removing a prerequisite can invalidate a refit.
Docked craft must remain safe. Validation happens before charging and again at
completion; queued jobs validate when they start. The engine calculates prices
and durations directly from the Designer turret and component stats.

Failed or cancelled installations refund their charge once to the original payer.
Failed or cancelled removals pay no salvage. A pending job cannot cancel or refund
another active job. For loading existing equipment and unfinished work, see
[retrofit persistence](SAVE_FORMAT.md#retrofit-settlement).

### Unit dismantling

Select one owned Constructor, then use **Dismantle…** on another owned ship or
station. Mobile constructors approach normally; stationary constructors need the
target in the same sector within their construction range (normally 500 units).
For a strikecraft wing, use **Dismantle…** beside the docked wing in its owning
carrier's bay. Recall deployed wings separately first.

The preview lists included units, estimated credits/metal/crystal, owner turns, discarded cargo
and any paid bay work that must finish. **Dismantle** replaces the executor's orders;
**Queue** appends the job. Temporary, destroyed, foreign-owned and self targets are
ineligible. Ordinary docked ships can only be dismantled with their carrier.

Carrier jobs include all recursively docked craft, owned by the same player.
Each included wing requires its own functioning bay. Launched wings survive the
carrier's removal and become orphaned. A claimed bay finishes an already-paid wing
build or one paid replenishment step, then prioritizes dismantling. New docked
wings completed during this wait join the job before work starts.

At work start, installed equipment determines each unit's current Designer credit
and material build costs and time; the original template is not required. Duration is the sum of
`max(1, ceil(build_time / 2))` owner turns. Successful completion pays the sum of
`0.5 × resource_build_cost × remaining_hull_HP / maximum_hull_HP` for each resource. Costs are frozen at start;
HP is measured at completion. Component damage does not reduce this refund again,
and fractional credits and materials are retained. Fuel, mined cargo, colonists and troops are
discarded without salvage.

Targets go offline during work: explicit orders are cancelled normally, stances
are suspended and movement, weapons, sensors, production, income and support
stop. Passive defenses, upkeep and cooldown expiration continue; enemies can
still damage or destroy the targets. Sidebars show the phase and progress and
provide cancellation. Cancellation restores operation and the preserved stance,
but does not recreate cancelled orders or re-enable toggles.

Destruction, capture, loss of required components, changed containment or leaving
construction range abort the entire job. Temporary worker disablement pauses it.
Cancellation or failure pays no partial salvage and causes no dismantling damage.
Only successful completion removes all members and pays the combined refund.

New wing construction is automatically paused when the bay is claimed and stays
paused after completion or cancellation. Use **Resume new wings** in
the bay sidebar to resume it. Selecting a design does not resume construction.
Replenishment is independent and becomes available again after dismantling ends.

## Orders and combat

### Queues and stances

Explicit orders and standing engagement policy are separate. An explicit order
suspends stance combat; Shift queues behind other explicit work. Changing stance
does not interrupt an order and takes effect when the explicit queue is empty.
**Stop Unit** cancels both layers, clears fire/navigation targets, and selects
**Do Nothing**. Automated controllers can also cancel individual orders or clear
only explicit work; see the [shared order contract](AGENTIC_AI.md#shared-order-contract)
and [socket examples](CODEX_CONTROL.md#command-discovery-and-order-control).

| Stance | Automatic engagement boundary |
|---|---|
| `DO_NOTHING` | Hold fire unless directly ordered |
| `ATTACK_WEAPON_RANGE` | Visible enemies in weapon range |
| `ATTACK_SAME_SECTOR` | Visible enemies in the same sector |
| `ATTACK_INTRA_SYSTEM_JUMP_RANGE` | Visible enemies within intra-system jump range |
| `ATTACK_SAME_SYSTEM` | Visible enemies anywhere in the system |

Stance controls are available only on units with a Weapons component containing
at least one turret. Unarmed units, including empty weapon bays and carriers whose
only weapons belong to their wings, retain an internal **Do Nothing** policy and
show only their ordinary orders. Defenses, siege batteries, mines and abilities
do not grant stance controls. Stop remains available under its normal rules.

Damaged installed Weapons and turret cooldowns preserve the selected stance;
engagement resumes when the weapons can operate. Removing the last turret resets
the policy to Do Nothing and cancels its pursuit without clearing explicit work.
Installing weapons reveals the controls but does not select an attack stance.
Replacing armed Weapons with armed Weapons preserves the selected policy.
Movement-based stance requirements still apply independently.

Stance pursuit stops when the enemy becomes hidden or leaves the selected boundary.
A direct Attack order is independent of the stance boundary, but requires continued
detailed visibility of its target through its owner's shared sensors and intelligence.
Losing that contact permanently cancels Attack and Attack (long-range only), including
their approach movement and weapon locks. Anonymous radar presence and remembered
contacts do not preserve an attack. Cancellation is checked before movement and firing
and after every player's turn; the ship cannot follow a hidden target or automatically
resume the cancelled order when it reappears. Other queued work and the selected stance
remain intact. Patrol, Protect and Defend discard only the lost-target engagement and
continue their mission; autonomous policies may acquire a newly visible target afresh.
Turrets fire only for an
active Attack or Attack (long-range only), including normal attacks performed by Stance, Patrol, Protect or Defend;
queued, suspended or cancelled attacks do not authorize fire.

**Attack** approaches until all turrets eligible to hit the target are in range.
**Attack (long-range only)** requires functional Weapons with at least one eligible
Long Range variant turret and approaches only until all eligible Long Range turrets
are in range. Mobile attackers use the shortest effective range of their relevant turrets;
cooldowns do not change that distance. Both orders let every eligible turret fire
within its own range, including standard turrets if the enemy comes closer.
Stationary platforms use their longest eligible range and can fire without closing
for a shorter turret. Targets outside usable range or requiring unavailable sector
travel are rejected before orders are replaced; later changed conditions can still
cause an execution failure.
Both orders refresh pursuit before each owner's movement phase. If the target
moves beyond the required range, the attacker can close the gap and fire any
ready turrets that have range from its new position on the same turn. Both
orders hold position once the required turrets have range. Losing all eligible
Long Range turrets fails the long-range order.

Selecting a specific component halves each turret's hull-attack range for both
approach and firing, including Long Range turrets.
Each turret holds fire until the target is strictly inside its own component range;
it does not shoot the hull instead while approaching. For example, a turret with
1,000 hull range can attack a component only at distances below 500. The normal
five-unit approach margin applies after halving the range. Equipment range values
and weapon range rings show hull range; component attack menus indicate **50% range**.

Right-click an enemy and use **Attack (long-range only)** to choose Hull or a public
subsystem. The option appears for eligible selected units; in a mixed selection,
ineligible units keep their existing orders. Shift queues the attack. Visible enemy
deployables also offer the long-range action when eligible.

**Add Patrol Waypoint** extends an active or queued patrol without interrupting
its current leg. Shift queues a separate patrol. Patrol returns to its captured
starting position after visiting the waypoints, then repeats. Continuous orders
can block queued work until cancelled or replaced.

### Order types

<!-- BEGIN GENERATED: order-count -->
The `OrderType` enum defines **47 order types**, including the persistent `STANCE` root.
<!-- END GENERATED: order-count -->

| Order type | Action |
|---|---|
| `REACH_WAYPOINT` | Internal movement leg created by Move. |
| `MOVE` | Travel to a position, sector or system through a planned route. |
| `PATROL` | Repeat a waypoint route and return to the patrol's start. |
| `ATTACK` | Approach until all eligible turrets are in range and engage an enemy. |
| `ATTACK_LONG_RANGE` | Approach until all eligible Long Range turrets are in range; any eligible turret may fire within its own range. |
| `STANCE` | Standing engagement policy, separate from explicit orders. |
| `DEFEND` | Guard a position or friendly/allied unit. |
| `PROTECT` | Escort a friendly/allied unit and intercept enemies. |
| `STABILIZE_WORMHOLE` | Approach one endpoint and maintain 100% stability in both directions when uncontested. |
| `DESTABILIZE_WORMHOLE` | Approach one endpoint and reduce stability by 30 points in both directions when uncontested. |
| `TOGGLE_INHIBITOR` | Activate or deactivate an inhibition field. |
| `COLONIZE` | Establish a colony on a habitable body. |
| `RECRUIT_TROOPS` | Approach an owned colony and recruit a chosen troop count into transport cargo at End Turn. |
| `BOMBARD_PLANET` | Approach an enemy colony and repeatedly suppress its defenses to 25% readiness. |
| `INVADE_PLANET` | Approach and commit a chosen troop count to one conquest roll. |
| `LOAD_COLONISTS` | Load population from a friendly/allied colony. |
| `CONSTRUCT` | Build an ordinary ship or station. |
| `DISMANTLE_UNIT` | Dismantle an owned unit and its docked contents for damage-adjusted salvage. |
| `REFIT_UNIT` | Install or remove equipment through a Constructor. |
| `REPAIR` | Approach and repair a friendly/allied ship. |
| `MINE` | Extract metal from an asteroid or crystal from a comet. |
| `UNLOAD_RESOURCES` | Deliver cargo to a compatible refinery. |
| `DOCK` | Enter a compatible hangar or strikecraft bay. |
| `DEPLOY_UNIT` | Launch a selected carried vessel. |
| `DEPLOY_ALL_WINGS` | Launch the carrier's wings. |
| `USE_ABILITY` | Activate an equipped ability. |
| `CONTINUOUS_MINE` | Repeat mining and refinery deliveries. |
| `TRANSFER_ANTIMATTER` | Approach and donate fuel to a friendly/allied unit. |
| `RESUPPLY_NEARBY` | Share fuel each turn with all nearby owned and allied units. |
| `TAKE_ANTIMATTER` | Approach and take fuel from a friendly/allied unit. |
| `CONTINUOUS_ANTIMATTER_TRANSPORT` | Repeatedly load at one depot and deliver to another, reserving return fuel. |
| `CONTINUOUS_RESUPPLY` | Alternate star harvesting and fleet refueling. |
| `LAY_MINEFIELD` | Deploy a minefield at the ship's position. |
| `TRADE` | Visit an active habitat in another sector for income. |
| `CONTINUOUS_TRADE` | Repeat trade journeys between active habitats. |
| `INFILTRATE_UNIT` | Place an agent aboard an enemy ship. |
| `INFILTRATE_PLANET` | Place an agent on an enemy colony. |
| `RELOCATE_AGENT` | Move an embedded agent to another enemy host. |
| `SABOTAGE` | Disrupt the agent's host subsystem or colony. |
| `CI_SWEEP` | Reveal enemy agents on allied assets in range. |
| `ELIMINATE_AGENT` | Remove a discovered enemy agent. |
| `EXTRACT_AGENT` | Recover an owned agent into an owned Intelligence ship. |
| `ENTER_GAS_GIANT` | Approach and submerge in a gas giant. |
| `LEAVE_GAS_GIANT` | Emerge when a safe departure position is available. |
| `ATTACK_RUN` | Bomber approach and salvo created by the carrier ability. |
| `EMERGENCY_RECOVERY` | Wing return created by the carrier ability. |
| `RETURN_FOR_SERVICE` | Mandatory, non-cancellable wing return after 80 turns outside. |

### Movement and collision avoidance

Tactical distances use logical sector units; each sector has radius **5000**.
Sublight movement consumes fuel. Hyperdrives jump between sectors, with Advanced
drives also using wormholes between systems. Natural and artificial inhibition
fields block intra-system jump entry and exit; plan approach legs outside their
boundaries. A ship already in its selected entry wormhole's sector approaches
the entrance locally and traverses it without first leaving its natural inhibition
field. After transit, a destination in the exit sector uses a local sublight route
from the exit. Jumping to another sector still requires clearing inhibition first.
In Sector View, a thin light blue circle marks each jump-denial perimeter.

**Interdiction Frigate** and **Interdiction Station** are lightly armed Medium
specialists with 600- and 900-radius fields, consuming 6 and 9 AM per owner turn.
Their full tanks support 33 paid stationary turns; movement and other fuel use
reduce endurance. The frigate has Advanced Hyperdrive for inter-system deployment;
the station trades mobility for coverage and protection. Position them near an
engagement and provide escorts to damage trapped enemies.

The Large **Interdictor**, Huge **Interdiction Fortress** and **Titan Citadel**
provide larger fields for clear sectors. Greater coverage requires more room
away from natural fields and sector boundaries. Inhibition affects friendly
ships too, including the emitter: deactivate before jumping the mobile units.
Use fuel deliveries for sustained operation; all five public inhibitor designs
consume less than the 25 AM transfer rate. Fuel exhaustion shuts the field down;
resupply does not automatically reactivate it.

Positive-cost movement requires functioning Antimatter Storage and successful
payment before displacement. Ordinary ships without storage cannot move for free;
tankless strikecraft wings retain their fuel-free sublight flight. Fuel previews
and journey estimates apply this same wing exception. A Medium hull at speed 100
in normal terrain uses **0.5 AM per moving turn**. The cost scales linearly with
effective speed and uses the hull-size and terrain fuel multipliers. Any positive
displacement, including a shortened final step, incurs the full per-turn cost.
Fuel shortages leave sublight orders waiting. Failed jumps follow the normal
order-failure behavior. Rejected relocation refunds its fuel payment and starts
neither recharge nor wormhole instability damage.

Ships automatically route around solid bodies and fields that exclude their hull
size. Navigation keeps 50 units of clearance and stays inside the sector. A route
that cannot be completed fails with `path_unavailable`; it does not pass through
an obstacle. Ordinary Move, positional Defend and Patrol destinations must be
outside every solid body and its 50-unit clearance band, within radius 5000.
Known impossible destinations are rejected before replacing existing work.
Execution rechecks actual geometry; previously unknown obstacles can still fail
an issued order. An obstructed starting position can escape outward, but ordinary
Move cannot land inside a solid body.

Approach orders stop at their operational range. Protect maintains 150 units from
the target; Attack, Dock, Repair, Refit, Construct, trade, transfers, intelligence and targeted
abilities use their respective ranges. Colonization and loading colonists stop
150 units beyond the body's surface, approaching automatically if necessary.
Defend orders targeting a body hold outside its surface at the same distance.
Microjump and carrier deployment also respect hull-blocking fields and storms.

Carrier launches search up to 100 positions 20–50 units from the carrier. Every
candidate must remain inside the sector and clear of solid bodies and terrain
that excludes the craft, using normal navigation clearance. Wings cannot launch
from carriers inside magnetic storms or be placed inside their exclusion zone.
If no safe position is found, deployment fails and the craft stays docked with
its location and bay slot unchanged. Launch All may deploy some wings while
leaving blocked wings docked; discovery and command preflight do not reserve a
launch position or guarantee that placement will succeed.

### Wormhole stabilization

A **Wormhole Stabilizer** or **Wormhole Destabilizer** costs 15 hull and requires a
Medium-or-larger ship or station with Antimatter Storage. Select one equipped unit
and choose **Stabilize Wormhole** or **Destabilize Wormhole** in the System or
Sector context menu. Ships approach automatically. Stations must already be within
500 units of the endpoint in the same sector, including the boundary. Shift queues
the order.

Powered devices at either endpoint affect all factions in both directions.

| Powered devices | Effective stability |
|---|---|
| None | Natural stability |
| Stabilizers only | 100% |
| Destabilizers only | Natural stability minus 30 percentage points, down to 0% |
| Both types | Natural stability |

Multiple devices of the same type provide redundancy. The connection remains
traversable at 0% stability and follows the usual diameter, Advanced Hyperdrive,
inhibition, jump cost and recharge rules. Each successful crossing has a damage
chance of `100% − effective stability` and drains 0.25 AM per stability point
below 100%, up to the fuel left after the normal jump debit. An uncontested
destabilizer takes a naturally stable route to 70% effective stability, causing a
30% chance of damage and up to 7.5 AM of extra fuel loss per crossing.

Each device costs **5 AM per owner turn**, including while contested. At End Turn,
units in range pay before movement. Newly arrived or refuelled units can pay
after movement and unit updates to affect later crossings. Each device pays once
per owner turn, and an exact payment keeps it powered until the next payment
check. Payment starts at turn resolution.

Insufficient fuel suspends the effect and leaves the order **Waiting for antimatter**.
Resupply lets the device resume automatically at a payment phase. Disablement
pauses coverage, and displacement can trigger another approach. Cancellation,
replacement, capture, destruction, docking, atmospheric hiding, dismantling or
required equipment loss ends coverage. The connection's stability updates as
powered devices come and go.

The continuous order suspends stance combat and holds later orders until it ends.
The unit sidebar shows operating progress and upkeep. Wormhole panels show natural
and effective stability and crossing fuel loss. Endpoint outlines are green for
stabilized, red for unstable or destabilized, and orange for contested.

The Logistics catalogue offers an unarmed **Tender** and **Station** for each
device type. Tenders have Engines, Advanced Hyperdrive and 150 AM storage. Stations
have 400 AM storage. All four start idle.

### Weapons and damage

| Turret type | Role | Counter |
|---|---|---|
| Mass Driver | Kinetic projectiles | Armor |
| Beam | Instant directed-energy fire | Shields |
| Missile | Guided explosive ordnance | Point Defense |

Built-in defensive stations mount longer-range turrets than similar mobile
warships. The Kinetic Emplacement offers compact local defense, and the Beam
Redoubt anchors positions with shielded beam batteries.

**Standard** turrets balance range, damage and cooldown. **Anti-Strikecraft**
turrets specialize in wings with faster tracking and fire. **Long Range** turrets
trade slower firing for reach. Combat XP improves weapon damage, defenses,
sublight speed and jump range.

Each turret spends **1 AM per shot** from its unit's tank, even if defenses absorb
all damage. Tankless strikecraft fire for free. Strikecraft with a tank and temporary
Missile Batteries platforms pay from their own storage.

During End Turn, fire uses the fuel available after movement. Ready turrets fire in
installed order, so a low tank can fund part of a volley. Units that pay for shots
need a working tank with at least 1 AM. A still-valid attack can fire on the next
eligible owner turn after refueling or restoring storage.

Non-positive damage has no effect. Hit points, damage, mitigation, repair and
experience are real numbers: no combat step rounds or truncates them, so a hit of
0.3 HP removes exactly 0.3 HP.

Each defense stat rolls a random mitigation, as described above, but defenses can
never absorb more than **90%** of a hit: at least **10%** of every positive hit
(`MIN_DAMAGE_PASS_THROUGH`) always passes through, so large numbers of weak ships or
wings can wear down a heavily defended target. The minimum applies after the
mitigation roll, XP and Orbital Defense bonuses and Defenses sabotage. Environmental
cover applies before defenses and can still absorb a hit completely. Active damage
reduction (for example Hazard Shielding) applies afterwards and can lower damage below
the pass-through. Hazard, wormhole and mine damage bypass defenses and have no
pass-through. A unit at or below 1e-9 HP is destroyed. Damage reduction is limited to
0–100% and cannot heal a ship. Shields are mitigation, not a regenerating health pool. See [environmental effects](#environmental-fields)
for cover, cooling and splash modifiers.

### Planetary warfare

Conquest applies to colonizable planets, moons and asteroids. Marines still board
ships; planetary troops use dedicated Troop Transport cargo. Select a transport,
right-click a colony and choose **Recruit troops** or **Invade colony**. The dialogs
let you choose troop counts; invasion defaults to all cargo and shows the success
probability and both casualty outcomes. A Siege Battery enables **Bombard colony**.
Orders approach automatically; Shift queues them behind existing work. Cancel them
through the ordinary order controls.

| Rule | Initial balance |
|---|---|
| Maximum defense, populated colony | `max(5, population × 0.5) × (1 + 0.5 × fortification level)` |
| Empty colony | Zero defense, even if owned |
| Current defense | Maximum defense × readiness (25%–100%) |
| Fortification upgrades, levels 1 / 2 / 3 | 250 / 500 / 750 credits; 25 / 50 / 75 metal; 5 / 10 / 15 crystal |
| Recruit one troop | 2 credits and 0.2 population; leave at least 1 population |
| Recruitment / invasion range | 150 beyond the surface |
| Siege volley | 10 defense damage and 10 AM; 1,000 beyond the surface |
| Invasion | 20 AM, one ship, a positive integer troop count |
| Success chance | Troops committed / (troops committed + current defense); 100% against zero defense |
| Casualties | 25% of committed troops on success, 75% on defeat, rounded up |

Colony sidebars display defense strength, readiness, fortifications and the next
upgrade price. Upgrade an owned populated colony immediately, at most once per
round, without a production queue. Upgrades preserve readiness. New campaigns
start at level 0 and full readiness.

Bombardment repeats once per attacking owner turn until readiness reaches 25%,
the order is cancelled, or the target becomes invalid. A volley deals at most the
defense remaining above that floor and reduces readiness by actual damage divided
by maximum defense. Collateral population losses are 0.02 per point of actual
defense damage, never taking population below 1 or increasing a smaller population.
Bombardment cannot change ownership. Ordinary turrets cannot bombard, and Orbital
Defense auras affect space combat only.

Each assault makes one roll using actual strength at resolution; preview odds can
change before arrival. Survivors return aboard. A repelled assault ends its order
without suppressing defenses; issue a new order to try again. Success preserves
civilian population, transfers the colony, removes one fortification level and sets
readiness to 25%. Ships, stations and treasury remain with their existing owners.
The new owner earns colony income at their next normal income phase. Homeworlds
follow these rules without an additional elimination condition. Hostile ships do
not block landing, but can destroy transports through ordinary combat.

Recruitment, volleys and assaults resolve only at End Turn, after unit updates and
destruction cleanup: recruitment first, then bombardment, then invasions, each in
stable ship-ID order. Each ship can perform one planetary action per round, even
if orders, ownership or equipment change. Queued follow-ups wait until a later
turn. At global round end, after population growth, colonies gain 10 percentage
points of readiness only if they suffered neither bombardment nor assault that round.

Installed capacity determines hull use, price and upkeep; casualties do not shrink
equipment. Destroyed cargo equipment kills its passengers and repairs restore no
troops. Refitting preserves passengers and rejects removing occupied cargo.
Capture immediately changes income and colony support eligibility for habitats
and Orbital Defense. Now-allied embedded agents stop sabotage and remain available
for extraction; hostile agents keep sabotage and discovery state.

Briefings privately report recruitment and upgrades. Participants and their allies
receive bombardment, casualties, repelled assault and capture/loss reports without
hidden attacker identities. Exact colony details include defenses; troop cargo is
visible to owners and allies only. **Troop Transport** and **Siege Frigate** are
48/50-hull public designs; **Siege Dreadnought** combines a Siege Battery with its
remaining ship weapons.

### Minefields

**Anti-Ship** fields target ordinary ships; **Anti-Strikecraft** fields target wings.
After movement on each ship owner's turn, every living deployed ship is checked
at its final position, including stationary ships. Each overlapping enemy field
can detonate once against that ship in the phase, subject to remaining mines.
Allied ships are excluded; hidden and docked ships do not trigger mines.

Crossing a field without ending inside it does not trigger a mine. Additional
players do not multiply damage or mine consumption per owner turn. Scan for
Minefields reveals hazards; Mine-Clearing Sweep removes only its limited mine budget.

## Abilities

Equip abilities in the Designer or retrofit editor. The table gives activation
costs, prerequisites, range and timing; the descriptions below explain effects.
Human controls and both automated controllers use shared validation and orders.
See [Codex commands](CODEX_CONTROL.md#tactical-ability-commands) for payloads.
Positive-cost casts require functional Antimatter Storage and pay before applying
effects. Failed payment leaves targets, cooldown and active duration unchanged.
Rejected activations, including blocked microjumps and unsuccessful capture rolls,
refund their activation payment and do not start cooldown. Zero-cost abilities
retain their own equipment requirements.

<!-- BEGIN GENERATED: abilities -->
There are **29 special abilities** registered in the game.

| Ability | Mode | Cooldown (Turns) | Duration (Turns) | Range (logical units) | AM Cost | Ongoing AM / owner turn | Required Component | Target Type |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Adaptive Forcefield** | Cast | 8 | 3 | 0.0 | 20 | 0.0 | Defenses | Self |
| **Cluster Warhead** | Cast | 5 | 0 | 500.0 | 30 | 0.0 | Weapons | Position |
| **Designate Target** | Cast | 6 | 4 | 450.0 | 15 | 0.0 | Sensors | Unit |
| **Ion Bolt** | Cast | 7 | 3 | 400.0 | 25 | 0.0 | Weapons | Unit |
| **Missile Batteries** | Cast | 10 | 4 | 0.0 | 40 | 0.0 | Weapons | Self |
| **Repair Cloud** | Cast | 8 | 4 | 350.0 | 35 | 0.0 | Repair | Self |
| **Capture Unit** | Cast | 10 | 0 | 100.0 | 40 | 0.0 | Marines | Unit |
| **Drain Antimatter** | Cast | 6 | 0 | 300.0 | 0 | 0.0 | Antimatter Storage | Unit |
| **Microjump** | Cast | 5 | 0 | 0.0 | 25 | 0.0 | Hyperdrive | Position |
| **Scan for Minefields** | Cast | 6 | 0 | 1500.0 | 35 | 0.0 | Sensors | Self |
| **Attack Run** | Cast | 8 | 6 | 750 | 40 | 0 | Strikecraft Bay, Sensors | Unit |
| **Evasive Formation** | Cast | 6 | 3 | 750 | 20 | 0 | Strikecraft Bay, Sensors | Unit |
| **Emergency Recovery** | Cast | 8 | 6 | 750 | 30 | 0 | Strikecraft Bay | Unit |
| **Tracking Lock** | Cast | 6 | 3 | 600 | 20 | 0 | Sensors, Weapons | Unit |
| **Flak Barrage** | Cast | 8 | 3 | 0 | 35 | 0 | Weapons | Self |
| **Ghost Fleet** | Cast | 8 | 0 | 750 | 25 | 0 | Sensors | Position |
| **Tractor Tether** | Cast | 6 | 3 | 400 | 20 | 5 | Engines | Unit |
| **Mine-Clearing Sweep** | Cast | 4 | 0 | 1000 | 25 | 0 | Sensors, Minelayer | Position |
| **Guardian Link** | Cast | 7 | 3 | 450 | 25 | 0 | Defenses | Unit |
| **Multiply Antimatter** | Cast | 30 | 0 | 500 | 20 | 0 | Antimatter Storage | Self |
| **Nebula Catalyst** | Cast | 7 | 3 | 750 | 30 | 0 | Sensors, Antimatter Storage | Nebula + Position |
| **Fleet Jump** | Cast | 30 | 0 | Current system (unlimited) | 200 | 0 | Titan Core, Antimatter Storage, Engines, Hyperdrive | Position |
| **Aegis Field** | Cast | 20 | 10 | 1000 | 150 | 0 | Titan Core, Antimatter Storage, Defenses | Self |
| **Siege Lance** | Cast | 25 | 1 | 3000 | 200 | 0 | Titan Core, Antimatter Storage, Weapons, Sensors | Unit |
| **Deep Scan** | Cast | 20 | 5 | Current system (unlimited) | 150 | 0 | Titan Core, Antimatter Storage, Sensors | Hex |
| **Carrier Supremacy** | Cast | 25 | 10 | 0 | 200 | 0 | Titan Core, Antimatter Storage, Strikecraft Bay, Sensors | Self |
| **Hazard Shielding** | Toggle | 0 | Until disabled | 0 | 0 | 2 | Antimatter Storage | Self |
| **Radiation Hardening** | Toggle | 0 | Until disabled | 0 | 0 | 1 | Antimatter Storage | Self |
| **Antimatter Containment** | Toggle | 0 | Until disabled | 0 | 0 | 1 | Antimatter Storage | Self |
<!-- END GENERATED: abilities -->

### Environmental resistance abilities

Equip these self-only toggles through the Designer or a refit. They require
functional **Abilities** and **Antimatter Storage**, on Small-or-larger hulls.
The normal Ability component cost applies: 10 hull plus 5 per equipped ability.

| Ability | Protected hazards | Reduction | Ongoing AM / owner turn |
|---|---|---:|---:|
| Hazard Shielding | Plasma, black-hole, pulsar and debris hull damage | 75% | 2 |
| Radiation Hardening | Radiation component damage | 75% | 1 |
| Antimatter Containment | Magnetic-storm and dust-nebula fuel drain | 75% | 1 |

Use **Enable/Disable** in the Abilities component panel. New units start disabled.
Toggling is immediate, costs no activation AM, has no cooldown, and preserves
orders and stance. Enabling requires enough current fuel for the combined upkeep
of the resulting active resistances; it does not reserve that fuel.

Upkeep is charged once per owner turn after movement and mines, immediately
before environmental hazards, including turns in safe space. If the combined
bill cannot be paid, all resistances disable with no partial charge; the turn
briefing reports the shutdown. Subsequent harvesting cannot fund that phase.
Paying exactly the bill still protects against that phase's hazards.

Each source's nominal damage or drain is reduced to 25%, before fuel clamping. Plasma
damage becomes 2 HP, black-hole damage 3.75 HP, pulsar damage 1 HP, radiation 1
component HP, and debris abrasion 0.25 / 0.5 / 0.75 HP at Low / Medium / High density. Hull protection applies
before Adaptive Forcefield; radiation still discards component spillover.
Magnetic storms drain at most 1.5 AM. Dust nebulae drain 1.25% of fuel remaining after
upkeep and earlier hazards. Overlapping hazard sources resolve separately.

Protection disables on capture, destruction, docking, atmospheric hiding,
disablement, prerequisite loss or refitting the Ability component. Repairs,
deployment and restored functionality do not reactivate it automatically.
Equipment is rechecked for each hazard, so radiation can disable protection
before another overlapping source resolves.

These abilities do not affect weapons, mines, wormhole instability, sabotage,
oxygen splash amplification, movement penalties, sensors or entry restrictions.
They protect only the equipped unit. **Hazard Escort**, **Radiation Surveyor**
**Pulsar Harvester**, and **Nebula Tender** are buildable specialist variants with one resistance each.

### Combat and support abilities

- **Adaptive Forcefield:** Reduces incoming damage by 75% while active.
- **Cluster Warhead:** Detonates an area attack at a position, excluding allies.
- **Designate Target:** Adds 50% turret damage against the marked enemy;
  contributions from different sources stack additively.
- **Ion Bolt:** Disables the target's movement and attacks while active.
- **Missile Batteries:** Deploys three temporary missile platforms that attack enemies.
- **Repair Cloud:** Restores 5 hull HP per turn to each friendly/allied unit in range.
- **Capture Unit:** Uses Marines to board and take ownership of an enemy vessel.
- **Drain Antimatter:** Removes up to 30 AM from an enemy tank and transfers fuel
  into the caster's available storage.
- **Microjump:** Repositions within the same sector, subject to collision and field restrictions.
- **Scan for Minefields:** Permanently reveals enemy minefields in range.

### Deployment and link abilities

Position casts require a legal location within local range. Tractor/Guardian
unit targeting and antimatter exchange approach automatically. Cooldowns and finite
durations advance at the caster owner's turn start. Required equipment must be
operational, and activation requires enough AM.

- **Ghost Fleet:** Deploys a persistent radar decoy. Short-range inspection identifies
  it. Each deploying ship can have one surviving emitter across the galaxy.
- **Tractor Tether:** Pulls a smaller allied or enemy ship with Engines, excluding
  wings, up to 200 units per owner turn and stops at 150-unit separation. Each
  pull costs 5 AM; the caster's speed is halved. The link breaks beyond 600 units
  and can be cancelled explicitly.
- **Mine-Clearing Sweep:** Removes up to three mines in total from revealed enemy
  fields along a 200-unit-wide sweep. Remaining mines stay hazardous.
- **Guardian Link:** Redirects 30% of incoming weapon damage, capped at 20 per hit,
  to the guardian. The redirected share is reduced by 25% before guardian defenses.
  It protects an ally, requires continued range, and can be cancelled explicitly.
  A target can have only one incoming link of each type; Guardian chains cannot form cycles.
- **Multiply Antimatter:** Pay 20 AM, then double current fuel in friendly/allied tanks within 500 units in the same sector, including the caster, capped by each tank's capacity. The caster's seed is its fuel after paying the cost. Empty tanks gain nothing. Requires functional storage and an Ability component; the caster must be deployed and enabled. Recipients may be disabled but must have functional storage and be deployed, alive, and outside gas giant atmospheres. Rejects pulses whose total gains do not exceed the 20 AM cost. The caster has a 30-round cooldown; each recipient that gains fuel has a shared 30-round recovery period across all casters. These deadlines survive refits, capture, docking, and saving. The pulse is centered on the caster and needs no target or approach.
- **Nebula Catalyst:** Requires **Sensors and Antimatter Storage**; a Harvester is
  optional. Select a known nebula in the current sector and a position inside it
  within cast range. One 600-radius patch per ship enhances hydrogen fuel savings
  and nitrogen cooling for allies, and oxygen splash damage and dust sensor
  penalties for enemies. Baseline nebula effects continue outside those enhancements.

Ghost emitters have no expiry. Identifying a decoy does not free a deployment slot. Source destruction, capture
or refitting does not reset the cap attached to that deploying ship. Active links
end if their participants cease to meet deployment, equipment, allegiance or range
requirements. See [tactical persistence](SAVE_FORMAT.md#tactical-state) for saved state.

### Carrier and anti-strikecraft abilities

Carrier support affects only the caster's own deployed wings belonging to that
carrier. These five casts are local to the current sector and do not automatically
approach. The caster pays AM; cooldowns and durations advance at its owner's turn
start. Tracking Lock and Flak Barrage require an anti-strikecraft turret.

- **Attack Run:** Select a visible non-wing enemy. Each eligible deployed bomber
  belonging to the carrier and within cast range gets its own run, replacing
  explicit work but preserving stance. Bombers follow the moving target at +50%
  speed and release one double-damage salvo from ready turrets, no earlier than
  the caster owner's next turn. Runs require continued visibility and normal
  weapon range, cooldowns and clear firing paths. If fuel blocks every attempted
  shot, the bomber retries within the run's duration. Stop, replacement orders and
  Emergency Recovery abort without refunds. Queued follow-ups resume afterward.
  Disabled or recovering bombers are ineligible; targeting lists affected wings
  and the work being replaced.
- **Evasive Formation:** One owned deployed wing takes 50% less weapon damage and
  deals 25% less weapon damage. This includes Attack Run salvos and incoming Flak;
  mines and environmental hazards bypass evasion.
- **Emergency Recovery:** One owned deployed wing returns at double speed with
  weapons suppressed. It replaces explicit work and follows the carrier using
  normal docking, routing and capacity rules. Docking removes the boost and
  prevents relaunch until the next owner-turn start. Stop or replacement orders
  abort recovery.
- **Tracking Lock:** The caster's anti-strikecraft turrets deal double damage to
  one visible enemy wing. The lock breaks on lost visibility, sector/range
  separation or changed allegiance. Other units receive no damage bonus.
- **Flak Barrage:** A moving 500-radius aura deals a 4-damage kinetic hit to each
  hostile player's deployed wings inside it after that player's movement phase.
  Stationary wings are affected; allied and docked wings are excluded. Overlapping
  barrages do not stack. Flak uses normal weapon mitigation, evasion, Guardian Link
  and damage XP.

Identical carrier effects do not stack. Effects and unfinished carrier orders end
if the source is destroyed, captured, disabled, hidden, docked or loses required
operational equipment. Carrier command range is checked at activation; Tracking
range and Flak coverage update continuously. The Testing carrier demonstrates
carrier support; the Testing Huge ship demonstrates Tracking Lock and Flak Barrage.

## Exploration and environments

### Visibility and concealment

Dedicated recon designs carry stronger sensors. The Small System Surveyor has
Basic Hyperdrive, the Small Scout and Medium Deep Survey Ship can cross wormholes,
and the Small Sensor Outpost and Medium Sensor Station provide fixed coverage.

Ships and stations provide short-range visual coverage and long-range sector
detection, shared across allies. Owned colonies also provide shared short-range
coverage extending 1,500 units from the body's surface. Terrain penalties scale
this reach, so a colony in Dense Nebula covers 500 units beyond its surface.
Unexplored space is hidden, and explored sectors keep last-seen turn intel until
sensors refresh it. Embedded agents also share their host's sensor coverage with
their owner and allies.

Colony ownership on planets, moons and colonizable asteroids requires current
shared sensor coverage. Long-range sensors reveal ownership throughout covered
sectors. Short-range sensors reveal it when their effective radius touches the
body's solid surface in the same sector, including the boundary. Allied sensors,
infiltrated hosts and Titan Deep Scan contribute normally. Ship cloaking and
concealment do not hide colony ownership. Own and allied colonies remain known
without sensors.

Unobserved worlds show **Owner: Unknown**, regardless of whether they are actually
uninhabited or occupied. After contact is lost, the last observed owner (or
uninhabited status) remains with **Last observed: turn N** and a muted dashed
faction ring. This saved intelligence does not update when an unseen colony
changes hands. Population, base growth rate, defenses and colony activity require current knowledge;
physical traits and population capacity remain available.

Colonization, colonist loading, troop recruitment, bombardment, invasion and colony
infiltration can be ordered using current or last-known ownership. The disclosed
owner must suit the action. Colonization also accepts unvisited colonizable bodies
with unknown ownership; known occupied bodies are ineligible. Other colony actions
require disclosed ownership. Losing contact preserves the order and its approach.
At normal action range, ships wait for shared
sensor contact before acting, blocking following queued work until contact returns
or the order is cancelled. Waiting consumes no action resources; ordinary travel
fuel and upkeep still apply.

Reacquiring contact refreshes ownership and revalidates the mission. A newly revealed
incompatible owner fails the order and stops its approach; following orders remain
queued. Population and defenses are checked with current knowledge before effects
execute. Historical invasion targets show unknown odds; historical loading and
recruitment limits reflect cargo/credits only until population is confirmed.
Immediate fortification upgrades and agent relocation still require current knowledge.

Basic cloaking hides one ship from long-range detection; Advanced cloaking also
covers allies in its area. Nebulae and asteroid fields conceal ships inside them
from long-range sensors, so opponents must close to visual range. Allied
minefields are always visible. Covert equipment and enemy inspection limits are
covered under [covert ships and unit names](#covert-ships-and-unit-names).

### Celestial bodies and dimensions

Collision radii describe solid surfaces; inhibition radii block jumps; effect
radii delimit environmental modifiers. All values below use logical sector units.
Non-solid bodies are permeable except where a field or storm excludes the hull.

| Body | Collision radius | Inhibition radius | Effect radius | Resource or role |
|---|---|---|---|---|
| Star | 750.015; Blue/Red Giants 900 | 3375; Blue/Red Giants 3750; black holes 4500 | See star hazards below | Antimatter harvesting |
| Planet | 562.5; gas giants 675 | 3000; Ferrous 3250; gas giants 3500 | — | Colony or atmospheric hiding |
| Moon | 125.01 | 2250 | — | Colony |
| Colonizable Asteroid | 75.015 | 1500 | — | Colony |
| Metal Asteroid | 75.015 | 1500 | — | Raw metal, base yield 10/turn |
| Comet | 75.015 | 1000 | — | Raw crystal, base yield 10/turn |
| Wormhole | 0 | 1875 | — | Advanced Hyperdrive route between systems |
| Asteroid Field | 0 | 0 | 3600 | Concealment and movement restrictions |
| Ice Field | 0 | 0 | 3600 | Cover and cooling |
| Debris Field | 0 | 0 | 2000 | Cover and abrasion hazard |
| Nebula | 0 | 0 | 3600 | Concealment and subtype effects |
| Storm | 0 | 0 | 3600 | Subtype hazards |

Moons generate in empty hexes exactly one hex from a planet in the same system,
including gas giants. If no eligible hex or planet remains, another nonplanet
body fills the moon's generation slot.

### System generation

Galaxy placement samples positions in the configured distance band around existing
systems, then checks minimum separation from every system and map boundaries.
This supports small spacing ranges without relying on whole-map random hits.
Generation remains seeded and bounded; impossible/crowded settings report the
spacing and map bounds and leave the current campaign intact.

A system of hex radius `R` generates between `R - floor(0.3R)` and
`R + floor(0.3R)` planets, inclusive. Gas giants count as planets; moons do not.
Radius 3 has exactly 3 planets, radius 5 has 4–6, radius 8 has 6–10, and radius 12
has 9–15. Planets occupy distinct distance rings before adding a second planet
to a ring, with at most two per ring. Placement favors separation between planets.

Planet types depend on distance as a fraction of the system radius. The inner
third favors volcanic, greenhouse and ferrous worlds; the middle third favors
Terran and oceanic worlds; the outer third favors ice worlds and gas giants.
Every type can occur in every zone, and star type does not change these chances.

Each system also generates `2R`–`3R` secondary bodies: moons, colonizable and metal
asteroids, comets, asteroid/ice/debris fields, nebulae and storms. The central star
and wormholes are outside both budgets. Each generated body occupies its own hex.
Every system has a colonizable planet and reserves secondary-body slots for
a comet and a metal asteroid. Campaign setup can add Terran homeworlds when
several players share a system; see
[spawn profiles](#spawn-profiles).

Comets have an 85% preference for available outskirts hexes at least
`max(2, ceil(0.65R))` hexes from the center; otherwise they use an available hex
without that preference. Wormholes occupy the outermost available layers and
face their destination systems on the galaxy map. Wormhole pairs generate with
a 70% chance of 100% stability and a 30% chance of 40–95% stability.

After the first system, each system has a 12% chance of generating as a Nebula system.
Dense Nebula fills every sector, including sectors with stars, worlds,
mining bodies and wormholes. Dense Nebula reduces ordinary short-range and
long-range sensors to one third. Long-range coverage is rounded down.
The galaxy map labels these systems with **(Nebula)**.

### Stars

Every system has a central star. Its type multiplies the base antimatter harvest rate.
A functioning Harvester must be within its harvesting range of the star's center
(default 3000 units). Collision, inhibition and harvesting radii are distinct.

| Star type | Harvest multiplier |
|---|---|
| Black Hole | 3.0× |
| Pulsar | 2.5× |
| Blue Giant | 2.0× |
| Neutron Star | 1.8× |
| Yellow Giant | 1.5× |
| Red Giant | 1.3× |
| G-Type | 1.0× |
| White Dwarf | 0.8× |
| Protostar | 0.7× |
| Red Dwarf | 0.5× |
| Brown Dwarf | 0.3× |

Arriving in a black-hole sector doubles the drive's recharge time. Black holes
also inflict 15 base hull damage within the 750-unit event horizon after movement. Pulsars deal 4 base hull damage after movement
throughout their sector, reduce short-range sensors there to one third, and
conceal ships there from long-range detection. Blue and Red Giants use the enlarged collision and inhibition radii in the dimensions table.

### Planetary traits

<!-- BEGIN GENERATED: planets -->
| Planet Type | Colonizable | Max Population | Growth Rate | Passive Metal | Passive Crystal | Antimatter Multiplier |
| --- | --- | --- | --- | --- | --- | --- |
| **Terran** | Yes | 100.0 | 2% / turn | 0.0 | 0.0 | 0.0x |
| **Oceanic** | Yes | 120.0 | 2.5% / turn | 0.0 | 0.0 | 0.0x |
| **Desert** | Yes | 75.0 | 1.5% / turn | 0.0 | 0.0 | 0.0x |
| **Ice** | Yes | 60.0 | 1% / turn | 0.0 | 2.0 | 0.0x |
| **Barren** | Yes | 40.0 | 0.8% / turn | 0.0 | 0.0 | 0.0x |
| **Volcanic** | Yes | 50.0 | 0.8% / turn | 5.0 | 0.0 | 0.0x |
| **Ferrous** | Yes | 70.0 | 1.2% / turn | 8.0 | 0.0 | 0.0x |
| **Greenhouse** | Yes | 35.0 | 0.5% / turn | 0.0 | 3.0 | 0.0x |
| **Gas Giant** | No | 0.0 | 0% / turn | 0.0 | 0.0 | 0.0x |
<!-- END GENERATED: planets -->

Moons support 50 population with 1% growth per owner turn; colonizable asteroids
support 20 with 0.5% growth. Population is clamped to capacity before growth or
growth-sabotage checks. During the owner's income phase, each colonized planet
deposits the passive metal and crystal yields listed above into that player's
treasury. Gas giants cannot be colonized.

### Environmental fields

Field density controls access, speed and cover. An excluded hull routes around
the field, cannot microjump or deploy into it, and stops at its boundary with
`hazard_blocked` if movement would enter it. Wings can traverse all field densities
and are exempt from field speed penalties and debris abrasion, while retaining
cover and cooling. Drag applies once after other engine modifiers; the strongest
overlapping penalty applies. Displayed effective speed includes current terrain.

<!-- BEGIN GENERATED: environment -->
| Field | Density | Largest hull | Effect radius | Speed | Beam cover | Kinetic/missile cover | Turret cooling (turns) | Abrasion (base HP) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Asteroid Field | Low | Large | 3600 | 85% | 0% | 0% | 0 | 0 |
| Asteroid Field | Medium | Medium | 3600 | 75% | 0% | 0% | 0 | 0 |
| Asteroid Field | High | Small | 3600 | 65% | 0% | 0% | 0 | 0 |
| Ice Field | Low | Large | 3600 | 90% | 5% | 0% | 1 | 0 |
| Ice Field | Medium | Medium | 3600 | 80% | 10% | 0% | 1 | 0 |
| Ice Field | High | Small | 3600 | 70% | 15% | 0% | 1 | 0 |
| Debris Field | Low | Large | 2000 | 85% | 0% | 5% | 0 | 1 |
| Debris Field | Medium | Medium | 2000 | 75% | 0% | 10% | 0 | 2 |
| Debris Field | High | Small | 2000 | 65% | 0% | 15% | 0 | 3 |

| Nebula | AM harvest | Propulsion AM | Short-range radius | Long-range hexes | Turret cooling (turns) | Cluster Warhead splash taken |
| --- | --- | --- | --- | --- | --- | --- |
| Hydrogen | 0.4x | 50% | 100% | 100% | 0 | 1x |
| Nitrogen | 0x | 100% | 100% | 100% | 1 | 1x |
| Oxygen | 0x | 100% | 100% | 100% | 0 | 1.15x |
| Dust | 0x | 100% | 70% | 100% | 0 | 1x |
| Dense | 0x | 100% | 33% | 33% | 0 | 1x |

| Hazard | Base amount per owner turn | Target | Area (inclusive) |
| --- | --- | --- | --- |
| Plasma | 8 | hull | Radius 3600 |
| Magnetic | Up to 6 | antimatter | Radius 3600 |
| Radiation | 4 | random non destroyed component | Radius 3600 |
| Dust Nebula | 5% of current AM | antimatter | Radius 3600 |
| Black Hole | 15 | hull | Radius 750 |
| Pulsar | 4 | hull | Whole star sector |
<!-- END GENERATED: environment -->

Asteroid fields provide long-range concealment. Ice and debris reduce incoming
damage of the listed type by the cover percentage **before equipment defenses**;
this does not increase equipment stats. Strongest overlapping cover applies.

Debris abrasion is checked after movement on the ship owner's turn. It requires
positive sublight displacement at **post-drag speed above 50** and a final position
inside the debris field. Arrivals count, even if the remaining distance was short.
Stationary, disabled, fuel-blocked, jump-only and tractor-only ships are exempt.
Crossing without ending inside is safe. Each overlapping debris source applies
its density-based base hull damage separately; active damage reduction can reduce it.

Ice/nitrogen cooling reduces a turret's cooldown reset **when it fires**.
Positive cooldowns have a minimum reset of one; zero-cooldown
designs remain zero. Coolant sources do not stack. Entering or leaving a region
does not recalculate an already running cooldown. All turret types and hulls
benefit; ability cooldowns are unaffected.

### Nebulae and storms

All nebulae conceal ships from long-range detection.

The generated tables above give baseline subtype values. Hydrogen harvesting
requires a functioning Harvester within its harvesting range of the cloud **center**
(default 3000 units); the cloud's effect radius does not extend harvesting range.
Its propulsion discount applies to sublight movement only, not jumps or equipment.
Dust reduces the observer's short-range sensor radius and drains 5% of current
AM from functioning storage after movement each owner turn.

Oxygen affects Cluster Warhead splash, not ordinary missiles, mines, hazards or
component spillover. Apply it once after distance falloff and before mitigation,
without rounding. Overlapping oxygen clouds do not stack.
[Nebula Catalyst](#deployment-and-link-abilities) selectively enhances these effects.

Storms and star hazards apply after movement on each affected owner's turn.
Plasma and black-hole values are base hull damage: equipment defenses do not
mitigate them, but active hull damage reduction still applies. They also damage
deployables. Radiation targets one randomly selected non-destroyed component;
excess damage beyond that component's remaining HP is discarded.

Magnetic storms drain **up to 6 AM**, limited to the remaining fuel in functioning
storage, and suppress the affected ship's long-range sensor projection. They do
not conceal the ship from enemy radar or disable short-range vision. Wings cannot
enter magnetic storms or launch from carriers inside them. Each overlapping hazard
source applies separately.

Environmental boundaries include points exactly on the radius. Hidden and docked
units receive no external environmental modifiers.

### Gas-giant atmospheric hiding

Ships with operational Engines, Tiny through Titan, can enter gas giants. Wings
and stationary stations cannot. Hidden ships disappear from enemy sensors and
maps, cannot interact with outside space or project fields, and cannot be attacked
from outside. Opposing hidden ships cannot detect or attack each other. Upkeep
and existing ability timers continue.

Entry and departure preserve stance and queued work. Hidden ships pause outside
orders and execute only a Leave at the front of the queue.

**Built-in AI and Codex/socket commands:** Use **Enter → queued Leave → queued Move**.
The shared gateway projects atmospheric state and rejects **Enter → Move → Leave**
atomically with `invalid_state`; none of that batch is applied. See the
[automated sequence](CODEX_CONTROL.md#gas-giant-queues).

**Human controls and restored engine queues:** Outside work queued with Shift while
an entry is still approaching can remain behind Enter. Once submerged, placing Leave
behind that work cannot unblock it. Cancel the blocking work or issue a replacement
Leave. Direct engine queues and saves can likewise contain this paused FIFO state.

Queue editing remains available while hidden, and saving preserves the pause.
Departure finds a position 50 units beyond the planet surface, clear of obstacles,
excluded fields and deployed ships, inside the sector boundary. If no safe position
exists, Leave fails with `path_unavailable`; the ship stays hidden and keeps its
remaining queue. An accepted Leave order does not guarantee safe exit placement.

## Intelligence and teams

### Teams and cooperation

Teams are set during campaign setup and remain fixed throughout the match. Players
on the same team are allies; all other players are enemies.

| System | Allied behavior |
|---|---|
| Sensors and cloaking | Share sensor coverage, infiltrated-host vision and Advanced cloak protection |
| Combat and mines | Do not acquire allies as hostile targets; mines and Cluster Warhead exclude allies |
| Support | Repair, refit, refuel, protect and load colonists from allied assets |
| Orbital Defense / Repair Cloud | Share aura benefits and healing; colony support slots are shared |
| Espionage | Infiltration, relocation and sabotage target enemies; sweeps and elimination protect allies |

Right-click menus offer the operations appropriate to the target's relationship.
Hostile abilities such as Capture Unit, Drain Antimatter and Designate Target
reject allies.

### Agents and sabotage

Intelligence ships deploy agents onto enemy units or colonies within 500 units.
For colony hosts, intelligence ranges are measured from the body's surface;
infiltration, extraction and elimination approach outside it. Relocation measures
the gap between hosts' surfaces, and Counter-Intelligence uses the same colony rule.
Orders in operational range execute immediately; otherwise the ship approaches.
Agents can relocate between enemy hosts or be extracted into an owned Intelligence
ship with free capacity. They share the host's sensor coverage with their owner
and allies; infiltrated colonies provide a 500-radius visual area.

| Sabotage | Effect on the host |
|---|---|
| Engines | Maximum sublight speed halved |
| Weapons | Turret damage halved |
| Defenses | Defense mitigation halved |
| Hyperdrive | Hex and wormhole jumps disabled |
| Sensors | Short-range sensor radius halved; long-range coverage disabled |
| Antimatter | Drains half the current fuel from functioning storage once per host per round, even if agents change or leave |
| Economy | Halves the host's base population tax. The infiltrating player receives 25% of base tax. A planet owner earns the full moon bonus. |
| Growth | Population growth halted |

Activate **CI Sweep** in a Counter-Intelligence ship's component panel to reveal
enemy agents on friendly/allied assets within 500 units. It costs 100 credits and
25 AM, with a three-turn cooldown. There is no passive discovery. A CI ship can
eliminate discovered agents within the same operational range.

Infiltrated targets show infiltration/sabotage badges and a sidebar status banner.
Friendly/allied targets with discovered spies show a warning badge. Enemy players
cannot inspect or precision-target Intelligence components.

### Covert ships and unit names

The **Covert Intelligence Ship** has the same visible equipment as the **Patrol
Escort**, plus two hidden agents. It is constructed under the name **Patrol Escort**;
its catalogue title remains distinct. Neither design has cloaking or CI. The
catalogue lists their prices, hull use and upkeep.

Select an owned unit and edit its sidebar name. Names are trimmed, contain 1–30
characters and no control characters; duplicates are allowed. Renaming costs
nothing, preserves orders and equipment, works while submerged or damaged, and
persists through saving. Choose a generic name if you want to conceal an intelligence
role. Automated controllers use [rename_unit](CODEX_CONTROL.md#unit-names-and-covert-ships).

Enemy inspections hide template identity, actual hull use, upkeep, all order layers,
and construction/refit activity. Hull class, capacity, HP and public equipment
remain inspectable; owners and allies retain their access. Equivalent public
equipment does not reveal which twin an opponent sees, though behavior or discovered
espionage can expose its role.

### Communications

Use **Comms** for conversations between players. Transmissions are logged immediately
to `saves/comms.md`. Manual saves also export the campaign's conversations to
`saves/comms/<campaign_id>/comms.md`. Logs include turn, UTC timestamp, participants,
teams and text.

## Storage and troubleshooting

### Saving and loading

Use **Esc → Save Game** to write a JSON campaign under `saves/`. **Load Game** is
available from the main menu and during a match, with the most recently modified
files at the top. Loading validates a separate candidate before replacing the live
campaign. A rejected save leaves play intact.

Autosave is on by default. It saves when a campaign starts and at the beginning of
each new round, after the previous round resolves. **Load Game** labels autosaves
with the saved round, time, and campaign ID. Each campaign keeps its three newest
checkpoints under `saves/autosaves/`. Use **Save Game** to preserve progress made
during the current round. The game logs autosave failures and keeps play moving.

See [Campaign persistence](SAVE_FORMAT.md) for the current format, restoration and
load warnings. AI memory storage is described in
[AI memory and persistence](AGENTIC_AI.md#memory-and-persistence).

### Application preferences

Application preferences are stored separately from campaigns in `preferences.json`
in the same user-data directory listed below, honoring `WORMHOLE_USER_DATA_DIR`.
The defaults are **Automatic** for **Turn summary mode** and **On** for **Autosave**.
Missing preferences use the defaults without creating a file. Invalid preferences
log a warning and use the applicable defaults. Choose **Settings → Autosave** from
either menu and click **Apply**. Turning it off pauses future checkpoints and keeps
the existing checkpoints available. Turning it on resumes at the next campaign start
or completed round.

### Custom-design storage

Custom designs are stored in `custom_unit_templates.json` under:

| Platform | Directory |
|---|---|
| Windows | `%LOCALAPPDATA%/WormholeControl`, falling back to `~/AppData/Local/WormholeControl` |
| macOS | `~/Library/Application Support/WormholeControl` |
| Linux | `$XDG_DATA_HOME/WormholeControl`, falling back to `~/.local/share/WormholeControl` |

Set `WORMHOLE_USER_DATA_DIR` to an **absolute directory** to override the location.
A missing library starts an empty collection without creating a file. Only this
configured library is loaded. To relocate an existing library, close the game and
copy it to the configured directory, preserving any designs already there.

Malformed libraries and storage failures are reported in the log. Repair the file
and restart to reload it. Failed saves, renames and deletions preserve the previous
disk library and registered designs; a failed load blocks writes until a successful
reload. Built-in and Testing template keys and names are reserved even when Testing
is inactive. Libraries that fail current validation are rejected as a whole; diagnostics
identify the fields to repair. See [design validation](SAVE_FORMAT.md#design-validation).

### External design validation

Validate a library without launching the GUI or changing files:

```bash
python scripts/validate_unit_templates.py
python scripts/validate_unit_templates.py "path/to/custom_unit_templates.json"
python scripts/validate_unit_templates.py -c builtin
```

The default is the configured custom library (`-c custom`). `-c builtin` or
`--catalogue builtin` selects `data/unit_templates.json`; an explicit path overrides
the selected catalogue's default file. Output includes the resolved path, errors
grouped by template and field, and counts.

| Exit code | Meaning |
|---|---|
| 0 | Valid library; an empty object `{}` is allowed |
| 1 | Invalid definitions or library structure |
| 2 | File, JSON parsing or command-line error; a missing file is an error |

Validation uses the Designer's complete equipment rules, reports duplicate JSON
keys and never repairs or publishes designs. See [template validation details](DEVELOPMENT.md#template-validation)
for fields, types, derived values and the Python API.

### Logs and recovery

Each run writes `game.log` in the root folder. Check it for storage and runtime
failures.
Normal logging omits detailed movement/order traces. Set `DEBUG_LOG=true` before
launching to enable movement and order diagnostics. Set `DEBUG_ROUTE_PREVIEWS=true`
as well to include speculative route calculations.
`game.log` rotates at 5 MiB with three backups. The control launcher's raw stderr
rotates between launches; see
[control diagnostics](CODEX_CONTROL.md#transport-and-process-behavior).
Generated unit mentions in file and console logs include the unit's
current name and ID, for example `Scout (id:42)`, so identically named ships can
be distinguished. Design names and quoted communications retain their original text.
AI telemetry and developer-feedback files are documented under
[AI failure behavior](AGENTIC_AI.md#failure-behavior). For rejected commands,
uncertain transport outcomes or partial execution, follow
[Codex recovery distinctions](CODEX_CONTROL.md#recovery-distinctions).

## Titan hull and strategic abilities

[Titan rules](TITANS.md) define the complete acquisition, equipment, economics,
movement, combat, recon, strikecraft and persistence contracts. The public
Flagship and Citadel occupy one surviving/reserved slot per player. Their Core
costs 100 hull; each Titan power costs 25 hull inside Abilities. Core removal
requires removing its dependent powers first.

Use the sidebar to choose a power. For Deep Scan, right-click a hex in system
view or a location in sector view; for Fleet Jump, navigate to an explored hex
and right-click an explicit arrival position. The sidebar previews gathered
ships, replaced orders, scan coverage, charge progress and enduring cooldowns.
Titan effects execute before movement at owner End Turn. Active Aegis is drawn
as a radius; boosted strikecraft receive a ring and bonus details.
