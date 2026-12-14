"""Secret value wrapper and pluggable secret providers.

A SecretValue cannot be printed, logged, formatted or serialised by
accident - only .reveal() returns the plaintext. This makes leaking a
secret a deliberate act rather than an oversight.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod

from .redaction import MASK


class SecretValue:
    """Opaque wrapper. repr/str/format never reveal the value."""

    __slots__ = ("_value", "_source")

    def __init__(self, value: str, source: str = "env") -> None:
        self._value = value
        self._source = source

    def reveal(self) -> str:
        return self._value

    @property
    def source(self) -> str:
        return self._source

    def __bool__(self) -> bool:
        return bool(self._value)

    def __len__(self) -> int:
        return len(self._value)

    def __repr__(self) -> str:
        return f"SecretValue({MASK}, source={self._source!r})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return self.__repr__()

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SecretValue):
            # constant-time-ish; secrets here are config, not auth tokens
            return self._value == other._value
        return NotImplemented

    def __hash__(self) -> int:
        return hash(("SecretValue", self._value))


class SecretProvider(ABC):
    """Source of secrets. Production uses Azure Key Vault; dev uses env."""

    @abstractmethod
    def get(self, name: str) -> SecretValue | None: ...

    @property
    @abstractmethod
    def name(self) -> str: ...


class EnvSecretProvider(SecretProvider):
    """Reads from process environment. Suitable for local/dev/CI."""

    def __init__(self, prefix: str = "") -> None:
        self._prefix = prefix

    @property
    def name(self) -> str:
        return "environment"

    def get(self, name: str) -> SecretValue | None:
        raw = os.environ.get(self._prefix + name)
        return SecretValue(raw, self.name) if raw else None


class FileSecretProvider(SecretProvider):
    """Reads from a mounted secrets directory.

    This is the Kubernetes / Azure Container Apps CSI pattern: each secret
    is a file whose name is the key. Preferred over environment variables
    in production because env vars leak into crash dumps and child
    processes.
    """

    def __init__(self, directory: str) -> None:
        self._dir = directory

    @property
    def name(self) -> str:
        return f"file:{self._dir}"

    def get(self, name: str) -> SecretValue | None:
        path = os.path.join(self._dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read().strip()
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            return None
        return SecretValue(raw, self.name) if raw else None


class ChainedSecretProvider(SecretProvider):
    """Tries providers in order; first hit wins."""

    def __init__(self, *providers: SecretProvider) -> None:
        if not providers:
            raise ValueError("at least one provider required")
        self._providers = providers

    @property
    def name(self) -> str:
        return " -> ".join(p.name for p in self._providers)

    def get(self, name: str) -> SecretValue | None:
        for p in self._providers:
            got = p.get(name)
            if got is not None:
                return got
        return None
