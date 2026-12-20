# Wormhole Control playtest · 200 rounds against the live OpenAI opponent

**20 December 2026 · Campaign `90fc7012` · Revision `59b6e79`**

Vega Watch captured Planet 14 and held **five of seven colonies** when I stopped at the start of R201. Both teams were still active. The controller completed 200 End Turns and Redshift delivered 200 accepted plans. Three plans needed an automatic repair. No skips, manual recoveries, partial commits or crashes occurred.

**I would fix mining cancellation and repeated sabotage first.** A stopped miner kept producing resources even after a save and reload. Repeating antimatter sabotage cut a ship's fuel to a quarter before its owner could respond. The other three high-priority findings concern stale travel destinations, rejected long-range attacks and AI orders that cancel an emergency delivery in the same plan.

The report covers [five high-priority findings](#high-priority-gameplay-and-planning-findings), [orders and controller feedback](#orders-navigation-and-controller-feedback), [AI decisions and memory](#opponent-decisions-and-memory), [live request usage](#live-ai-performance-and-cost-drivers), [successful tests](#what-worked-and-how-it-was-checked) and [coverage limits](#coverage-and-limits).

| At the R201 opening | Vega Watch · Codex | Redshift · OpenAI |
| --- | ---: | ---: |
| Colonies | 5 | 2 |
| Population | 270.00 | 62.97 |
| Units in sectors, including stations | 20 | 13 |
| Credits | 3,393.70 | 388.92 |
| Metal | 1,051.50 | 1,129.00 |
| Crystal | 238 | 391 |

## Test conditions and evidence

I launched the visible game with `DEBUG_LOG=true` through `.venv\Scripts\python.exe game_control.py -` and sent JSON over stdin. Subsequent requests used `--no-launch`. I played from the Codex observations, letting long-running orders advance between decisions. I checked outcomes against debug logs, saves, AI telemetry and memory. All game changes went through the controller.

- I chose a Normal two-player match, opposing teams, seed 42, two radius-3 systems and random home assignment. Vega Watch started in Gliese 581 and Redshift in Betelgeuse. Each received 20,000 credits, 1,000 metal and 500 crystal. Population was set to 50 and capped by homeworld capacity. The seed describes the opening. Future live plans and combat outcomes can differ.
- Windows, Python 3.12.14, pygame-ce 2.5.7, OpenAI SDK 2.54.0, socket protocol 4, observation 63 and save version 4.23. The game launched at 15:29:32 local time. Play ran from 15:30:14 to 16:15:36, including inspection pauses.
- **R** means the numbered round. Actions resolve during that round and usually appear in the next opening briefing. **AM** means antimatter. Unit and body numbers are campaign IDs. Opponent balances and exact fuel figures in this report come from save inspection.
- Local evidence includes `game.log`, `saves/control_stderr.log`, `saves/ai_telemetry.jsonl` filtered to this campaign and snapshots of `saves/agent_memory/90fc7012/4f306ed0/memory.md`. The current memory file is a rolling export. The ignored local folder `.cache/wc2012/` holds opening observations (`tNNN.gz`), opponent memory snapshots (`mNNN.gz`), autosave snapshots from R20 (`sNNN.gz`) and a request journal.
- Manual checkpoints in `saves/` use `playtest_90fc7012_rNNN.json`. Use **033** for queued orders and the bay, **077** for mining, **149** before the invasion, **159** for pursuit, **194** for low-fuel mines and **201** to resume. These are local saves. End Turn after loading can trigger another paid request.

## High-priority gameplay and planning findings

### A stopped miner keeps extracting whenever space opens · High

The controller received a successful Stop and an empty order list, yet the miner kept working. This affected both players. The R77 manual save reproduces it.

| Round | Miner 46 in Gliese 581 [-3, 2] | Raw metal |
| --- | --- | ---: |
| 74 | Issued `cancel_orders` during `continuous_mine` at Metal Asteroid 6. History event 33 recorded cancellation. | 70 |
| 75–77 | No active or queued work. The mining component still referenced body 6. | 80 → 90 → 100 |
| 77 | Saved, returned to the menu, reloaded and issued `unload_resources` at refinery 49. | 0 |
| 78–80 | R78 reported “Idle after finishing orders”. No new mining command until after the R80 observation. | 10 → 20 → 30 |

To reproduce from the save, load `playtest_90fc7012_r077.json` and submit `{"type":"unload_resources","unit_ids":[46],"target_id":49}`. Inspect after End Turn. The idle miner should stay empty. Redshift independently replaced miner 37's continuous order with an unload at refinery 41 on R70. On R71 it was idle with 10 new raw metal before Redshift reissued mining. See the R70–71 telemetry and the `unit_components.mining` records for 46 at 15:43:33–15:44:34 local time.

[MineOrder](unit_orders/mining.py#L63) sets the target and clears it on full completion. [MiningComponent.update](unit_components/mining.py#L97) checks the stored target, capacity and range without requiring a live order. Clear the mining target on cancellation, replacement and failure of the owning action. Reconcile stale targets on load. Cover Stop, cancelling the parent, immediate unload, reload and resuming a valid loop in tests.

### Same-turn antimatter sabotage stacks on demand · High

Ship 50 completed infiltration of Moon 23 on R143. I enabled economy sabotage at the R144 opening. At R146 I relocated agent 0 onto Colonizer 32. Two separate fresh requests for `{"type":"sabotage","unit_ids":[],"agent_id":0,"sabotage_type":"antimatter"}` both succeeded before End Turn. The debug log records drains of 40.9 and 20.5 AM. Opening saves R146 and R147 confirm **81.875 → 20.46875 AM**. Extracting the agent in the same round left that drain intact. The controller kept offering the active effect.

[The rules](docs/REFERENCE.md#agents-and-sabotage) describe an immediate half drain. [The implementation](domain/units.py#L304) applies it on every selection. This lets a controller reduce fuel geometrically before the target gets a response. Give the pulse a per-host or agent cooldown that survives mode changes, extraction and reload. Test repeats with fresh IDs and in one batch. Also filter or annotate effects without a matching subsystem. I successfully set weapons sabotage on the same colonizer, whose public components showed no turret.

### Long-range hull attack rejected where a shorter shot is legal · High

At the start of R53, Artillery Frigate 47 in Gliese 581 could see Redshift Colonizer 32 at (1200.22, 0) in Betelgeuse [2, -1]. The frigate's functioning long-range missile had range 1,200 and the second turret had range 300. Standard Attack offered 32. The long-range list was empty and the action was missing from legal commands.

* `{"type":"attack_long_range","unit_ids":[47],"target_id":32}` failed preflight with `path_unavailable`.
* Adding `"target_component":"Engines"` to that command succeeded in the same position, despite halving the range. The component was public under ordinary Attack. The log for Move 238 shows an outward destination at (1795.22, 0) with a 595-unit standoff.

The [range check](unit_targeting.py#L110) subtracts five, then the [travel estimate](antimatter_logistics.py#L413) subtracts another five and measures from the exit wormhole's local origin. That puts the hull preview near (10.22, 0), inside Moon 23's 125.01 radius plus clearance. [Actual movement](unit_orders/movement.py#L445) chooses the outward side of an inhibition field for remote targets. An outward hull approach near (2395.22, 0) is clear. A shorter legal approach would also put the long-range weapon in range.

Use the same safe endpoint selection and one margin for preview and execution. Search viable points within reach before rejecting. Test both target modes against this geometry and include legal component-only shots in discovery. Otherwise a planner that follows the catalog never sees a working command.

### An infiltrator keeps heading to a ship's old sector · High

At R149 I sent 50 to infiltrate Interceptor 62 in Betelgeuse [3, -1]. The interceptor jumped into the infiltrator's sector [2, -1] by R154 and closed the distance. At the R157 opening the two ships were only 417 units apart, inside the 500-unit range. Ship 50 continued the old outbound leg for two more turns while under fire.

In `playtest_90fc7012_r159.json`, compare 50's current order to `command_options.infiltrate_unit.approach_quotes["62"]`. The current order still had **9 turns / 14.05 AM** left, including egress and a jump. The fresh quote was **0 turns / 0 AM** at a separation of 193. I reissued `{"type":"infiltrate_unit","unit_ids":[50],"target_id":62}`. History events 86 and 87 cancelled the old root and completed the new one immediately. Agent 2 appeared on 62.

[The approach](unit_orders/movement.py#L381) caches a resolved endpoint. [Order updates](unit_orders/base.py#L213) run children before the parent can recheck range. Invalidate the child when a visible target changes sector or enters service range. Test the same crossover for other unit-directed support orders, with separate handling for lost contact.

### An accepted AI plan cancelled its own emergency fuel delivery · High

In the R135 opening state, Flak Escort 56 had **0.45117 AM**, below the 1 AM shot cost. Kinetic Frigate 58 had 126.5 AM and was about 91 units away, within the 200-unit exchange range. Redshift issued these operations in order.

1. `give_antimatter` from 58 to 56, queue false.
2. `attack` with 58 and 48 against 50, queue false.

All three unit operations were accepted. R135 receipts list both commands on 58 as issued. Its history event 46 records the transfer as cancelled. At R136 the donor had moved and the recipient still had 0.45117 AM. On R139 Redshift ordered 56 to attack Bomber Wing 61. The escort stayed at that balance for **26 consecutive openings, R135–160**. Harvester 33 finally delivered 25 AM by R161. Later, on R178, Redshift used 64 to refuel 48 successfully. That transfer delivered 40 AM by R181.

The second explicit order legitimately replaced the first before transfer. Flag unqueued replacements of newly issued, still-pending work during plan review. For this case, cap the donation and queue 58's attack separately, letting 48 attack immediately. Retain the ability to replace intentionally and exclude immediate effects. Show “superseded in this batch” in receipts, and check delivery against next-turn fuel and terminal history.

## Orders, navigation and controller feedback

### Mine deployment fails immediately with no useful reason · Medium

Minelayer 69 laid an anti-ship field on R187 and deployed a queued anti-strikecraft field after moving on R191. On R194 five more fields at one position cost 1,500 credits and 100 AM. The fields each showed five mines and a 300-unit radius. Two independent failures produced the same feedback.

- **Insufficient fuel.** With 8 AM remaining, `lay_minefield` was still in `legal_commands` and offered both types without costs. From `playtest_90fc7012_r194.json`, issue `{"type":"lay_minefield","unit_ids":[69]}`. The command returned accepted and applied. The immediate terminal outcome in event 114 was `failed` with reason `failed`. Only the debug log explained the 20 AM requirement.
- **Full sector.** After a 35 AM refill in two installments and a successful eighth field, 69 had 23 AM left on R199. A ninth field failed identically in event 118. The log identified the separate 8/8 sector limit. Neither failure charged resources. The following briefings both said “Idle after finishing orders”.

[Issuance and execution are distinct](docs/AGENTIC_AI.md#commit-guarantees-and-lifecycle-feedback). Add cost, current shortfall and visible sector capacity to [the options](game_ai/rules.py#L618). Propagate safe reason codes from [the component](unit_components/minelayer.py#L74) through [the order](unit_orders/minelayer.py#L44). Avoid disclosing hidden enemy fields. Recheck on arrival for queued deployments.

### Remote construction loses five movement steps · Medium

On R29 I queued a Metal Refinery Station for Constructor 27 at Gliese 581 [-3, 2], (330, 0). Its 500-unit range covered the site at the R42 opening, when it was at (800.15, 0). It stayed in `approaching` through R46, spent another 2.5 AM, and reached (330, 0) at R47 with the first construction step still to come. The hull and site then coincided.

[ConstructOrder](unit_orders/construction.py#L76) computes a stand-off for local movement but sends a builder in another sector to the exact site. Recheck range on arrival in the destination sector and stop as soon as the fixed site is reachable. Keep the site unchanged. Test identical sites with local and remote starts.

### Debris travel overstates fuel despite correct travel time · Medium

On R98 Hazard Escort 57 had 88 AM after jumping to the center of medium Debris Field 10. Its 800-unit leg stayed entirely in the field. The journey showed 11 owner turns, 27.5 AM remaining and 0.38 AM for the next movement step. With Hazard Shielding enabled, the ship used exactly 0.375 propulsion and 2 upkeep per step. At R109 it was at (800, 0) with 61.875 AM before any transfer. Actual consumption was **26.125**, an overestimate of 1.375. Abrasion took 0.5 HP per movement as expected. Unshielded ships 29 and 59 took 2 HP per qualifying move.

[The estimate](antimatter_logistics.py#L317) applies drag to duration and uses base speed for propulsion. [Resolution](turn_processor.py#L370) uses post-drag speed and a local fuel multiplier. Reuse that calculation for the quote, including hydrogen discounts. Test a leg fully inside a field first, then one crossing the boundary. An overstated quote can make a viable delivery look unaffordable.

### Destroyed targets can leave confusing attack state · Medium

On R125 ship 50 destroyed Patrol Escort 52. Its own attack completed. The R126 briefing confirmed the loss, yet Wing 42 still showed an active `attack_long_range` with unavailable target, an active Move and waypoint, and suspended stance. On R127 its history showed event 64, a generic cancellation dated R126. I gave it no replacement order in between. The R59 contact loss for Frigate 47 produced the useful `target_not_visible` reason and promoted its queued move.

[Combat visibility checks](unit_orders/combat.py#L96) deliberately distinguish dead targets from lost contact. Settle other attacks on a confirmed kill before the next observation or make the pending cleanup clear. Expose a terminal reason such as “target already destroyed” only when the viewer knows the loss. Test two attackers arriving at different times.

### Two colony catalogs answer different questions · Medium

At R2, ship 28 already carried 20 colonists and could legally colonize. `action_catalogs.colonization_target_ids` was empty. Its own `command_options.colonize.target_ids` listed 16, 23, 14, 9, 12 and 8. Moon 12 was unknown, the R1 load-and-settle queue worked, and the R29 briefing confirmed the colony. [The global list](game_ai/observation.py#L262) requires current, confirmed vacancy. [The ship list](game_ai/rules.py#L447) allows exploration. On R1 the global source also advertised 50 available population on world 4, while 26 was exportable after the reserve.

Label global entries as confirmed vacant sites and current population. Expose exportable population separately and direct planners to each ship's reachable targets, including unknown sites. Keep unknown ownership private.

### Recommended load and remainder disagree · Low

At R29 Moon 12 had 20.2 people. Ship 28 received a recommended load of 10 and a recommended remainder of 10.1. Loading exactly 10 left **10.2**, confirmed by the immediate `loading_outcome` (event 8). The reserve check correctly rejected 10.21. Across 201 opening observations, 412 recommendations on 197 openings had a mismatch, including repeated targets. At R51 the same moon had 12.6961, with a recommendation to load 2 and retain 10, which would actually leave 10.6961.

[Population advice](game_ai/colony_planning.py#L16) floors the load but reports the pre-rounding target for retention. Return current population minus the final recommendation, or label the independent target as a threshold. Test fractional growth and limited hold space.

### The briefing footer is easy to misread · Low

The [briefing window](turn_briefing.py#L416) starts at End Turn as documented. R2 showed +23.59125 credits alongside a fortification event, although starting credits fell from 20,000 to about 17,941.59 after the upgrade and two builds. R30 reported +1.599371 population even though the R29 immediate load of 10 took opening-to-opening population from 80.09485 to 71.69422. Both figures reconcile using the post-command baseline. Label the window explicitly and provide planning debits or an opening-to-opening delta so a planner can balance the full turn.

### Missing context on the owner's extraction and transfer orders · Low

During R171 I extracted agent 2 and queued retrieval of agent 1. On R173 my own `intelligence` still located agent 1 on Moon 23, yet 50's active `extract_agent` showed empty parameters and progress. Its Move child said the target was unavailable. [Order serialization](game_ai/order_view.py#L250) deliberately redacts private operations. Show the owner a stable reference and distance or ETA when that same observation already discloses the host. Keep allied and enemy views restricted.

For fuel, R169 event 91 marked 51's requested 30 AM transfer to 39 complete. The recipient actually gained 21.375 AM. The queued harvesting route correctly protected 23.125 AM for the return. Report requested, delivered and limiting reason on terminal transfer events, as already done for colonist loads. This would let a planner distinguish a capped delivery from a full one without subtracting balances across turns.

### Random homeworlds give unequal openings · Balance

The [population cap](game_setup.py#L69) gave Vega Watch 50 people on oceanic Planet 4 (capacity 120) and Redshift 40 on barren Planet 16 (capacity 40). After both exported 20, the home populations before growth were 30 and 20. The Gliese 581 system also contained four of the seven colonizable bodies. This limits what the final score says about player strength. Show the effective starting population during setup or offer a balanced-start option. For AI comparisons, replay with the homes swapped.

## Opponent decisions and memory

### Repair succeeds, but the same build error recurs · Medium

Redshift asked stationary Shipyard 30 to place a Civilian Habitat outside its 500-unit range on R27. The whole plan failed preflight with `target_out_of_range`. One repair preserved the miner's instruction and fixed the build. R110 memory still contained the precise lesson for unit 30, yet R111 repeated the error for an Interceptor. On R94 a two-ship stance plan included `attack_same_system` for Orbital Bastion 55. After `capability_unavailable`, Redshift switched to a legal attack by 56 against Wing 42.

Show a few prevalidated site coordinates for stationary builders, refresh them against occupied terrain, and put the most relevant lesson alongside that builder. Restrict stance choices per actor. These three extra requests alone accounted for **245,339 input tokens**.

### Combat memory duplicates losses and changes dates · Medium

Redshift correctly removed the commitment to attack our destroyed Frigate 47. Its R118 important events listed that single R117 destruction twice, once with `(id:47)` and once with a plain 47. The R119 export had one correct entry. The R120 export moved the destruction to R120 and listed the actual R120 loss of Bomber Wing 45 twice. The briefing and terminal orders distinguish both losses. Unit 47 never returned. Similarly, the R144 memory correctly located an attack on Colonizer 32 at Moon 23. By R149 the text described an attack on the moon itself.

[Loss reconciliation](game_ai/memory.py#L69) compares complete sentences for deduplication. Replacing the list in later plans also allows the original date to drift. Keep confirmed events keyed by subject, event kind and original round. Merge any generated wording under that identity. Preserve one slot per loss in the 16-entry memory. Store combat targets as IDs too. The R78–83 commitment describing Escort 52's interception of Frigate 47 lacked the documented `[target:47]` marker until R84.

### Diplomatic terms drift and repeated questions · Low

The R2 truce excluded armed patrols through R35. Redshift's R30 message invoked it against an unarmed scout. Redshift sought clarification of our intentions on R54, R56 and R59 while contact changed, then asked about the carrier again on R61 after the R60 reply. Preserve participants, exclusions and expiry as explicit fields. Suppress equivalent questions while a reply is pending unless the new contact materially changes the request.

There was useful follow-through. Redshift redirected its escort after my objection on R60, distinguished reciprocal scout passage through R100 from a military ceasefire on R73, and on R170 paired its acceptance of a combat pause with full Stop on 48, 56, 58, 62, 64 and 67. R175 asked about our forces near “our colony” in the context of [3, -1], despite the recorded loss of Planet 14. It acknowledged the correction on R176. No combat appeared during R170–185. With my weapons still silent, Redshift ordered five ships to attack 50 on R186. Its timing was exact.

## Live AI performance and cost drivers

The integrated `gpt-6-luna` opponent used low reasoning effort and up to two repair retries. Each of the 200 rounds ended in exactly one accepted plan. **197 succeeded on the first attempt**. Each of the other three succeeded on its first repair. The table counts all requests for usage and latency. Commands and zero-command plans count accepted plans only.

| Rounds | Requests | Commands | Zero-command plans | Input tokens | Cached input | Output tokens | Mean seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1–50 | 51 | 23 | 35 | 3,251,628 | 1,998,550 | 30,236 | 3.66 |
| 51–100 | 51 | 26 | 31 | 3,874,119 | 2,038,521 | 41,768 | 4.63 |
| 101–150 | 51 | 32 | 29 | 4,677,179 | 2,038,521 | 50,971 | 5.69 |
| 151–200 | 50 | 23 | 33 | 4,878,347 | 1,998,550 | 39,286 | 4.91 |
| **Total** | **203** | **104** | **128** | **16,681,273** | **8,074,142** | **162,261** | **4.72** |

Uncached input totaled **8,607,131 tokens**. Output includes 61,110 reasoning tokens. Median request latency was 4.56 s, p95 was 7.09 s and the maximum was 10.05 s. Telemetry recorded 958.3 s of combined request latency and 114 applied operations. It did not supply the account's billed amount.

### Full planning requests on quiet rounds · Medium

The 128 decisions with no commands accounted for **5,383,582 uncached input tokens**, 62.5% of all uncached input. These decisions often preserved useful construction, service routes, combat or treaty commitments. The dynamic request grew from 56,090 characters on R1 to 185,629 on R200, including 102,682 for units. The cached prefix stayed at 39,971 tokens after the first request.

Offer an opt-in, time-limited instruction to continue current orders until a named event. Wake on contact changes, damage, a fuel threshold, a failed or finished order, incoming messages, an expiring agreement or a short maximum interval. Keep the player able to interrupt. Measure actual avoided requests alongside missed responses before enabling this by default.

### AI memory size is always reported as two characters · Medium

[PlanningRequest.to_dict](game_ai/adapters/base.py#L81) writes `long_term_memory`. [The metric](game_ai/prompt_context.py#L236) reads `memory` with an empty-object fallback, so it measures `{}`. All 203 live telemetry rows reported 2. The existing [empty memory test](tests/test_compact_planning.py#L121) cannot detect this. The in-game opponent remembered the negotiations and retained repair lessons.

I checked the serializer offline using socket observations and the AI's saved memory as test inputs. After expanding shared references, R33 and R77 contained 3,290 and 7,026 serialized memory characters respectively. Both metrics were 2. These figures describe the offline fixtures only. Measure the actual serialized field before factoring and add a nonempty Unicode fixture for initial and repair requests.

### All constructor prices become exceptions · Medium

[The compact planner](game_ai/prompt_context.py#L195) keys base prices by display `name`, then looks them up by `template_name`. For example, “Constructor” and `CONSTRUCTOR_MK1` never match. Each R1 builder sent 86 price exceptions even though all 86 costs matched the catalog. Only two entries per builder needed nonzero shortfalls. This also asks the model to reconcile display names in availability lists with machine keys in command options.

For an offline comparison I expanded the dynamic message, removed only resource costs identical to the shared template, retained nonzero shortfalls, dropped rows containing just the key, then ran the same shared-value factoring again. The baseline re-encoded to the original length.

| Socket fixture | Dynamic characters before | After | Saved |
| --- | ---: | ---: | ---: |
| R1 | 55,774 | 47,653 | 8,121 |
| R33 | 127,906 | 115,906 | 12,000 |
| R77 | 221,642 | 208,200 | 13,442 |
| R201 | 220,502 | 213,312 | 7,190 |

Use the machine key throughout the compact catalog and availability join. Test equal costs, an actual differing price, and one independently insufficient resource. These are character savings after deduplication. Token and invoice savings would need separate measurement.

## What worked and how it was checked

| Area | Evidence from the campaign |
| --- | --- |
| Controller | A valid rename plus a move into a star failed atomically on R2. The corrected UTF-8 name `Andromeda Ω` persisted. A stale End Turn failed. An identical mutation retry on R12 returned the cached result. A one-second wait on R44 returned `ready=false` during planning, then a longer wait succeeded. |
| Construction and orders | Reservation and refund checks on R12, editing an active patrol without restarting its leg and cancelling blocked queued work on R13, and both weapon and defense overrides on Frigate 47. Clearing explicit orders preserved stance on R134. Full Stop cleared combat and stances for five ships on R170. |
| Persistence | Save, menu and load on R33 and R77 reproduced the entire observation with a new turn token. Both duplicate save attempts returned `save_exists`. Checked the save listing, autosaves and `export_state`. |
| Visibility | Ordered enter, leave and bombard after the validator rejected a submerged move. Confirmed hidden contact rejection for Scout 36 on R51 and contact loss for 47's target on R59. Historical colony information allowed approach with unknown invasion odds. |
| Carrier and combat | Docked both wings, caught the same-turn relaunch lock, dismantled one and built its replacement. After the R134 carrier loss both surviving wings reported `carrier_unavailable`. Redshift used tracking lock and flak barrage on R117, and later sent interceptors against the wings. |
| Logistics and terrain | Exercised refinery unloading, automatic fuel priority, capped Give, Take, nearby resupply, a manual continuous shuttle, self-repair and repairs to other owned ships, debris shielding and gas giant travel. Stabilizing 25 raised effective stability on both ends from 86% to 100%. |
| Siege and recovery | Four bombardments took Planet 14 to 25% readiness. R149's invasion roll was 63.9% against a 76.8% threshold. Ten of 40 troops died and fortification fell from 3 to 2 on capture. Upgraded and recruited 10 on R150. Readiness reached 100% by R158. |
| Intelligence | Deployed, relocated, extracted and reused capacity. Economy sabotage added 2.353 credits to projected income, relocation cleared the old effect, growth sabotage froze Moon 23 at 19.2031 population, extraction restored growth by R184, and the enemy identified our covert ship by its public Patrol Escort name. |

Redshift built and fortified two colonies beyond its homeworld, established mining and fuel service, and redirected interceptors after losing Planet 14. Its R186 decision to send five units after one escort, including four in a different sector, left nearby threats free to attack. It retasked three ships to 66 on R187. Both Interceptor 62 and Escort 48 attempted late withdrawals and died on R198 and R200. Consider comparing time to intercept and incoming damage before committing an entire formation or waiting to retreat.

## Coverage and limits

I submitted **171 commands across 44 of 56 command types** in 63 distinct accepted batches. This excludes the duplicate ID replay and 12 rejected command requests. The accepted batches applied 183 operations, including the two mine orders that failed during execution. Most rejections were boundary tests. R53's hull attack exposed an unexpected failure.

I audited all 201 opening observations, including the final one. Treasury minus reservations matched available resources, reservation rows reconciled, upkeep totals matched the breakdown and owned fuel stayed within tank bounds. I found no duplicate IDs in a single unit list or terminal history, no missing briefing entries flagged by the omission counter, and no enemy order, storage balance or intelligence component in the checked enemy unit views. The session's control log contained no warning, error, critical or traceback entries.

The test covers the local JSON controller and one Normal 1v1 campaign. I did not assess rendering, mouse selection, accessibility, team play, all hulls or an eventual victory. I did not intentionally interrupt the provider, force a commit exception or exercise failed-turn recovery. For a follow-up, use deterministic fixtures for partial commits, allied intelligence visibility and AI recovery. Test sector selection at overlapping positions using the R32 example of Scouts 35 and 36 at (125, 0). The controller could distinguish them by ID.
