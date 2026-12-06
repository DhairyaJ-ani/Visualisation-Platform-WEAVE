"""Clean integration bridge between the Agent Orchestrator and Person 1's Experiment Engine.

Uses app.experiments.interface directly by default, and allows overriding with a
mocked gateway in unit/integration tests without modifying experiment internals.
"""

from typing import Any, Protocol

from sqlalchemy.orm import Session


class ExperimentGateway(Protocol):
    def create_experiment(self, db: Session, payload: dict[str, Any]) -> dict[str, Any]: ...
    def get_experiment(self, db: Session, experiment_id: str) -> dict[str, Any]: ...
    async def run_experiment(
        self,
        db: Session,
        experiment_id: str,
        *,
        approved: bool = False,
        approved_by: str = "agent_orchestrator",
        params_override: dict[str, Any] | None = None,
        sync: bool = False,
    ) -> dict[str, Any]: ...
    async def cancel_experiment(self, db: Session, experiment_id: str, run_id: str | None = None) -> dict[str, Any]: ...
    def get_logs(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]: ...
    def get_debug_context(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]: ...
    def get_results(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]: ...


class DefaultExperimentGateway:
    """Delegates to app.experiments.interface after ensuring experiment tables exist."""

    def create_experiment(self, db: Session, payload: dict[str, Any]) -> dict[str, Any]:
        from app.experiments import interface
        from app.experiments.migrate import ensure_experiment_tables

        ensure_experiment_tables(db)
        return interface.create_experiment(db, payload)

    def get_experiment(self, db: Session, experiment_id: str) -> dict[str, Any]:
        from app.experiments import interface
        from app.experiments.migrate import ensure_experiment_tables

        ensure_experiment_tables(db)
        return interface.get_experiment(db, experiment_id)

    async def run_experiment(
        self,
        db: Session,
        experiment_id: str,
        *,
        approved: bool = False,
        approved_by: str = "agent_orchestrator",
        params_override: dict[str, Any] | None = None,
        sync: bool = False,
    ) -> dict[str, Any]:
        from app.experiments import interface
        from app.experiments.migrate import ensure_experiment_tables

        ensure_experiment_tables(db)
        return await interface.run_experiment(
            db,
            experiment_id,
            approved=approved,
            approved_by=approved_by,
            params_override=params_override,
            sync=sync,
        )

    async def cancel_experiment(self, db: Session, experiment_id: str, run_id: str | None = None) -> dict[str, Any]:
        from app.experiments import interface

        return await interface.cancel_experiment(db, experiment_id, run_id=run_id)

    def get_logs(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
        from app.experiments import interface

        return interface.get_logs(db, experiment_id, run_id=run_id)

    def get_debug_context(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
        from app.experiments import interface

        return interface.get_debug_context(db, experiment_id, run_id=run_id)

    def get_results(self, db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
        from app.experiments import interface

        return interface.get_results(db, experiment_id, run_id=run_id)


_gateway_override: ExperimentGateway | None = None
_default_gateway = DefaultExperimentGateway()


def set_experiment_gateway(gateway: ExperimentGateway | None) -> None:
    """Override the Experiment Engine gateway (primarily for mocked tests)."""
    global _gateway_override
    _gateway_override = gateway


def get_experiment_gateway() -> ExperimentGateway:
    return _gateway_override if _gateway_override is not None else _default_gateway
