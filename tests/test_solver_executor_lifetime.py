"""Solver process-pool lifetime regressions.

* At most one pool created by ``PSOSolver.solve`` is alive at a time, even
  when a cancelled solve is still shutting its pool down while a new solve
  starts (the new solve waits on its own background thread).
* Leaving the game scene never blocks the PyGame main thread on pool
  teardown: it only asks the job to cancel.
"""

import concurrent.futures
import threading
import time
from types import SimpleNamespace

import pytest

from vector_drift.data import get_level
from vector_drift.level_presets import RANDOM_LEVEL_ID
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.solver import PSOConfig, PSOSolver, run_solver_async
from vector_drift.solver import pso as pso_module

pytestmark = pytest.mark.usefixtures("pygame_display")

LEVEL = get_level(1)  # static level, no seed needed


class _ImmediateFuture(concurrent.futures.Future):
    """A future that is already done: runs the task in the calling thread."""

    def __init__(self, fn, *args):
        super().__init__()
        try:
            self.set_result(fn(*args))
        except BaseException as exc:  # noqa: BLE001 - re-raised by result()
            self.set_exception(exc)


class _TrackingPool:
    """Stand-in for ProcessPoolExecutor that counts live pools.

    ``shutdown`` blocks until the test releases it, so a second solve has a
    real chance to (wrongly) create a second pool while the first one is
    still alive.
    """

    live = 0
    max_live = 0
    created = 0
    shutdown_started = threading.Event()
    release_shutdown = threading.Event()
    _guard = threading.Lock()

    def __init__(self, max_workers=None, initializer=None, initargs=()):
        with _TrackingPool._guard:
            _TrackingPool.live += 1
            _TrackingPool.created += 1
            _TrackingPool.max_live = max(_TrackingPool.max_live,
                                         _TrackingPool.live)
        # A real pool runs this once per worker; running it here lets the
        # synchronously executed chunk tasks see the worker globals.
        if initializer is not None:
            initializer(*initargs)

    def submit(self, fn, *args):
        return _ImmediateFuture(fn, *args)

    def shutdown(self, wait=True, cancel_futures=False):
        _TrackingPool.shutdown_started.set()
        _TrackingPool.release_shutdown.wait(timeout=10.0)
        with _TrackingPool._guard:
            _TrackingPool.live -= 1


class _RecordingLock:
    """Wraps the solver's pool lock and records that a solve tried it."""

    def __init__(self):
        self._lock = threading.Lock()
        self.attempted = threading.Event()

    def acquire(self, timeout=-1):
        self.attempted.set()
        if timeout is None:
            return self._lock.acquire()
        return self._lock.acquire(timeout=timeout)

    def release(self):
        self._lock.release()


@pytest.fixture
def tracking_pool(monkeypatch):
    _TrackingPool.live = 0
    _TrackingPool.max_live = 0
    _TrackingPool.created = 0
    _TrackingPool.shutdown_started = threading.Event()
    _TrackingPool.release_shutdown = threading.Event()
    # The initializer writes these module globals in this process; restore
    # them afterwards like a real worker process would have kept them local.
    for name in ("_WORKER_LEVEL", "_WORKER_TEMPLATE", "_WORKER_MAX_STEPS",
                 "_WORKER_RECORD_TRAJECTORY"):
        monkeypatch.setattr(pso_module, name, getattr(pso_module, name))
    monkeypatch.setattr(pso_module.concurrent.futures, "ProcessPoolExecutor",
                        _TrackingPool)
    return _TrackingPool


@pytest.fixture
def pool_lock(monkeypatch):
    lock = _RecordingLock()
    monkeypatch.setattr(pso_module, "_POOL_LOCK", lock, raising=False)
    return lock


def test_two_racing_solves_never_have_two_live_pools(tracking_pool, pool_lock):
    solver = PSOSolver(PSOConfig(n_particles=4, max_simulations=8,
                                 n_workers=2, seed=7))
    results = []

    def run():
        results.append(solver.solve(LEVEL, rng_seed=7))

    first = threading.Thread(target=run, name="solve-a")
    second = threading.Thread(target=run, name="solve-b")
    try:
        first.start()
        assert tracking_pool.shutdown_started.wait(10.0), \
            "the first solve never reached pool shutdown"

        second.start()
        # New code: the second solve waits for the pool slot.  Old code
        # (no lock) creates its pool right away; both are detected here
        # without any sleep-based guess.
        waited = pool_lock.attempted.wait(2.0)
        assert waited or tracking_pool.created == 2
        assert tracking_pool.max_live == 1, \
            "two ProcessPoolExecutors were alive at the same time"
    finally:
        tracking_pool.release_shutdown.set()
        first.join(15.0)
        second.join(15.0)

    assert not first.is_alive() and not second.is_alive()
    assert tracking_pool.created == 2
    assert tracking_pool.max_live == 1
    assert len(results) == 2


class _SlowStopJob:
    """A solver job whose stop() waits like SolverJob.stop.

    The wait is capped at 1 s so a regression back to the default timeout
    fails fast instead of hanging the suite.
    """

    def __init__(self):
        self.running = True
        self.error = None
        self.result = None
        self.stop_calls = []
        self._finished = threading.Event()

    def cancel(self):
        pass

    def stop(self, timeout_s=10.0):
        self.stop_calls.append(timeout_s)
        self._finished.wait(timeout=min(timeout_s, 1.0))
        return not self.running


def test_leaving_the_scene_does_not_wait_for_pool_teardown(monkeypatch):
    job = _SlowStopJob()
    monkeypatch.setattr(game_module, "run_solver_async", lambda *a, **k: job)
    audio = SimpleNamespace(play=lambda *a, **k: None,
                            start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = RANDOM_LEVEL_ID
    manager.session.random_seed = 123
    scene = GameScene(manager)
    manager.switch(scene)
    assert scene.ai_job is job

    started = time.monotonic()
    scene.on_exit()
    elapsed = time.monotonic() - started

    assert job.stop_calls, "leaving must go through stop semantics"
    assert job.stop_calls[0] == 0, "on_exit must stop with a zero timeout"
    assert elapsed < 0.5, f"on_exit blocked the main thread for {elapsed:.2f}s"


class _DrainingSolver:
    """A solver whose background thread keeps draining until released."""

    name = "draining-fake"

    def __init__(self):
        self.entered = threading.Event()
        self.drain = threading.Event()

    def solve(self, level, **kwargs):
        self.entered.set()
        self.drain.wait(timeout=10.0)
        return None


def test_solver_job_stop_zero_returns_while_the_solve_thread_drains():
    solver = _DrainingSolver()
    job = run_solver_async(solver, LEVEL)
    waiter = None
    try:
        assert solver.entered.wait(5.0), "the fake solve never started"

        started = time.monotonic()
        assert job.stop(0) is False          # still draining, no wait
        assert time.monotonic() - started < 0.5
        assert job.running

        # stop(10) must wait for the drain: while the solver is blocked it
        # cannot have returned.
        waited = []
        waiter = threading.Thread(target=lambda: waited.append(job.stop(10)))
        waiter.start()
        time.sleep(0.2)
        assert waiter.is_alive(), \
            "stop(10) returned while the solver was still draining"

        solver.drain.set()
        waiter.join(5.0)
        assert waited == [True]
    finally:
        solver.drain.set()
        if waiter is not None:
            waiter.join(5.0)
