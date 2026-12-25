from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from get_expired.models import DomainRecord


class ProviderError(RuntimeError):
    """Provider call failed in a way the CLI should surface."""


class Provider(ABC):
    name: str
    requires_key: bool = False
    stages: tuple[str, ...] = ()

    @abstractmethod
    def available(self) -> bool:
        """True if this provider can run with current config (free or keyed)."""

    @abstractmethod
    def fetch(self, **filters: Any) -> list[DomainRecord]:
        """Fetch domain rows. filters are provider-specific; unknown keys ignored."""

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available(),
            "requires_key": self.requires_key,
            "stages": list(self.stages),
        }
