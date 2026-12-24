"""Drift-aware, validation-gated checkpoint recovery for BlockMed-FL.

Evaluates every aggregated global model candidate against a calibrated
tolerance (derived from benign non-IID variation). Rejects and rolls back
to the last SHA-256-verified checkpoint on either:
  1. A hard-floor breach (immediate rollback), or
  2. Two consecutive tolerance breaches (drift-aware hysteresis).
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional


def hash_model_state(state: dict[str, Any]) -> str:
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


@dataclass
class VerifiedCheckpoint:
    round_id: int
    model_state: dict[str, Any]
    sha256: str
    macro_f1: float
    balanced_accuracy: float
    val_loss: float


@dataclass
class GateDecision:
    round_id: int
    accepted: bool
    rolled_back: bool
    reason: str
    macro_f1: float
    balanced_accuracy: float
    val_loss: float
    validation_ms: float
    recovery_ms: float = 0.0
    restored_round_id: Optional[int] = None
    verified_hash: Optional[str] = None


@dataclass
class ValidationGatedRecovery:
    """Tracks the last verified checkpoint and applies drift-aware gating."""

    f1_tolerance: float = 0.05
    loss_tolerance: float = 0.15
    hard_f1_floor: float = 0.50
    hard_loss_ceiling: float = 1.50
    consecutive_breach_limit: int = 2

    last_verified: Optional[VerifiedCheckpoint] = None
    consecutive_breaches: int = 0
    events: list[GateDecision] = field(default_factory=list)

    def save_checkpoint(
        self,
        *,
        round_id: int,
        model_state: dict[str, Any],
        macro_f1: float,
        balanced_accuracy: float,
        val_loss: float,
    ) -> VerifiedCheckpoint:
        frozen = copy.deepcopy(model_state)
        ckpt = VerifiedCheckpoint(
            round_id=round_id,
            model_state=frozen,
            sha256=hash_model_state(frozen),
            macro_f1=float(macro_f1),
            balanced_accuracy=float(balanced_accuracy),
            val_loss=float(val_loss),
        )
        self.last_verified = ckpt
        self.consecutive_breaches = 0
        return ckpt

    def evaluate_and_gate(
        self,
        *,
        round_id: int,
        candidate_state: dict[str, Any],
        macro_f1: float,
        balanced_accuracy: float,
        val_loss: float,
    ) -> tuple[dict[str, Any], GateDecision]:
        t0 = time.perf_counter()
        if self.last_verified is None:
            ckpt = self.save_checkpoint(
                round_id=round_id,
                model_state=candidate_state,
                macro_f1=macro_f1,
                balanced_accuracy=balanced_accuracy,
                val_loss=val_loss,
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            decision = GateDecision(
                round_id=round_id,
                accepted=True,
                rolled_back=False,
                reason="initial_baseline_accepted",
                macro_f1=macro_f1,
                balanced_accuracy=balanced_accuracy,
                val_loss=val_loss,
                validation_ms=dt_ms,
                verified_hash=ckpt.sha256,
            )
            self.events.append(decision)
            return copy.deepcopy(ckpt.model_state), decision

        hard_breach = macro_f1 < self.hard_f1_floor or val_loss > self.hard_loss_ceiling
        f1_drop = self.last_verified.macro_f1 - macro_f1
        loss_rise = val_loss - self.last_verified.val_loss
        soft_breach = f1_drop > self.f1_tolerance or loss_rise > self.loss_tolerance
        validation_ms = (time.perf_counter() - t0) * 1000.0

        if hard_breach:
            return self._rollback(round_id, "hard_floor_breach", macro_f1, balanced_accuracy, val_loss, validation_ms)

        if soft_breach:
            self.consecutive_breaches += 1
            if self.consecutive_breaches >= self.consecutive_breach_limit:
                return self._rollback(
                    round_id,
                    "consecutive_tolerance_breach",
                    macro_f1,
                    balanced_accuracy,
                    val_loss,
                    validation_ms,
                )
            decision = GateDecision(
                round_id=round_id,
                accepted=False,
                rolled_back=False,
                reason=f"soft_breach_warning_{self.consecutive_breaches}",
                macro_f1=macro_f1,
                balanced_accuracy=balanced_accuracy,
                val_loss=val_loss,
                validation_ms=validation_ms,
            )
            self.events.append(decision)
            return copy.deepcopy(self.last_verified.model_state), decision

        ckpt = self.save_checkpoint(
            round_id=round_id,
            model_state=candidate_state,
            macro_f1=macro_f1,
            balanced_accuracy=balanced_accuracy,
            val_loss=val_loss,
        )
        decision = GateDecision(
            round_id=round_id,
            accepted=True,
            rolled_back=False,
            reason="validated_accepted",
            macro_f1=macro_f1,
            balanced_accuracy=balanced_accuracy,
            val_loss=val_loss,
            validation_ms=validation_ms,
            verified_hash=ckpt.sha256,
        )
        self.events.append(decision)
        return copy.deepcopy(ckpt.model_state), decision

    def _rollback(
        self,
        round_id: int,
        reason: str,
        macro_f1: float,
        balanced_accuracy: float,
        val_loss: float,
        validation_ms: float,
    ) -> tuple[dict[str, Any], GateDecision]:
        assert self.last_verified is not None
        r0 = time.perf_counter()
        restored = copy.deepcopy(self.last_verified.model_state)
        actual_hash = hash_model_state(restored)
        if actual_hash != self.last_verified.sha256:
            raise RuntimeError("Checkpoint SHA-256 verification failed during rollback")
        recovery_ms = (time.perf_counter() - r0) * 1000.0
        self.consecutive_breaches = 0
        decision = GateDecision(
            round_id=round_id,
            accepted=False,
            rolled_back=True,
            reason=reason,
            macro_f1=macro_f1,
            balanced_accuracy=balanced_accuracy,
            val_loss=val_loss,
            validation_ms=validation_ms,
            recovery_ms=recovery_ms,
            restored_round_id=self.last_verified.round_id,
            verified_hash=actual_hash,
        )
        self.events.append(decision)
        return restored, decision
