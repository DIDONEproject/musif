"""
Features of the demands that a vocal line makes on the singer: the longest
melisma, the longest run of fast notes, the fermatas, the length of the
phrases and the longest note.

Durations are measured in metrical beats: the beat of the time signature in
force at each note, as music21 defines it (a crotchet in C, 2/4 and 3/4, a
minim in 2/2, a dotted crotchet in 3/8, 6/8 and 12/8). A phrase of eight
minims in alla breve thus lasts as many beats as one of eight crotchets in
common time.

Only parts of the voice family are measured. Staves that share an
abbreviation (two sopranos) are one logical part: their maxima are the
largest of the staves, their fermatas are added, and the percentile of the
phrase lengths is taken over the phrases of all the staves.

The functions ``vocal_events`` and ``vocal_statistics`` are public, so that
the same measures can be taken on a window of a part (for instance, the last
vocal period of a section) outside the extraction.
"""
import bisect
from typing import List, Optional, Tuple

import numpy as np
from music21 import chord, expressions
from music21.stream import Part

from musif.cache import isinstance
from musif.common._constants import VOICE_FAMILY
from musif.config import ExtractConfiguration
from musif.extract.common import _filter_parts_data
from musif.extract.constants import (
    DATA_FAMILY,
    DATA_PART,
    DATA_PART_ABBREVIATION,
    DATA_SOUND_ABBREVIATION,
)
from musif.extract.features.prefix import get_part_feature, get_sound_feature

from .constants import *

DATA_VOCAL_STATISTICS = "vocal_statistics"

# An event: ("note" or "rest", duration in quarter notes, duration in
# metrical beats, the music21 element; None for merged rests)
Event = Tuple[str, float, float, object]


def beat_of(flat_part) -> callable:
    """
    A function from an offset (quarter notes, in the flattened part) to the
    metrical beat, in quarter notes, of the time signature in force there.
    Without any time signature the beat is a crotchet.
    """
    signatures = [
        (float(ts.offset), float(ts.beatDuration.quarterLength))
        for ts in flat_part.getElementsByClass("TimeSignature")
    ] or [(0.0, 1.0)]
    offsets = [offset for offset, _ in signatures]

    def beat(offset: float) -> float:
        index = bisect.bisect_right(offsets, offset + 1e-6) - 1
        return signatures[max(index, 0)][1]

    return beat


def vocal_events(
    part: Part, start: Optional[float] = None, end: Optional[float] = None
) -> List[Event]:
    """
    The notes and rests of a vocal part in time order, tied notes merged into
    one, grace notes left out (they have no notated duration) and consecutive
    rests merged into one (e.g. the whole-bar rests of a ritornello).

    Parameters
    ----------
    part : Part
        Music21 part (it is not modified)
    start, end : float, optional
        Keep only the elements whose onset lies in [start, end), in quarter
        notes from the beginning of the part

    Returns
    -------
    List of events (kind, quarter notes, metrical beats, element)
    """
    held_fermatas = _tied_fermatas(part)
    flat = part.stripTies().flatten()  # a copy: the part is not modified
    for element in flat.notes:
        key = (round(float(element.offset), 6), _pitch_key(element))
        if key in held_fermatas and not _has_fermata(element):
            element.expressions.append(expressions.Fermata())
    beat = beat_of(flat)
    events = []
    for element in flat.notesAndRests:
        quarters = float(element.quarterLength)
        if quarters <= 0:
            continue
        offset = float(element.offset)
        if start is not None and offset < start - 1e-6:
            continue
        if end is not None and offset >= end - 1e-6:
            continue
        kind = "rest" if element.isRest else "note"
        beats = quarters / beat(offset)
        if kind == "rest" and events and events[-1][0] == "rest":
            previous = events[-1]
            events[-1] = ("rest", previous[1] + quarters, previous[2] + beats, None)
        else:
            events.append((kind, quarters, beats, element))
    return events


def _phrase_lengths(events: List[Event]) -> List[float]:
    """Lengths in beats of the phrases: a phrase ends at any rest, and its
    length is the sum of the durations of its notes."""
    lengths, current, in_phrase = [], 0.0, False
    for kind, _, beats, _ in events:
        if kind == "rest":
            if in_phrase:
                lengths.append(current)
            current, in_phrase = 0.0, False
        else:
            current += beats
            in_phrase = True
    if in_phrase:
        lengths.append(current)
    return lengths


