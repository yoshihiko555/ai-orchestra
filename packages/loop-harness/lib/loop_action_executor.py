#!/usr/bin/env python3
"""Action-executor selection for host-compatible and fail-closed Docker runs."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import loop_docker_action as docker_action
import loop_docker_config as docker_config

HostChildRunner = docker_action.HostChildRunner
MechanicalRunner = Callable[..., tuple[str, int]]


class HostActionExecutor:
    """Preserve the pre-Phase-4 direct-host execution path."""

    def __init__(self, host_child_runner: HostChildRunner) -> None:
        self._host_child_runner = host_child_runner

    def set_maker_report_dir(self, _path: Path) -> None:
        return

    def execute_claude(
        self,
        command: list[str],
        cwd: str,
        timeout_seconds: float,
        env: dict[str, str],
    ) -> subprocess.CompletedProcess[str]:
        return self._host_child_runner(command, cwd, timeout_seconds, env)

    @property
    def mechanical_runner(self) -> MechanicalRunner | None:
        return None

    def finish(self, _result: Mapping[str, Any]) -> None:
        return

    def abort(self) -> None:
        return

    def discard(self) -> None:
        # The host path has no ephemeral git session or container lifecycle that a
        # lease-lost Maker could misclassify against `baseline_sha`, so finish()/abort() are
        # no-ops and the quiet-teardown contract of `DockerActionExecutor.discard()` is
        # trivially satisfied. Kept as its own method (not an alias for `abort`) so both
        # executors expose the same lease-lost teardown surface that
        # `loop_driver._dispatch()` calls unconditionally.
        return

    def cancel(self) -> None:
        return


class DockerActionExecutor:
    """Execute every untrusted action process inside one hardened container."""

    def __init__(self, runtime: docker_action.DockerActionRuntime) -> None:
        self.runtime = runtime

    def set_maker_report_dir(self, path: Path) -> None:
        self.runtime.maker_report_dir = path

    def execute_claude(
        self,
        command: list[str],
        cwd: str,
        timeout_seconds: float,
        env: dict[str, str],
    ) -> subprocess.CompletedProcess[str]:
        return self.runtime.execute_claude(command, cwd, timeout_seconds, env)

    @property
    def mechanical_runner(self) -> MechanicalRunner:
        return self._run_mechanical

    def _run_mechanical(
        self,
        command: str,
        cwd: str,
        timeout_seconds: float,
        *,
        env: Mapping[str, str] | None = None,
        on_start: Callable[[int | None], None] | None = None,
    ) -> tuple[str, int]:
        # `env` is `run_mechanical_checks()`'s sanitized, push-credential-stripped
        # `checker_env`; forwarding it lets mechanical commands redirect tool caches (e.g.
        # `RUFF_CACHE_DIR`) off the read-only checker worktree under Docker too.
        # `on_start` has no Docker-executor equivalent (no per-command host pid to track).
        del on_start
        return self.runtime.execute_mechanical(command, cwd, timeout_seconds, env=env)

    def finish(self, result: Mapping[str, Any]) -> None:
        action_succeeded = bool(result) and not bool(result.get("infrastructure_failure"))
        self.runtime.finish(action_succeeded=action_succeeded)

    def abort(self) -> None:
        self.runtime.finish(action_succeeded=False)

    def discard(self) -> None:
        self.runtime.discard_after_lease_loss()

    def cancel(self) -> None:
        self.runtime.cancel()


def build_action_executor(
    config: dict[str, Any],
    *,
    project_dir: str,
    loop_id: str,
    action_id: str,
    action: str,
    worktree_path: str,
    branch: str,
    remaining_wall_clock_seconds: Callable[[], float],
    host_child_runner: HostChildRunner,
    params: Mapping[str, Any] | None = None,
    lease_lost: Callable[[], bool] | None = None,
) -> HostActionExecutor | DockerActionExecutor:
    """Select once per dispatch; only execution_backend=docker enables Docker."""
    kind_by_action = {
        "run_maker": "maker",
        "run_checker": "checker",
        "wait_external_review": "classifier",
    }
    kind = kind_by_action.get(action)
    if kind is None:
        # Host-only actions (advance_phase/stop/exit_*) never dispatch into a container,
        # whether or not the isolation config is valid, so this lookup must run before *any*
        # Docker config read -- including `docker_config.docker_execution_enabled()`'s own
        # switch validation just below, which can raise `DockerConfigError` for a bad
        # `lp2.isolation.execution_backend`/`backend` combination. `_dispatch()` only turns
        # `docker_config.DockerConfigError` into an infrastructure result for
        # run_maker/run_checker/wait_external_review; any other action reaching that path
        # raises `InvalidStateError` instead of just running on the host.
        return HostActionExecutor(host_child_runner)
    if not docker_config.docker_execution_enabled(config):
        return HostActionExecutor(host_child_runner)
    isolation = docker_config.validate_isolation_config(config)
    needs_broker = True
    if kind == "checker" and params is not None:
        # Only a "checker" action can skip the broker: "maker" always needs it for the
        # Claude coding step, "classifier" for wait_external_review's classification call.
        # A checker whose resolved params have no `llm_review` block (mirrors loop_driver's
        # `has_llm_review` gating on the same `params`) never calls execute_claude(), so it
        # needs no Claude credential broker. `params is None` (test call sites that omit it)
        # keeps the always-True behavior.
        needs_broker = isinstance(params.get("llm_review"), dict)
    request = docker_action.DockerActionRequest(
        config=config,
        isolation=isolation,
        project_dir=Path(project_dir).resolve(),
        loop_id=loop_id,
        action_id=action_id,
        worktree_path=Path(worktree_path).resolve(),
        branch=branch,
        kind=kind,  # type: ignore[arg-type]
        remaining_wall_clock_seconds=remaining_wall_clock_seconds,
        needs_broker=needs_broker,
        lease_lost=lease_lost,
    )
    return DockerActionExecutor(
        docker_action.DockerActionRuntime(request, host_child_runner=host_child_runner)
    )
