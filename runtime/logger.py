from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .state import utc_now


@dataclass
class RuntimeLogger:
    logger: logging.Logger
    log_path: Path

    def run_started(self, *, state: Mapping[str, Any] | None = None) -> None:
        self.logger.info("runtime run started", extra={"state": dict(state or {})})

    def run_finished(self, *, state: Mapping[str, Any] | None = None) -> None:
        self.logger.info("runtime run finished", extra={"state": dict(state or {})})

    def stage_started(self, stage: str) -> None:
        self.logger.info("stage started: %s", stage)

    def stage_finished(self, stage: str, details: Mapping[str, Any] | None = None) -> None:
        self.logger.info("stage finished: %s", stage, extra={"details": dict(details or {})})

    def error(self, stage: str, message: str, details: Mapping[str, Any] | None = None) -> None:
        self.logger.error("stage error: %s: %s", stage, message, extra={"details": dict(details or {})})

    def recovery_event(self, message: str, details: Mapping[str, Any] | None = None) -> None:
        self.logger.warning("recovery event: %s", message, extra={"details": dict(details or {})})

    def close(self) -> None:
        for handler in list(self.logger.handlers):
            handler.flush()
            handler.close()
            self.logger.removeHandler(handler)


def create_runtime_logger(log_dir: Path, *, name: str = "kpr_nova_donor_runtime") -> RuntimeLogger:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "runtime.log"
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.info("logger initialized at %s", utc_now())
    return RuntimeLogger(logger=logger, log_path=log_path)
