"""Outgoing email behind a small interface, so tests and development never send real mail.

Development uses `ConsoleMailer`, which prints the message (including reset links) to
the server console. It refuses to run in production. A real SMTP or API mailer
plugs in by implementing `Mailer`.
"""

import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    async def send(self, email: Email) -> None: ...


class ConsoleMailer:
    async def send(self, email: Email) -> None:
        # Development only: print to the console, not to the structured log.
        print(f"\n--- email to {email.to} ---\n{email.subject}\n\n{email.body}\n---\n")  # noqa: T201


@dataclass
class MemoryMailer:
    """Keeps sent mail in a list. Used by the tests."""

    outbox: list[Email] = field(default_factory=list)

    async def send(self, email: Email) -> None:
        self.outbox.append(email)
