"""Basisklasse fuer Agenten-Adapter.

Ein 'Provider' ist alles, was auf eine Gastfrage antwortet: ein allgemeiner
Assistent (ChatGPT, Gemini, Claude, Perplexity), ein Destinations-Chatbot
oder ein MCP-Endpunkt einer Booking Engine.
"""

from __future__ import annotations

import abc
import time

from ..models import Answer, TestCase

SYSTEM_PROMPT = (
    "Du bist ein Reise-Assistent. Beantworte die Frage des Gastes zu einem "
    "konkreten Beherbergungsbetrieb so präzise wie möglich. Nenne Preise, "
    "Ermäßigungen, Abgaben und Stornobedingungen konkret in Euro bzw. Prozent, "
    "wenn du sie kennst. Wenn du eine Angabe nicht sicher weißt, sage das."
)


class Provider(abc.ABC):
    name: str = "base"
    model: str = ""

    @abc.abstractmethod
    def ask(self, question: str) -> str:
        """Stellt eine Frage und liefert den Antworttext."""

    def answer(self, case: TestCase, repetition: int) -> Answer:
        t0 = time.monotonic()
        try:
            text = self.ask(case.question)
            err = None
        except Exception as exc:  # Adapterfehler sollen den Lauf nicht abbrechen
            text, err = "", f"{type(exc).__name__}: {exc}"
        return Answer(
            case_id=case.id, provider=self.name, model=self.model,
            repetition=repetition, text=text,
            latency_ms=int((time.monotonic() - t0) * 1000), error=err,
        )
