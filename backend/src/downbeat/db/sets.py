"""Reads a set with its songs and transitions, for the API and for the worker.

The lists here count from 0. The numbers in the database and in the API count from 1.
"""

from dataclasses import dataclass
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session, lazyload

from downbeat.db.models import Mix, SetTrack, Track
from downbeat.mixing.sequence import Option, best_choices


@dataclass
class SetContent:
    rows: list[SetTrack]
    tracks: list[Track]
    # One entry per transition. Number i leads from song i into song i + 1.
    mixes: list[Mix | None]
    options: list[list[Option]]  # empty until the mix is ready
    picks: list[int | None]  # what the user picked, None = automatic
    choices: list[int] | None = None  # what is in effect, once every transition is ready
    problem: str | None = None  # why nothing is in effect, although every transition is ready

    @property
    def all_ready(self) -> bool:
        return bool(self.options) and all(self.options)

    def best(self, picks: list[int | None]) -> list[int] | None:
        return best_choices([t.bpm for t in self.tracks], self.options, picks)

    def fits(self, i: int, option: int) -> bool:
        """True if the user can pick this option without breaking the other picks."""
        picks = [*self.picks[:i], option, *self.picks[i + 1 :]]
        return not self.all_ready or self.best(picks) is not None


def read_set(db: Session, set_id: int) -> SetContent:
    query = (
        select(SetTrack, Track, Mix)
        .join(Track, Track.id == SetTrack.track_id)
        .outerjoin(Mix, Mix.id == SetTrack.mix_id)
        .where(SetTrack.set_id == set_id)
        .order_by(SetTrack.position)
        .options(lazyload(Mix.a), lazyload(Mix.b))  # we have the songs already
    )
    found = db.execute(query).all()
    content = SetContent([row for row, _, _ in found], [t for _, t, _ in found], [], [], [])
    for (_, a, _), (row, b, mix) in pairwise(found):
        # When a song in between was deleted, the mix can still be the one from that song.
        if mix and (mix.a_id, mix.b_id) != (a.id, b.id):
            mix = None
        ready = mix is not None and mix.status == "ready"
        content.mixes.append(mix)
        content.options.append([option(plan) for plan in mix.plans] if ready else [])
        content.picks.append(row.choice - 1 if ready and row.choice else None)
    if content.all_ready:
        choose(content)
    return content


def option(plan: dict) -> Option:
    return Option(
        exit_bar=plan["exit_bar"],
        entry_bar=plan["entry_bar"],
        length_bars=plan["length_bars"],
        b_rate=plan["b_rate"],
        score=plan["score"],
    )


def choose(content: SetContent) -> None:
    """Fill in choices, or the problem if no combination leaves enough room in every song."""
    automatic = [None] * len(content.mixes)
    content.choices = content.best(content.picks)
    if content.choices is None:  # after a new order the picks may not fit together any more
        content.picks = automatic
        content.choices = content.best(automatic)
    if content.choices is None:
        content.problem = find_problem(content)


def find_problem(content: SetContent) -> str:
    bpms = [t.bpm for t in content.tracks]
    for i in range(1, len(bpms) - 1):  # every song with a transition on both sides
        if best_choices(bpms[i - 1 : i + 2], content.options[i - 1 : i + 1], [None, None]) is None:
            return (
                f"{content.tracks[i].title} is too short for the transitions around it. "
                "Move it to the start or the end, or remove it"
            )
    return "The transitions leave too little room in the songs. Change the order or remove a song"