def _melisma_max(events: List[Event]) -> int:
    """Largest number of notes sung on one syllable: from a note carrying a
    syllable up to the next one; a rest ends the melisma."""
    best = count = 0
    for kind, _, _, element in events:
        if kind == "rest":
            count = 0
        elif element.lyrics:
            count = 1
        elif count:
            count += 1
        best = max(best, count)
    return best


def _fast_run_max(events: List[Event]) -> int:
    """Longest run of consecutive notes of a semiquaver or shorter."""
    best = current = 0
    for kind, quarters, _, _ in events:
        current = current + 1 if (kind == "note" and quarters <= FAST_NOTE_QL + 1e-9) else 0
        best = max(best, current)
    return best


def _has_fermata(element) -> bool:
    return any(isinstance(e, expressions.Fermata) for e in element.expressions)


def _pitch_key(element) -> tuple:
    return tuple(sorted(p.midi for p in element.pitches))


def _tied_fermatas(part: Part) -> set:
    """Onsets (and pitches) of the tied notes that carry a fermata on a later
    note of the tie. music21's stripTies keeps only the expressions of the
    first note of a tie, and a fermata is often written over the last one
    (the note held to the end of the fermata); the merged note must keep it."""
    found, open_ties = set(), {}
    for element in part.flatten().notes:
        if element.duration.isGrace:
            continue
        key = _pitch_key(element)
        onset = round(float(element.offset), 6)
        kind = element.tie.type if element.tie is not None else None
        if kind in ("stop", "continue") and key in open_ties:
            if _has_fermata(element):
                found.add((open_ties[key], key))
            if kind == "stop":
                del open_ties[key]
        elif kind == "start":
            open_ties[key] = onset
    return found


def vocal_statistics(events: List[Event]) -> Optional[dict]:
    """
    The vocal features of a list of events, and the phrase lengths they
    were computed from (key ``"phrases"``, used to pool several staves).
    None when there is no note.
    """
    notes = [event for event in events if event[0] == "note"]
    if not notes:
        return None
    phrases = _phrase_lengths(events)
    return {
        MELISMA_MAX: _melisma_max(events),
        FAST_RUN_MAX: _fast_run_max(events),
        FERMATAS: sum(_has_fermata(element) for _, _, _, element in notes),
        PHRASE_P90: float(np.quantile(phrases, PHRASE_QUANTILE)),
        HELD_NOTE_MAX: max(beats for _, _, beats, _ in notes),
        "phrases": phrases,
    }


def _pooled(statistics: List[dict]) -> dict:
    """The features of one logical part made of several staves."""
    phrases = [length for s in statistics for length in s["phrases"]]
    return {
        MELISMA_MAX: max(s[MELISMA_MAX] for s in statistics),
        FAST_RUN_MAX: max(s[FAST_RUN_MAX] for s in statistics),
        FERMATAS: sum(s[FERMATAS] for s in statistics),
        PHRASE_P90: float(np.quantile(phrases, PHRASE_QUANTILE)),
        HELD_NOTE_MAX: max(s[HELD_NOTE_MAX] for s in statistics),
    }


def update_part_objects(
    score_data: dict, part_data: dict, cfg: ExtractConfiguration, part_features: dict
):
    if part_data[DATA_FAMILY] != VOICE_FAMILY:
        return
    statistics = vocal_statistics(vocal_events(part_data[DATA_PART]))
    part_data[DATA_VOCAL_STATISTICS] = statistics
    if statistics is not None:
        part_features.update({name: statistics[name] for name in VOCAL_FEATURES})


def update_score_objects(
    score_data: dict,
    parts_data: List[dict],
    cfg: ExtractConfiguration,
    parts_features: List[dict],
    score_features: dict,
):
    parts_data = _filter_parts_data(parts_data, cfg.parts_filter)
    by_part, by_sound = {}, {}
    for part_data in parts_data:
        statistics = part_data.get(DATA_VOCAL_STATISTICS)
        if statistics is None:
            continue
        by_part.setdefault(part_data[DATA_PART_ABBREVIATION], []).append(statistics)
        by_sound.setdefault(part_data[DATA_SOUND_ABBREVIATION], []).append(statistics)
    for part, statistics in by_part.items():
        for name, value in _pooled(statistics).items():
            score_features[get_part_feature(part, name)] = value
    for sound, statistics in by_sound.items():
        for name, value in _pooled(statistics).items():
            score_features[get_sound_feature(sound, name)] = value
