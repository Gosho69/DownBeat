"""How good a score is at telling a good mix from a broken one, for train_scorer.py.

A pair is a good mix and the same one with a mistake. A score wins a pair if the good mix gets
more points. Two equal scores count as half, so guessing gives 0.5.
"""

from collections import defaultdict
from dataclasses import replace
from itertools import product

import numpy as np
from _common import read_csv
from analyse_tracks import OUT, SOURCES, mixotic_analysis
from mistakes import CORRECT, transposed

from downbeat.analysis import Analysis, load
from downbeat.mixing.plan import Candidate
from downbeat.mixing.rules import score_candidate
from downbeat.mixing.tempo import match_tempo

RESAMPLES = 2000


def make_pairs(rows: list[dict]) -> list[tuple[int, int]]:
    """Row numbers of the good and the broken mix, for every broken mix."""
    good = {r["group"]: i for i, r in enumerate(rows) if r["kind"] == CORRECT}
    return [(good[r["group"]], i) for i, r in enumerate(rows) if r["kind"] != CORRECT]


def wins(scores: np.ndarray, pairs: list[tuple[int, int]]) -> np.ndarray:
    good, broken = scores[np.array(pairs)].T
    return (good > broken) + 0.5 * (good == broken)


def interval(values: np.ndarray, rows: list[dict], pairs: list[tuple[int, int]]) -> list[float]:
    """95 % bootstrap interval of the average.

    Mixes with a song in common are alike, so songs are drawn, not single mixes. A pair counts
    as often as its two songs were drawn, one count times the other.

    If every pair is won, the interval is 1 to 1. That is no certainty: with 54 of 54 pairs won,
    the real accuracy can still be 0.93, or a bit less because songs are shared.
    """
    names = [(rows[i]["song_a"], rows[i]["song_b"]) for _, i in pairs]
    songs, places = np.unique(np.array(names), return_inverse=True)
    places = places.reshape(-1, 2)
    rng = np.random.default_rng(0)
    drawn = rng.multinomial(len(songs), np.full(len(songs), 1 / len(songs)), size=RESAMPLES)
    counts = drawn[:, places[:, 0]] * drawn[:, places[:, 1]]
    counts = counts[counts.sum(axis=1) > 0]  # with few pairs, a draw can miss all of them
    averages = counts @ values / counts.sum(axis=1)
    return [round(float(x), 3) for x in np.percentile(averages, [2.5, 97.5])]


def accuracy(scores: list[np.ndarray], rows: list[dict], pairs: list[tuple[int, int]]) -> dict:
    """Share of pairs won. `scores` has one array for every training run (seed)."""
    per_run = np.array([wins(s, pairs) for s in scores])
    return {
        "pairs": len(pairs),
        "accuracy": round(float(per_run.mean()), 3),
        "std_of_runs": round(float(per_run.mean(axis=1).std()), 3),
        "interval": interval(per_run.mean(axis=0), rows, pairs),
    }


def any_songs(scores: list[np.ndarray], rows: list[dict], split: str) -> dict:
    """How often a good mix gets more points than a broken mix of any other songs (AUC).

    Only if this is high can a mix be called good or broken from its score alone, without a
    better version to compare it with.
    """
    mine = [(i, r["kind"]) for i, r in enumerate(rows) if r["split"] == split]
    good = [i for i, kind in mine if kind == CORRECT]
    results = {}
    for name in dict.fromkeys(kind for _, kind in mine if kind != CORRECT):
        pairs = list(product(good, [i for i, kind in mine if kind == name]))
        results[name] = round(float(np.mean([wins(s, pairs) for s in scores])), 3)
    return results


def bucket(row: dict) -> str:
    """The genre, with the real DJ transitions apart from our own electronic ones."""
    return "mixotic" if row["source"] == "mixotic" else row["genre_b"]


def by_mistake(scores: list[np.ndarray], rows: list[dict], pairs: list[tuple[int, int]]) -> dict:
    kinds = dict.fromkeys(rows[i]["kind"] for _, i in pairs)
    return {
        name: accuracy(scores, rows, [p for p in pairs if rows[p[1]]["kind"] == name])
        for name in kinds
    }


def table(scores: list[np.ndarray], rows: list[dict], pairs: list[tuple[int, int]]) -> dict:
    """Accuracy over all pairs, for every kind of mistake and for every genre."""
    parts = {"all": pairs}
    for name in sorted({bucket(rows[i]) for _, i in pairs}):
        parts[f"genre {name}"] = [p for p in pairs if bucket(rows[p[1]]) == name]
    results = {name: accuracy(scores, rows, part) for name, part in parts.items()}
    return results | by_mistake(scores, rows, pairs)


def first_choice(scores: list[np.ndarray], pairs: list[tuple[int, int]]) -> dict:
    """How often the good mix is on top of all its broken versions (Hit@1), and by guessing.

    If it shares the top with others, one of them is picked at random.
    """
    versions = defaultdict(list)
    for good, broken in pairs:
        versions[good].append(broken)
    hits = [
        np.mean([(s[g] >= s[b].max()) / (1 + (s[b] == s[g]).sum()) for g, b in versions.items()])
        for s in scores
    ]
    return {
        "transitions": len(versions),
        "hit_at_1": round(float(np.mean(hits)), 3),
        "std_of_runs": round(float(np.std(hits)), 3),
        "guessing": round(float(np.mean([1 / (1 + len(b)) for b in versions.values()])), 3),
    }


def rule_scores(rows: list[dict]) -> np.ndarray:
    """B0's score of every mix, from the analyses in data/analysis/.

    Only use by_mistake() on it, because one number for all would be decided by how the pairs
    were made. B0 only knows the plan. It can't hear shifted beats, a wrong speed or two basses,
    so there both mixes have the same score and it gets 0.5. On key, vocals and phrase it is
    nearly perfect because its own rules chose the good mixes (see best_mix() and is_clean()).
    That says nothing about how good B0 is.
    """
    files = {(s["mix_number"], s["position"]): s["file"] for s in read_csv(SOURCES)}
    tracks: dict[str, Analysis] = {}

    def track(source: str, song: str) -> Analysis:
        if song not in tracks:
            mix, _, position = song.partition("/")
            path = (
                mixotic_analysis(files[str(int(mix)), position])
                if source == "mixotic"
                else (OUT / f"{song}.json")
            )
            if not path.exists():
                raise SystemExit(f"No analysis of song {song}. Run `make analyse-all` first.")
            tracks[song] = load(path)
        return tracks[song]

    scores = []
    for r in rows:
        a, b = (track(r["source"], r[f"song_{x}"]) for x in "ab")
        a, b = (replace(t, camelot=transposed(t.camelot, int(r[f"semitones_{x}"])))
                for t, x in ((a, "a"), (b, "b")))  # fmt: skip
        numbers = (int(r[n]) for n in ("exit_bar", "entry_bar", "length_bars", "lead_bars"))
        # The bars of a DJ's mix were checked, so B0 may trust them (see dj_mix()).
        if r["source"] == "mixotic":
            a, b = (replace(t, downbeat_agreement=1.0) for t in (a, b))
        c = Candidate(r["technique"], *numbers)
        scores.append(score_candidate(a, b, c, match_tempo(a, b))[0])
    return np.array(scores)
