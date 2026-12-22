"""Local playback lifetime. Animation never owns or advances a campaign turn."""
from __future__ import annotations

from contextlib import contextmanager
import logging
from time import perf_counter
from typing import Any

import pygame

from player_controller import PlayerController
from turn_effects import Recorder

logger = logging.getLogger(__name__)


def playback_for(game: Any) -> TurnPlayback | None:
    playback = getattr(game, 'turn_playback', None)
    return playback if isinstance(playback, TurnPlayback) else None


def playback_active(game):
    playback = playback_for(game)
    return playback is not None and playback.active


def clear_playback(game):
    playback = playback_for(game)
    if playback:
        playback.clear()


@contextmanager
def planning_effects(game):
    """Cover both direct GUI actions and keyboard/mouse actions, including queue promotion."""
    playback = playback_for(game)
    if not playback or not playback.eligible() or game._turn_effects is not None:
        yield
        return
    recorder = Recorder(game, game.current_player)
    game._turn_effects = recorder
    try:
        yield
    finally:
        # A nested End Turn or campaign switch invalidates this scope.
        if game._turn_effects is recorder:
            game._turn_effects = None
            if recorder.events and game.current_player is recorder.viewer and playback.eligible():
                playback.add_immediate(recorder.events)


class TurnPlayback:
    def __init__(self, game, clock=perf_counter):
        self.game = game
        self.clock = clock
        self.clear()

    def clear(self):
        self.game._turn_effects = None
        self.timeline = None
        self.started = None
        self.notices: tuple[str, ...] = ()
        self.immediate = []
        self.campaign = None
        self.recording = False

    @property
    def active(self):
        if self.timeline and (not self.game.game_started or self.campaign != self.game.campaign_id):
            self.clear()
        return self.timeline is not None

    def eligible(self):
        game = self.game
        return (game.game_started and game.view_mode in ('galaxy', 'system', 'sector')
                and game.current_player is not None and not game.current_player.defeated
                and game.current_player.controller == PlayerController.HUMAN and not self.active)

    def finish(self):
        self.timeline = None
        self.started = None
        if self.notices:
            self.game.defeat_notice = (pygame.time.get_ticks() + 4000, self.notices)
            self.notices = ()

    def resolve(self):
        from rendering.turn_scene import Scene, Timeline
        game = self.game
        self.immediate.clear()
        game._turn_effects = None
        if not self.eligible():
            # The bridge may legitimately advance an automated player under a local clip.
            game.turn_processor.end_turn()
            return
        try:
            sector = None
            if game.view_mode == 'sector':
                sector = game.galaxy.systems[game.current_system_name].hexes[game.current_sector_coord]
            recorder = Recorder(game, game.current_player, sector)
            scene = Scene.capture(game, recorder)
        except Exception:
            logger.exception('Could not capture turn background')
            game.turn_processor.end_turn()
            return
        self.campaign = game.campaign_id
        self.recording = True
        try:
            game.turn_processor.end_turn(effects=recorder)
        finally:
            self.recording = False
        try:
            timeline = Timeline(scene, recorder)
            if timeline.stages:
                from game_camera import cancel_camera_drag
                cancel_camera_drag(game)
                game.is_dragging_selection_box = False
                game.selection_box_start_pos = None
                self.timeline = timeline
                return
        except Exception:
            logger.exception('Could not prepare turn playback')
        self.finish()

    def draw(self):
        if not self.active:
            return False
        try:
            from rendering.turn_animation import draw_turn
            now = self.clock()
            if self.started is None:
                self.started = now
            if draw_turn(self.game.screen, self.timeline, now - self.started):
                return True
        except Exception:
            logger.exception('Could not draw turn playback')
        self.finish()
        return False

    def add_immediate(self, events):
        from rendering.turn_scene import MOTION
        self.campaign = self.game.campaign_id
        now = self.clock()
        for event in events:
            if event.kind in MOTION:
                self.immediate = [(start, old) for start, old in self.immediate
                                  if old.subject.id != event.subject.id]
            self.immediate.append((now, event))

    def live_frame(self):
        if not self.immediate:
            return None
        if self.campaign != self.game.campaign_id or not self.eligible():
            self.immediate.clear()
            return None
        from rendering.turn_scene import Camera, MOTION, REVEAL, duration
        now = self.clock()
        self.immediate = [(start, e) for start, e in self.immediate if now - start < duration(e)]
        camera = Camera(self.game)
        actions = [(e, (now-start)/duration(e)) for start, e in self.immediate if camera.shows(e)]
        if not actions:
            return None
        moving = {e.subject.id for e, _ in actions if e.kind in MOTION or e.kind in ('build', 'capture_unit')}
        moving.update(e.end.id for e, t in actions if e.kind == 'found' and t < REVEAL['found'])
        return camera, actions, moving

    def draw_live(self, frame, *, labels=None):
        from rendering.turn_animation import draw_actions
        camera, actions, _ = frame
        try:
            draw_actions(self.game.screen, camera, actions, None, labels=labels)
        except Exception:
            logger.exception('Could not draw live order effects')
            self.immediate.clear()
