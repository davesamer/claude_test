"""Laufsteuerung: Testsuite x Provider x Wiederholungen.

Antworten werden roh auf Platte geschrieben (JSONL). Das ist der Audit-Trail:
Jede Bewertung laesst sich spaeter auf die Originalantwort zurueckfuehren,
und die Bewertungslogik kann ohne neue API-Kosten erneut laufen.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable

from .models import Answer, TestCase
from .providers.base import Provider


def run_suite(cases: Iterable[TestCase], providers: list[Provider], repetitions: int = 5,
              workers: int = 4, out_path: Path | None = None,
              progress: Callable[[int, int], None] | None = None) -> list[Answer]:
    cases = list(cases)
    jobs: list[tuple[Provider, TestCase, int]] = [
        (p, c, r) for p in providers for c in cases for r in range(repetitions)
    ]
    answers: list[Answer] = []
    done = 0
    fh = out_path.open("a", encoding="utf-8") if out_path else None

    def work(job: tuple[Provider, TestCase, int]) -> Answer:
        provider, case, rep = job
        return provider.answer(case, rep)

    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for ans in pool.map(work, jobs):
                answers.append(ans)
                if fh:
                    fh.write(json.dumps(ans.to_dict(), ensure_ascii=False) + "\n")
                done += 1
                if progress and (done % 10 == 0 or done == len(jobs)):
                    progress(done, len(jobs))
    finally:
        if fh:
            fh.close()
    return answers


def load_answers(path: Path) -> list[Answer]:
    out: list[Answer] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(Answer(**json.loads(line)))
    return out


def new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S")
