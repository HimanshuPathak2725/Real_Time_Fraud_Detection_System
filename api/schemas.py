from __future__ import annotations
from enum import Enum
from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field, field_validator
import uuid


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class PaymentMethod(str, Enum):
    CARD = "CARD"
    ACH = "ACH"
    WIRE = "WIRE"
    CRYPTO = "CRYPTO"
    WALLET = "WALLET"


class TransactionIn(BaseModel):
    V1: float
    V2: float
    V3: float
    V4: float
    V5: float
    V6: float
    V7: float
    V8: float
    V9: float
    V10: float
    V11: float
    V12: float
    V13: float
    V14: float
    V15: float
    V16: float
    V17: float
    V18: float
    V19: float
    V20: float
    V21: float
    V22: float
    V23: float
    V24: float
    V25: float
    V26: float
    V27: float
    V28: float
    Amount: float = Field(ge=0.0)
    Time: float = Field(default=0.0, ge=0.0)

    transaction_id: str = Field(default_factory=lambda: f"txn_{uuid.uuid4().hex[:8]}")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    merchant_id: Optional[str] = None
    merchant_category: Optional[str] = None
    payment_method: Optional[PaymentMethod] = None
    country: Optional[str] = None
    ip_address: Optional[str] = None

    @field_validator("Amount")
    @classmethod
    def validate_amount(cls, v: float) -> float:
        if v < 0:
            raise ValueError("Amount must be >= 0")
        return round(v, 2)


class ScoredTransaction(BaseModel):
    transaction_id: str
    timestamp: datetime
    amount: float
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel
    is_flagged: bool
    raw_if_score: float
    model_version: str
    latency_ms: float

    # Pass-through fields
    merchant_id: Optional[str] = None
    merchant_category: Optional[str] = None
    payment_method: Optional[PaymentMethod] = None
    country: Optional[str] = None
    ip_address: Optional[str] = None


class StatsResponse(BaseModel):
    total_scored: int
    flagged_count: int
    flag_rate_pct: float
    avg_risk_score: float
    risk_breakdown: dict[str, int]
    uptime_seconds: float
    model_version: str


def risk_level_from_score(score: float) -> tuple[RiskLevel, bool]:
    """
    Maps the [0, 1] risk score to a level and a flag decision.
    These thresholds are explicit precision/recall trade-offs.
    [0.00, 0.40) -> LOW, is_flagged=False
    [0.40, 0.65) -> MEDIUM, is_flagged=False
    [0.65, 0.82) -> HIGH, is_flagged=True
    [0.82, 1.00] -> CRITICAL, is_flagged=True
    """
    if score < 0.40:
        return RiskLevel.LOW, False
    elif score < 0.65:
        return RiskLevel.MEDIUM, False
    elif score < 0.82:
        return RiskLevel.HIGH, True
    else:
        return RiskLevel.CRITICAL, True
