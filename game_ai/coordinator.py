"""Non-blocking orchestration of one complete AI player turn."""

from __future__ import annotations

import json
import logging
from concurrent.futures import Future
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from .adapters.base import (
    PlanningOutputError,
    PlanningProvider,
    PlanningRequest,
    PlanningResult,
    RepairContext,
    RepairIssue,
)
from .adapters.openai_responses import OpenAIResponsesProvider
from .diplomacy import DialogueReview
from .commands import CommandGateway, CommandResult
from .contracts import TurnPlan, ContractError
from .memory import AgentMemory, write_memory_sidecar, rejection_lessons
from .observation import build_observation
from .planning_runtime import AsyncPlanningRuntime, PlanningHandle, PlanningRetirementError
from .runtime import (
    DEFAULT_REASONING_EFFORT,
    DEFAULT_REPAIR_RETRIES,
    get_runtime_config,
    normalize_repair_retries,
)
from player_controller import PlayerController
from .quiet_turns import QuietWindow
from .provider_errors import classify_provider_error, MESSAGES
from .progress import AIAttemptStatistics, AITurnProgress

logger = logging.getLogger(__name__)


class AgentTurnCoordinator:
    """Owns background planning while keeping all game mutations on the main thread."""

    def __init__(
        self,
        game: Any,
        *,
        provider: PlanningProvider | None = None,
        on_progress: Callable[[AITurnProgress | None], None] | None = None,
        clock: Callable[[], float] | None = None,
    ):
        self.game = game
        self._clock = clock if clock is not None else lambda: perf_counter()
        self._on_progress = on_progress
        self._progress: AITurnProgress | None = None
        self.provider = provider if provider is not None else OpenAIResponsesProvider()
        self._runtime = AsyncPlanningRuntime(self.provider)
        self._closed = False
        self._quiet_windows: dict[tuple[str, str], QuietWindow] = {}
        self._auditing = False
        self._generation = 0
        self._request_generation = 0
        self._handle: PlanningHandle | None = None
        self._planning_status = ("thinking", "thinking…")
        self._future: Future | None = None
        self._request: PlanningRequest | None = None
        self._base_request: PlanningRequest | None = None
        self._turn_token: tuple[str, str, int] | None = None
        self._repair_attempts_used = 0
        self._rejection_lessons = []
        self._max_repair_retries = DEFAULT_REPAIR_RETRIES
        self.state = "idle"
        self.status_message = ""
        self.last_error = ""
        self.last_error_category = None
        self._failure_identity = None
        self._attempt_started = None

    @property
    def is_busy(self) -> bool:
        return self.state in {"thinking", "repairing", "applying", "cancelling"}

    def _current_identity(self) -> tuple[str, str, int] | None:
        player = getattr(self.game, "current_player", None)
        if (not getattr(self.game, "game_started", False) or player is None
                or player.controller != PlayerController.OPENAI):
            return None
        return str(self.game.campaign_id), str(player.agent_id), int(self.game.turn_number)

    def progress_snapshot(self) -> AITurnProgress | None:
        """Return only current-generation numeric/public metadata, never live game data."""
        progress = self._progress
        if (progress is None or progress.generation != self._generation
                or progress.identity != self._current_identity()):
            return None
        return progress.sample(self._clock())

    def _notify_progress(self, progress: AITurnProgress | None) -> None:
        if self._on_progress is not None:
            try:
                self._on_progress(progress)
            except Exception as exc:
                # Presentation failure must not interrupt commit or leak payloads.
                logger.warning("AI progress presentation failed (%s).", type(exc).__name__)

    def _begin_progress(self, phase: str) -> None:
        player = self.game.current_player
        config = get_runtime_config(getattr(player, "ai_reasoning_effort", DEFAULT_REASONING_EFFORT))
        now = self._clock()
        self._progress = AITurnProgress(
            campaign_id=str(self.game.campaign_id), agent_id=str(player.agent_id),
            generation=self._generation, player_name=str(player.name),
            turn_number=int(self.game.turn_number), model=config.model,
            reasoning_effort=config.reasoning_effort, phase=phase,
            turn_started_at=now, phase_started_at=now, sampled_at=now,
            repair_limit=normalize_repair_retries(getattr(player, "ai_repair_retries", DEFAULT_REPAIR_RETRIES)),
        )
        self._notify_progress(self._progress)

    def schedule_current_turn(self) -> None:
        """Begin the visible handoff delay without submitting provider work."""
        if not self._closed and not self.is_busy and self._current_identity() is not None:
            self._begin_progress("scheduled")

    def _set_phase(self, phase: str, *, error_category: str | None = None) -> None:
        if self._progress is not None:
            self._progress = self._progress.transition(
                phase, self._clock(), repair_attempt=self._repair_attempts_used,
                repair_limit=self._max_repair_retries, error_category=error_category,
            )
            self._notify_progress(self._progress)

    def _finish_attempt(self, *, status: str, usage=None, latency_seconds=None) -> None:
        if self._progress is None:
            return
        now = self._clock()
        started = self._attempt_started if self._attempt_started is not None else now
        self._progress = self._progress.with_attempt(AIAttemptStatistics.from_usage(
            attempt_index=self._repair_attempts_used, started_at=started, finished_at=now,
            latency_seconds=latency_seconds if latency_seconds is not None else max(0.0, now - started),
            status=status, usage=usage or {},
        ))

    def start_current_turn(self) -> bool:
        if self._closed or self._future is not None or not getattr(self.game, "game_started", False):
            return False
        player = getattr(self.game, "current_player", None)
        if player is None or player.controller != PlayerController.OPENAI:
            return False
        self._repair_attempts_used = 0
        self._max_repair_retries = normalize_repair_retries(
            getattr(player, "ai_repair_retries", DEFAULT_REPAIR_RETRIES)
        )
        self.state = "thinking"
        self._set_end_turn_enabled(False)
        if self.progress_snapshot() is None or self._progress.phase != "scheduled":
            self._begin_progress("preparing")
        else:
            self._set_phase("preparing")
        try:
            observation = build_observation(self.game, player)
            memory = AgentMemory.from_dict(getattr(player, "ai_memory", None))
            DialogueReview(observation, memory)
            memory.reconcile_combat_losses(observation.get('turn_summary', {}),
                                           systems=observation.get('systems', ()), units=observation.get('units', ()))
        except Exception as exc:
            logger.error("AI turn preparation failed (%s).", type(exc).__name__)
            self._fail("The AI turn could not be prepared.")
            return True  # Handled failure: do not invoke the scheduler's skip fallback.
        request = PlanningRequest(
            campaign_id=str(self.game.campaign_id),
            agent_id=str(player.agent_id),
            player_name=str(player.name),
            turn_number=int(getattr(self.game, "turn_number", 1)),
            observation=observation,
            memory=memory.to_dict(),
        )
        key = request.campaign_id, request.agent_id
        window = self._quiet_windows.pop(key, None)
        mode = getattr(player, "ai_quiet_mode", "off")
        self._auditing = False
        if window and window.covers(QuietWindow.capture(observation, memory, mode)):
            self._quiet_windows[key] = window
            if mode == "continue":
                self._continue_orders(player, request, memory)
                return True
            self._auditing = True
        self._base_request = request
        self._rejection_lessons = []
        self._submit(request, repairing=False)
        return True

    def _continue_orders(self, player, request, memory) -> None:
        receipt = "Continuing current orders until contact, a change in status or the next review."
        memory.add_receipt(receipt, turn=request.turn_number)
        player.ai_memory = memory.to_dict()
        player.last_ai_report = {"plan": [receipt], "receipts": [receipt], "operation_results": [],
                                 "continued": True, "avoided_requests": 1}
        self._write_memory(player, memory)
        self._append_telemetry({"campaign_id": request.campaign_id, "agent_id": request.agent_id,
                                "turn": request.turn_number, "status": "continued", "avoided_requests": 1,
                                "commands": 0, "applied_operations": 0, "would_miss_response": None})
        self._resolve_turn(True)

    def interrupt_continuation(self, agent_id):
        self._quiet_windows.pop((str(self.game.campaign_id), str(agent_id)), None)

    def update(self) -> None:
        future = self._future
        if self._closed or future is None:
            return
        # Obsolete errors are as untrusted as obsolete successful plans. Invalidate
        # before reading the outcome, including resets within the same turn.
        if not self._turn_is_current():
            self.reset()
            return
        handle = self._handle
        if handle is not None and self._runtime.retirement_expired(handle):
            self._runtime.cancel(handle)
            self._future = None
            self._handle = None
            self._handle_provider_error(PlanningRetirementError())
            return
        if handle is not None and handle.waiting.is_set() and not handle.started.is_set():
            self.state, self.status_message = "cancelling", "cancelling previous request…"
            if self._progress is not None and self._progress.phase != "cancelling":
                self._set_phase("cancelling")
        elif self.state == "cancelling":
            self.state, self.status_message = self._planning_status
            self._set_phase("requesting")
        if not future.done():
            return
        if future.cancelled():
            self.reset()
            return
        self._future = None
        self._handle = None
        try:
            result = future.result()
        except PlanningRetirementError as exc:
            self._handle_provider_error(exc)
            return
        except PlanningOutputError as exc:
            logger.warning("AI output was invalid: %s", exc)
            self._handle_output_error(exc)
            return
        except Exception as exc:
            logger.error("AI planning provider failed: %s", exc.__class__.__name__)
            self._handle_provider_error(exc)
            return
        if not self._turn_is_current():
            if handle is not None:
                self._record_cancelled_attempt(handle)
            self._discard_stale_result()
            return
        self._apply_result(result)

    def reset(self) -> None:
        """Invalidate this generation and cancel I/O without waiting on cleanup."""
        self._generation += 1
        self._quiet_windows.clear()
        self._auditing = False
        if self._handle is not None:
            self._runtime.cancel(self._handle)
            self._record_cancelled_attempt(self._handle)
        self._handle = None
        self._future = None
        self._request = None
        self._base_request = None
        self._turn_token = None
        self._repair_attempts_used = 0
        self._max_repair_retries = DEFAULT_REPAIR_RETRIES
        self.state = "idle"
        self.status_message = ""
        self.last_error = ""
        self.last_error_category = None
        self._failure_identity = None
        self._attempt_started = None
        self._progress = None
        self._notify_progress(None)
        self._set_end_turn_enabled(True)

    def shutdown(self) -> None:
        """Permanently stop planning and close the owned provider/runtime once."""
        if self._closed:
            return
        self.reset()
        self._closed = True
        self._runtime.shutdown()

    def _submit(self, request: PlanningRequest, *, repairing: bool) -> None:
        player = self.game.current_player
        runtime_config = get_runtime_config(
            getattr(player, "ai_reasoning_effort", DEFAULT_REASONING_EFFORT)
        )
        self._request = request
        self._request_generation = self._generation
        self._turn_token = (
            request.campaign_id,
            request.agent_id,
            request.turn_number,
        )
        self.state = "repairing" if repairing else "thinking"
        if repairing:
            self.status_message = (
                f"revising... retry {self._repair_attempts_used}/{self._max_repair_retries}"
            )
        else:
            self.status_message = "thinking…"
        self._planning_status = (self.state, self.status_message)
        self.last_error = ""
        self.last_error_category = None
        self._failure_identity = None
        self._set_end_turn_enabled(False)
        self._attempt_started = self._clock()
        self._set_phase("requesting")
        self._handle = self._runtime.submit(request, runtime_config)
        self._future = self._handle.result

    def _apply_result(self, result: PlanningResult) -> None:
        player = self.game.current_player
        self.state = "applying"
        self.status_message = "issuing…"
        self._set_phase("checking")
        try:
            TurnPlan.from_dict(result.plan.to_dict())
        except (ContractError, TypeError, ValueError) as exc:
            self._handle_output_error(PlanningOutputError("invalid_contract", str(exc), provider=result.provider,
                model=result.model, reasoning_effort=result.reasoning_effort,
                response_id=result.response_id, usage=result.usage,
                latency_seconds=result.latency_seconds, prompt_metrics=result.prompt_metrics))
            return
        memory = AgentMemory.from_dict(getattr(player, "ai_memory", None))
        dialogue = DialogueReview(self._base_request.observation if self._base_request else {}, memory)
        command_result = CommandGateway(self.game, dialogue.review).apply_batch(
            player, result.plan.batch,
            review_replacements=self._repair_attempts_used == 0 and self._base_request is not None,
        )
        self._finish_attempt(
            status="accepted" if command_result.accepted else (
                "commit_failed" if command_result.failure_stage == "commit" else "rejected"),
            usage=result.usage, latency_seconds=result.latency_seconds,
        )
        if not command_result.accepted:
            will_retry = bool(
                command_result.retryable
                and self._repair_attempts_used < self._max_repair_retries
                and self._base_request is not None
            )
            self._record_telemetry(
                result,
                command_result,
                status="rejected",
                will_retry=will_retry,
            )
            if will_retry:
                self._repair_attempts_used += 1
                repair_context = RepairContext(
                    rejected_plan=result.plan,
                    errors=tuple(
                        RepairIssue(
                            command_index=error.command_index,
                            code=error.code,
                            message=error.message,
                        )
                        for error in command_result.errors
                    ),
                )
                self._rejection_lessons.extend(rejection_lessons(
                    result.plan, repair_context.errors, self._base_request.observation))
                self._submit(self._repair_request(repair_context), repairing=True)
                return
            if command_result.failure_stage == "commit":
                player.last_ai_report = {"receipts": list(command_result.receipts),
                    "operation_results": list(command_result.operation_results), "failure_stage": "commit",
                    "applied_count": command_result.applied_count, "may_have_partial_effects": True,
                    "requires_observation": True}
            messages = "; ".join(error.message for error in command_result.errors)
            self._fail(f"AI command failure ({command_result.failure_stage}): {messages}", category=command_result.failure_stage or "preflight")
            return

        dialogue.commit(memory, result.plan.memory_patch.get("agreement_changes"))
        memory.apply_patch(
            result.plan.memory_patch,
            turn=int(getattr(self.game, "turn_number", 1)),
        )
        memory.apply_patch({'lessons': self._rejection_lessons}, turn=int(getattr(self.game, "turn_number", 1)))
        if self._base_request is not None:
            observation = self._base_request.observation
            memory.reconcile_combat_losses(observation.get('turn_summary', {}), systems=observation.get('systems', ()),
                                           units=observation.get('units', ()), commands=result.plan.batch.commands)
        receipts = (*command_result.receipts, *dialogue.receipts)
        memory.add_receipts(receipts or ("No commands issued.",),
                            turn=int(getattr(self.game, "turn_number", 1)))
        player.ai_memory = memory.to_dict()
        player.last_ai_report = {
            "plan": list(result.plan.plan),
            "operation_results": list(command_result.operation_results),
            "receipts": list(receipts),
            "model": result.model,
            "reasoning_effort": result.reasoning_effort,
            "usage": result.usage,
            "latency_seconds": round(result.latency_seconds, 3),
            "prompt_metrics": result.prompt_metrics,
        }
        self._write_memory(player, memory)
        self._record_telemetry(
            result, command_result, status="accepted", will_retry=False
        )
        if self._base_request:
            key = self._base_request.campaign_id, self._base_request.agent_id
            mode = getattr(player, "ai_quiet_mode", "off")
            window = QuietWindow.capture(self._base_request.observation, memory, mode)
            if result.plan.batch.commands or self._repair_attempts_used or not window:
                self._quiet_windows.pop(key, None)
            else:
                self._quiet_windows.setdefault(key, window)
        self._resolve_turn(result.plan.batch.end_turn)

    def _resolve_turn(self, end_turn: bool) -> None:
        self._set_phase("resolving")
        resolving_progress = self._progress
        generation = self._generation
        self.state = "idle"
        self.status_message = ""
        self._request = None
        self._base_request = None
        self._turn_token = None
        self._set_end_turn_enabled(True)
        if end_turn:
            try:
                self.game.end_turn()
            except Exception as exc:
                logger.error("AI turn resolution failed (%s).", type(exc).__name__)
                if resolving_progress is not None and resolving_progress.identity == self._current_identity():
                    self._fail("The AI turn could not be resolved safely.", category="commit")
                else:
                    self.reset()
                return
            # Handoff may schedule another player. Its progress is independent of
            # the completed snapshot; never postpone resolution to show a summary.
            if (resolving_progress is not None and generation == self._generation
                    and resolving_progress.campaign_id == str(self.game.campaign_id)):
                if self._progress is resolving_progress:
                    self._progress = None
                self._notify_progress(resolving_progress.transition("complete", self._clock()))
        else:
            self._fail("The AI returned control without ending its turn.")

    def _handle_output_error(self, error: PlanningOutputError) -> None:
        if not self._turn_is_current():
            self._discard_stale_result()
            return
        self._set_phase("checking")
        self._finish_attempt(status="invalid_output", usage=error.usage,
                             latency_seconds=error.latency_seconds)
        will_retry = bool(
                self._repair_attempts_used < self._max_repair_retries
                and self._base_request is not None
        )
        self._record_output_error(error, will_retry=will_retry)
        if will_retry:
            self._repair_attempts_used += 1
            if error.code == 'invalid_contract':
                self._rejection_lessons.append('[output/invalid_contract] Include every schema field; set_wing_production requires slot_index and explicit template_name. Unused fields are null.')
            context = RepairContext(
                rejected_plan=None,
                errors=(RepairIssue(None, error.code, str(error)),),
            )
            self._submit(self._repair_request(context), repairing=True)
            return
        self._fail(f"AI planning output was invalid: {error}", category="invalid_output")

    def _handle_provider_error(self, error: Exception) -> None:
        self._finish_attempt(status="failed")
        self._record_transport_error(error)
        category = classify_provider_error(error)
        self._fail(MESSAGES[category], category=category)

    def _repair_request(self, context: RepairContext) -> PlanningRequest:
        base = self._base_request
        if base is None:
            raise RuntimeError("Cannot create a repair request without a base request.")
        return PlanningRequest(
            campaign_id=base.campaign_id,
            agent_id=base.agent_id,
            player_name=base.player_name,
            turn_number=base.turn_number,
            observation=base.observation,
            memory=base.memory,
            repair_context=context,
        )

    def _turn_is_current(self) -> bool:
        player = getattr(self.game, "current_player", None)
        if player is None or self._turn_token is None or self._request_generation != self._generation:
            return False
        current = (
            str(self.game.campaign_id),
            str(player.agent_id),
            int(getattr(self.game, "turn_number", 1)),
        )
        return current == self._turn_token and player.controller == PlayerController.OPENAI

    def _write_memory(self, player: Any, memory: AgentMemory) -> None:
        try:
            import save_manager

            write_memory_sidecar(
                Path(save_manager.SAVES_DIR),
                campaign_id=self.game.campaign_id,
                agent_id=player.agent_id,
                player_name=str(player.name),
                memory=memory,
            )
        except Exception:
            logger.warning("Could not write AI memory sidecar.", exc_info=True)

    def _record_telemetry(
        self,
        result: PlanningResult,
        command_result: CommandResult,
        *,
        status: str,
        will_retry: bool = False,
    ) -> None:
        record = {
            "campaign_id": getattr(self.game, "campaign_id", None),
            "agent_id": getattr(self.game.current_player, "agent_id", None),
            "turn": getattr(self.game, "turn_number", None),
            "attempt_index": self._repair_attempts_used,
            "is_repair": self._repair_attempts_used > 0,
            "provider": result.provider,
            "model": result.model,
            "reasoning_effort": result.reasoning_effort,
            "response_id": result.response_id,
            "usage": result.usage,
            "latency_seconds": round(result.latency_seconds, 3),
            "prompt_metrics": result.prompt_metrics,
            "status": status,
            "commands": len(result.plan.batch.commands),
            "command_summaries": [_command_summary(command, index)
                                  for index, command in enumerate(result.plan.batch.commands)],
            "applied_operations": command_result.applied_count,
            "failure_stage": command_result.failure_stage,
            "operation_outcomes": {state: sum(op["status"] == state for op in command_result.operation_results)
                                   for state in ("applied", "failed", "unattempted")},
            "may_have_partial_effects": command_result.may_have_partial_effects,
            "errors": [error.code for error in command_result.errors],
            "error_details": [
                {
                    "command_index": error.command_index,
                    "code": error.code,
                    "message": _bounded_text(error.message),
                }
                for error in command_result.errors
            ],
            "will_retry": will_retry,
        }
        if self._auditing and status == "accepted":
            record.update(quiet_audit=True, avoided_requests=0,
                          would_miss_response=bool(result.plan.batch.commands))
        self._append_telemetry(record)
        logger.info(
            "AI attempt completed: turn=%s attempt=%s status=%s commands=%s errors=%s",
            record["turn"],
            record["attempt_index"],
            status,
            record["commands"],
            record["errors"],
        )

    def _record_output_error(
        self, error: PlanningOutputError, *, will_retry: bool
    ) -> None:
        record = {
            "campaign_id": getattr(self.game, "campaign_id", None),
            "agent_id": getattr(self.game.current_player, "agent_id", None),
            "turn": getattr(self.game, "turn_number", None),
            "attempt_index": self._repair_attempts_used,
            "is_repair": self._repair_attempts_used > 0,
            "provider": error.provider,
            "model": error.model,
            "reasoning_effort": error.reasoning_effort,
            "response_id": error.response_id,
            "usage": error.usage,
            "latency_seconds": round(error.latency_seconds, 3),
            "prompt_metrics": error.prompt_metrics,
            "status": "invalid_output",
            "commands": 0,
            "command_summaries": [],
            "applied_operations": 0,
            "errors": [error.code],
            "error_details": [
                {
                    "command_index": None,
                    "code": error.code,
                    "message": _bounded_text(error),
                }
            ],
            "will_retry": will_retry,
        }
        self._append_telemetry(record)
        logger.info(
            "AI attempt completed: turn=%s attempt=%s status=invalid_output errors=%s",
            record["turn"],
            record["attempt_index"],
            record["errors"],
        )

    def _record_transport_error(self, error: Exception) -> None:
        from .prompt_context import planning_context
        prompt_metrics = planning_context(self._request)[1] if self._request is not None else {}
        player = getattr(self.game, "current_player", None)
        runtime_config = get_runtime_config(
            getattr(player, "ai_reasoning_effort", DEFAULT_REASONING_EFFORT)
        )
        record = {
            "campaign_id": getattr(self.game, "campaign_id", None),
            "agent_id": getattr(player, "agent_id", None),
            "turn": getattr(self.game, "turn_number", None),
            "attempt_index": self._repair_attempts_used,
            "is_repair": self._repair_attempts_used > 0,
            "provider": self.provider.__class__.__name__,
            "model": runtime_config.model,
            "reasoning_effort": runtime_config.reasoning_effort,
            "response_id": None,
            "usage": {},
            "prompt_metrics": prompt_metrics,
            "latency_seconds": round(max(0.0, self._clock() - self._attempt_started), 3) if self._attempt_started is not None else 0.0,
            "status": "transport_error",
            "commands": 0,
            "command_summaries": [],
            "applied_operations": 0,
            "errors": [error.__class__.__name__],
            "error_category": classify_provider_error(error),
            "error_details": [
                {
                    "command_index": None,
                    "code": error.__class__.__name__,
                    "message": MESSAGES[classify_provider_error(error)],
                }
            ],
            "will_retry": False,
        }
        self._append_telemetry(record)
        logger.info(
            "AI attempt completed: turn=%s attempt=%s status=transport_error errors=%s",
            record["turn"],
            record["attempt_index"],
            record["errors"],
        )

    def _record_cancelled_attempt(self, handle: PlanningHandle) -> None:
        request, config = handle.request, handle.config
        now = self._clock()
        started = self._attempt_started if self._attempt_started is not None else now
        record = {
            "campaign_id": request.campaign_id,
            "agent_id": request.agent_id,
            "turn": request.turn_number,
            "attempt_index": self._repair_attempts_used,
            "is_repair": self._repair_attempts_used > 0,
            "provider": self.provider.__class__.__name__,
            "provider_started": handle.started.is_set(),
            "model": config.model,
            "reasoning_effort": config.reasoning_effort,
            "response_id": None,
            "usage": {},
            "prompt_metrics": {},
            "latency_seconds": round(max(0.0, now - started), 3),
            "status": "cancelled",
            "commands": 0,
            "command_summaries": [],
            "applied_operations": 0,
            "errors": [],
            "error_details": [],
            "will_retry": False,
        }
        self._append_telemetry(record)
        logger.info("AI attempt completed: turn=%s attempt=%s status=cancelled",
                    request.turn_number, record["attempt_index"])

    @staticmethod
    def _append_telemetry(record: dict[str, Any]) -> None:
        try:
            import save_manager

            path = Path(save_manager.SAVES_DIR) / "ai_telemetry.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
        except Exception:
            logger.warning("Could not write AI telemetry.", exc_info=True)

    def _fail(self, message: str, *, category="provider_error") -> None:
        if self._current_identity() is not None:
            self.interrupt_continuation(self.game.current_player.agent_id)
        self.state = "error"
        self.status_message = "attention"
        self.last_error = message
        self.last_error_category = category
        if self._progress is None and self._current_identity() is not None:
            self._begin_progress("error")
        self._set_phase("error", error_category=category)
        player = getattr(self.game, "current_player", None)
        self._failure_identity = (str(self.game.campaign_id), str(player.agent_id), int(self.game.turn_number)) if player is not None else None
        self._request = None
        self._base_request = None
        self._turn_token = None
        self._set_end_turn_enabled(True)
        gui = getattr(self.game, "gui", None)
        if gui and hasattr(gui, "show_error_dialog"):
            gui.show_error_dialog(
                message + "<br><br>You can end the turn manually.",
                title="AI Turn Error",
            )

    def _discard_stale_result(self) -> None:
        self.state = "idle"
        self.status_message = ""
        self._request = None
        self._base_request = None
        self._turn_token = None
        self._progress = None
        self._notify_progress(None)
        self._set_end_turn_enabled(True)

    def failed_current_turn(self) -> bool:
        player = getattr(self.game, "current_player", None)
        return bool(self.state == "error" and player is not None
                    and player.controller == PlayerController.OPENAI
                    and self._failure_identity == (str(self.game.campaign_id), str(player.agent_id), int(self.game.turn_number)))

    def _set_end_turn_enabled(self, enabled: bool) -> None:
        gui = getattr(self.game, "gui", None)
        button = getattr(gui, "end_turn_button", None)
        if button is not None:
            if enabled:
                button.enable()
            else:
                button.disable()


