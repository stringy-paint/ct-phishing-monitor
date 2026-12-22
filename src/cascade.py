"""Keputusan yang sama untuk kalibrasi, replay, inferensi, dan ekspor kebijakan."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Cascade:
    low: int
    high: int
    llm_alert: int
    llm_block: int

    def __post_init__(self) -> None:
        for low, high in ((self.low, self.high), (self.llm_alert, self.llm_block)):
            if not 0 <= low <= high <= 105:
                raise ValueError("ambang tidak sah; 105 berarti ambang dinonaktifkan")

    def uses_llm(self, rule: int) -> bool:
        return self.low <= rule < self.high

    def action(self, rule: int, llm: int | None = None) -> str:
        if rule < self.low:
            return "ignore"
        if rule >= self.high:
            return "block"
        if llm is None:
            return "pending"
        if llm >= self.llm_block:
            return "block"
        return "alert" if llm >= self.llm_alert else "ignore"
