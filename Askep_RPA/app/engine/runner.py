"""Виконавець сценарію.

Порядок: Enter (старт) -> дії по черзі. Кожна дія має власний режим контролю:
  * аварійний - виконується підряд, зупинка клавішею F8;
  * мануальний - перед групою з N таких дій (N із налаштувань) програма чекає на Enter.
Дія з зображенням не чекає загальної затримки: вона виконується, щойно елемент з'явився на
екрані. Гілка дочірніх дій виконується лише після того, як елемент знайдено.

Пропуск (Space або F7): поточна дія не виконується. Якщо вона лежить у гілці - пропускається
й решта гілки (до дій поза її межами). Shift + Space пропускає лише саму дочірню дію.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from app import config
from app.engine.backend import Backend, BackendError
from app.models import (ACTION_CONDITION, CONTROL_MANUAL, Action, condition_group,
                        count_actions)

log = logging.getLogger(__name__)

SKIP_NONE, SKIP_PLAIN, SKIP_SHIFT = 0, 1, 2

# Типи подій, які runner надсилає інтерфейсу:
#   waiting   - чекаємо Enter (first=True - перед початком, False - перед групою мануальних дій)
#   searching - чекаємо появи елемента (F7 - пропустити)
#   step      - виконується дія (index з 1, total)
#   skipped   - очікування елемента пропущено клавішею F7
#   finished  - усе виконано
#   stopped   - зупинено користувачем
#   error     - збій (message)
EventHandler = Callable[[str, dict], None]


class _Stopped(Exception):
    def __init__(self, reason: str = ""):
        super().__init__(reason)
        self.reason = reason


class _SkipBranch(Exception):
    """Space у дочірній дії: решту гілки пропущено."""


class Runner:
    def __init__(self, backend: Backend, keys, on_event: Optional[EventHandler] = None,
                 step_delay: float = config.STEP_DELAY,
                 search_interval: float = config.SEARCH_INTERVAL):
        self._backend = backend
        self._keys = keys
        self._on_event = on_event or (lambda kind, data: None)
        self._step_delay = step_delay
        self._search_interval = search_interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._done = 0
        self._total = 0
        self._group = 1
        self._group_left = 0
        self._delay_due = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, actions: list[Action], batch_size: Optional[int] = 1) -> bool:
        """batch_size - скільки мануальних дій виконується після одного Enter."""
        if self.running:
            return False
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, args=(list(actions), max(1, batch_size or 1)), daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _emit(self, kind: str, **data) -> None:
        try:
            self._on_event(kind, data)
        except Exception:
            pass  # помилка в інтерфейсі не повинна зупиняти виконання

    # ------------------------------------------------------------------ хід виконання
    def _run(self, actions: list[Action], batch_size: int) -> None:
        self._total = count_actions(actions)
        self._done = 0
        self._group = batch_size
        self._delay_due = False
        total = self._total
        set_active = getattr(self._keys, "set_active", None)
        if set_active:
            set_active(True)
        log.info("Запуск: %d дій, пауза %.2f с, група мануальних дій %d",
                 total, self._step_delay, batch_size)
        try:
            self._emit("waiting", first=True, done=0, total=total)
            if not self._keys.wait_enter(self._stop):
                raise _Stopped()
            self._group_left = batch_size        # Enter на старті покриває першу групу мануальних дій
            self._execute(actions)
            self._emit("finished", done=self._done, total=total)
            log.info("Завершено: виконано %d з %d", self._done, total)
        except _Stopped as stopped:
            log.info("Зупинено: виконано %d з %d %s", self._done, total, stopped.reason)
            extra = {"reason": stopped.reason} if stopped.reason else {}
            self._emit("stopped", done=self._done, total=total, **extra)
        except BackendError as error:
            if self._stop.is_set():             # користувач зупинив - це не помилка
                self._emit("stopped", done=self._done, total=total)
            else:
                log.error("Помилка виконання: %s", error)
                self._emit("error", message=str(error), done=self._done, total=total)
        except Exception as error:  # у т.ч. pyautogui.FailSafeException
            name = type(error).__name__
            log.exception("Несподівана помилка під час виконання")
            if name == "FailSafeException":
                self._emit("stopped", done=self._done, total=total, reason="курсор у куті екрана")
            else:
                self._emit("error", message=f"{name}: {error}", done=self._done, total=total)
        finally:
            if set_active:
                set_active(False)

    def _consume_skip(self) -> int:
        consume = getattr(self._keys, "consume_skip", None)
        if consume is None:
            return SKIP_NONE
        return int(consume() or SKIP_NONE)      # True (старі підробки) = звичайний пропуск

    def _sleep(self, seconds: float) -> int:
        """Пауза, яку можна перервати пропуском (повертає його вид) або зупинкою."""
        end = time.monotonic() + seconds
        while True:
            self._check_stop()
            kind = self._consume_skip()
            if kind:
                return kind
            left = end - time.monotonic()
            if left <= 0:
                return SKIP_NONE
            if self._stop.wait(min(0.05, left)):
                raise _Stopped()

    def _skipped(self, kind: int, in_branch: bool, action: Action) -> None:
        log.info("Пропущено дію %s (%s)", action.id[:6],
                 "Shift+Space" if kind == SKIP_SHIFT else "Space")
        self._emit("skipped", done=self._done, total=self._total)
        if kind == SKIP_PLAIN and in_branch:
            raise _SkipBranch()                 # решта гілки пропускається

    def _run_condition(self, members: list[Action], in_branch: bool) -> None:
        """«Умова»: чекаємо, поки на екрані з'явиться елемент однієї з умов групи. Виконується гілка
        саме цієї умови, гілки інших умов пропускаються. Space / F7 пропускає всю групу."""
        first = members[0]
        if first.delay_ms is not None:
            skip = self._sleep(first.delay_ms / 1000)
            if skip:
                self._skip_condition(members, skip, in_branch)
                return
        clear = getattr(self._keys, "clear_skip", None)
        if clear:
            clear()
        self._emit("searching", done=self._done, total=self._total, action=first)
        chosen: Optional[Action] = None
        while chosen is None:
            self._check_stop()
            kind = self._consume_skip()
            if kind:
                self._skip_condition(members, kind, in_branch)
                return
            for member in members:
                if self._backend.locate(member.image, member.confidence) is not None:
                    chosen = member
                    break
            else:
                if self._stop.wait(self._search_interval):
                    raise _Stopped()
        log.info("Умова: з'явився елемент умови %s (гілка з %d дій)", chosen.id[:6],
                 count_actions(chosen.children))
        for member in members:                 # лічильник: самі умови та пропущені гілки теж «виконані»
            self._done += 1
            if member is not chosen:
                self._done += count_actions(member.children)
        self._emit("step", index=self._done, total=self._total, action=chosen)
        self._delay_due = True
        try:
            self._execute(chosen.children, True)
        except _SkipBranch:
            pass

    def _skip_condition(self, members: list[Action], kind: int, in_branch: bool) -> None:
        for member in members:
            self._done += 1 + count_actions(member.children)
        self._skipped(kind, in_branch, members[0])

    def _execute(self, actions: list[Action], in_branch: bool = False) -> None:
        index = 0
        while index < len(actions):
            action = actions[index]
            if action.type == ACTION_CONDITION:
                members = condition_group(actions, index)
                index += len(members)
                self._check_stop()
                self._run_condition(members, in_branch)
                continue
            index += 1
            self._check_stop()
            skip = SKIP_NONE
            if action.delay_ms is not None:                 # власна затримка дії (виділені дії в редакторі)
                skip = self._sleep(action.delay_ms / 1000)
            elif self._delay_due and not action.uses_image:
                skip = self._sleep(self._step_delay)        # загальна затримка між діями
            self._delay_due = False
            if not skip and action.control == CONTROL_MANUAL:
                if self._group_left <= 0:
                    self._emit("waiting", first=False, done=self._done, total=self._total)
                    if not self._keys.wait_enter(self._stop):
                        raise _Stopped()
                    self._group_left = self._group
                self._group_left -= 1
            elif not skip:
                self._group_left = 0
            if not skip and not action.uses_image:
                skip = self._consume_skip()
            found = None
            if not skip and action.uses_image:
                found, skip = self._wait_for_image(action)
            if skip:
                self._skipped(skip, in_branch, action)
                continue
            self._emit("step", index=self._done + 1, total=self._total, action=action)
            log.info("Дія %d/%d: %s", self._done + 1, self._total, action.describe())
            self._backend.run(action, at=found)
            self._done += 1
            self._delay_due = True
            if action.children and action.branch:
                try:
                    self._execute(action.children, True)
                except _SkipBranch:
                    pass

    def _wait_for_image(self, action: Action) -> tuple[Optional[tuple[int, int]], int]:
        """(координати, 0) коли елемент з'явився; (None, вид пропуску), якщо користувач пропустив."""
        clear = getattr(self._keys, "clear_skip", None)
        if clear:
            clear()
        self._emit("searching", done=self._done, total=self._total, action=action)
        while True:
            self._check_stop()
            kind = self._consume_skip()
            if kind:
                return None, kind
            point = self._backend.locate(action.image, action.confidence)
            if point is not None:
                log.info("Елемент знайдено: %s", point)
                return point, SKIP_NONE
            if self._stop.wait(self._search_interval):
                raise _Stopped()

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise _Stopped()
