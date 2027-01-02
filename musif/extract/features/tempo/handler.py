from enum import Enum
from typing import List

from music21.expressions import TextExpression
from music21.stream import Measure

from musif.cache import isinstance
from music21.meter import TimeSignature as M21TimeSignature

from musif.config import ExtractConfiguration
from musif.extract.constants import (
    DATA_NUMERIC_TEMPO,
    DATA_REPEATS_UNFOLDED,
    DATA_REPEATS_UNFOLDED_BY,
    DATA_REPRISE_INSTRUCTION,
    DATA_PART,
    DATA_SCORE,
    GLOBAL_TIME_SIGNATURE,
)
from musif.musicxml.tempo import (
    get_number_of_beats,
    get_tempo_grouped_1,
    get_tempo_grouped_2,
    get_time_signature_type,
)

from . import constants as C


class TempoGroup2(Enum):
    NA = "NA"
    SLOW = "Slow"
    MODERATE = "Moderate"
    FAST = "Fast"


def update_part_objects(
    score_data: dict, part_data: dict, cfg: ExtractConfiguration, part_features: dict
):
    part = part_data[DATA_PART]

    (
        time_signature,
        measures,
        time_signatures,
        time_signature_grouped,
        number_of_beats,
    ) = extract_time_signatures(list(part.getElementsByClass(Measure)), score_data)
    part_data.update(
        {
            C.TIME_SIGNATURES: time_signatures,
            C.TS_MEASURES: measures,
        }
    )
    part_features.update(
        {
            C.TIME_SIGNATURE: time_signature,
            C.TIME_SIGNATURE_GROUPED: time_signature_grouped,
            C.NUMBER_OF_BEATS: number_of_beats,
        }
    )


def update_score_objects(
    score_data: dict,
    parts_data: List[dict],
    cfg: ExtractConfiguration,
    parts_features: List[dict],
    score_features: dict,
):

    score = score_data[DATA_SCORE]
    # for the features, we use the first part as reference!
    part = score.parts[0]
    numeric_tempo, tempo_mark = extract_tempo(score_data, part)
    tempo_grouped_1 = get_tempo_grouped_1(tempo_mark)
    tempo_grouped_2 = get_tempo_grouped_2(tempo_grouped_1)

    (
        time_signature,
        measures,
        time_signatures,
        time_signature_grouped,
        number_of_beats,
    ) = extract_time_signatures(list(part.getElementsByClass(Measure)), score_data)

    score_features.update(
        {
            C.TEMPO: tempo_mark,
            C.NUMERIC_TEMPO: numeric_tempo,
            C.REPRISE_INSTRUCTION: score_data.get(DATA_REPRISE_INSTRUCTION, "NA"),
            # whether the measures were unfolded in the order they are played
            # (expand_repeats); 0 for a score analysed as written
            C.REPEATS_UNFOLDED: score_data.get(DATA_REPEATS_UNFOLDED, 0),
            # how the order was found: ms3, ms3_aligned, musicxml or none
            C.REPEATS_UNFOLDED_BY: score_data.get(DATA_REPEATS_UNFOLDED_BY, "none"),
            C.TIME_SIGNATURE: time_signature,
            C.TIME_SIGNATURE_GROUPED: time_signature_grouped,
            C.NUMBER_OF_BEATS: number_of_beats,
            C.TEMPO_GROUPED_1: tempo_grouped_1,
            C.TEMPO_GROUPED_2: tempo_grouped_2,
        }
    )


def extract_time_signatures(measures: list, score_data: dict) -> tuple:
    """
    Extracts time signatures from a list of measures and returns relevant information.

    Args:
        measures (list): A list of measures.
        score_data (dict): A dictionary containing score data.

    Returns:
        tuple: A tuple containing the time signature, dictionary of measures and their
        indices, list of time signatures, time signature type, and number of beats.

    The function extracts time signatures from a list of measures and returns
    relevant information. The function takes two arguments, measures and
    score_data. measures is a list of measures and score_data is a dictionary
    containing score data. The function returns a tuple containing the time
    signature, dictionary of measures and their indices, list of time signatures,
    time signature type, and number of beats.

    The function ases `'NA'` as the time signature if no time signature is found
    in the score.
    """

    ts_measures = {}
    time_signatures = []
    for i, element in enumerate(measures):
        # a measure's own time signature always wins, even when its measure
        # number repeats (repeats/windows): the old lookup silently replaced
        # a real metre change with the earlier same-numbered measure's TS
        if element.timeSignature is not None:
            time_signatures.append(element.timeSignature.ratioString)
        elif element.measureNumber in ts_measures:
            time_signatures.append(time_signatures[ts_measures[element.measureNumber]])
        elif len(time_signatures) >= 1:
            time_signatures.append(time_signatures[-1])
        else:
            # window slices carry the prevailing TS at Part level: resolve it
            # from context before falling back to the score-global metre
            context_ts = element.getContextByClass(M21TimeSignature)
            if hasattr(context_ts, "ratioString"):
                time_signatures.append(context_ts.ratioString)
            elif hasattr(score_data.get(GLOBAL_TIME_SIGNATURE), 'ratioString'):
                time_signatures.append(
                    score_data[GLOBAL_TIME_SIGNATURE].ratioString
                )
            else:
                time_signatures.append("NA")

        if element.measureNumber not in ts_measures:
            ts_measures[element.measureNumber] = i

    time_signatures_set = set(time_signatures)
    time_signature = list(sorted(time_signatures_set, key=time_signatures.index))[0] if time_signatures_set else ''

    time_signature_grouped = get_time_signature_type(time_signature)
    number_of_beats = get_number_of_beats(time_signature)

    return (
        time_signature,
        ts_measures,
        time_signatures,
        time_signature_grouped,
        number_of_beats,
    )


# Words that name a manner of performance rather than a speed: a heading only
# when no word of speed stands in the heading bars ("Arbitrio" over a pickup
# followed by "Allegro" over the first bar: the tempo is Allegro)
MANNER_TERMS = ("Parlante", "Arbitrio")


def extract_tempo(score_data, part):
    numeric_tempo = score_data[DATA_NUMERIC_TEMPO]
    tempo_mark = TempoGroup2.NA.value
    manner = None
    examined = 0
    for measure in part:
        if not isinstance(measure, Measure):
            continue
        examined += 1
        for element in measure:
            if isinstance(element, TextExpression):
                grouped = get_tempo_grouped_1(element.content)
                if grouped == "NA":
                    continue
                if grouped in MANNER_TERMS:
                    manner = manner or element.content
                    continue
                tempo_mark = element.content
                # the heading comes first; a later word of the measure
                # ("sostenuto" under an "Allegro moderato") is an
                # expression mark and used to replace it
                break
        # Only the first bar counts; when it is a pickup that carries no
        # heading, the heading stands over the first full bar.
        is_pickup = examined == 1 and measure.number == 0
        if tempo_mark != TempoGroup2.NA.value or not is_pickup:
            break
    if tempo_mark == TempoGroup2.NA.value and manner is not None:
        tempo_mark = manner
    return numeric_tempo, tempo_mark