def _bounded_text(value: Any, limit: int = 500) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _command_summary(command, index):
    """Allowlist action metadata; never serialize arbitrary command/model text."""
    import math
    from unit_templates import UNIT_TEMPLATES
    from unit_components.enums import AbilityType
    from construction_customization import TURRET_TYPES, DEFENSE_TYPES
    summary = {'index': index, 'type': command.type, 'unit_ids': list(command.unit_ids),
               'target_id': command.target_id, 'queue': command.queue}
    if command.type in {'construct', 'set_wing_production'}:
        summary['template_name'] = command.template_name if command.template_name in UNIT_TEMPLATES else None
        for key, choices in (('turret_type_override', TURRET_TYPES), ('defense_type_override', DEFENSE_TYPES)):
            value = getattr(command, key)
            if value in choices:
                summary[key] = value
    if command.type == 'set_wing_production':
        summary['slot_index'] = command.slot_index if type(command.slot_index) is int else None
    if command.type in {'use_ability', 'toggle_ability', 'cancel_ability'}:
        summary['ability'] = command.ability if command.ability in {kind.value for kind in AbilityType} else None
    if command.type in {'load_colonists', 'recruit_troops', 'invade_planet'}:
        amount = command.amount
        if type(amount) in (int, float) and -1e100 <= amount <= 1e100 and math.isfinite(amount):
            summary['requested_amount'] = amount
    return summary
