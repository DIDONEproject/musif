import re
from typing import Dict, List

from musif.config import ExtractConfiguration
from musif.extract.common import _filter_parts_data
from musif.extract.constants import (DATA_MUSESCORE_SCORE,
                                     DATA_PART_ABBREVIATION,
                                     DATA_REPEATS_UNFOLDED,
                                     DATA_HARMONY_UNFOLDED)
from musif.extract.features.core.constants import DATA_NOTES, DATA_NOTES_POSITIONS
from musif.extract.features.prefix import get_part_feature, get_score_feature

from .constants import *
from .utils import get_emphasised_scale_degrees_relative


def _relative_degrees(part_data: dict, score_data: dict, cfg: ExtractConfiguration):
    return get_emphasised_scale_degrees_relative(
        part_data[DATA_NOTES],
        score_data,
        # whether the score and its analysis were unfolded alike (only
        # ms3's own order unfolds the analysis; a score unfolded otherwise is
        # matched with its analysis as written, by measure number)
        expanded=bool(score_data.get(DATA_HARMONY_UNFOLDED,
                                     score_data.get(DATA_REPEATS_UNFOLDED,
                                     DATA_HARMONY_UNFOLDED))),
        positions=part_data.get(DATA_NOTES_POSITIONS),
    )


def update_part_objects(
    score_data: dict, part_data: dict, cfg: ExtractConfiguration, part_features: dict
):
    if score_data[DATA_MUSESCORE_SCORE] is not None:
        notes_per_degree_relative = _relative_degrees(part_data, score_data, cfg)
        if notes_per_degree_relative is None: # No harmonic data in the musescore file (or window)
            return

        all_degrees = sum(value for value in notes_per_degree_relative.values())

        for key, value in notes_per_degree_relative.items():
            part_features[DEGREE_RELATIVE_COUNT.format(key=key)] = value
            part_features[DEGREE_RELATIVE_PER.format(key=key)] = (
                value / all_degrees if all_degrees != 0 else float("nan")
            )


def update_score_objects(
    score_data: dict,
    parts_data: List[dict],
    cfg: ExtractConfiguration,
    parts_features: List[dict],
    score_features: dict,
):

    parts_data = _filter_parts_data(parts_data, cfg.parts_filter)

    features = {}

    if len(parts_data) == 0:
        return

    if score_data[DATA_MUSESCORE_SCORE] is None:
        return

    score_notes_per_degree = {}

    for part_data in parts_data:
        notes_per_degree_relative = _relative_degrees(part_data, score_data, cfg)
        if notes_per_degree_relative is None:
            # no harmonic data in the musescore file (or window)
            continue

        for degree, notes in notes_per_degree_relative.items():
            if degree not in score_notes_per_degree:
                score_notes_per_degree[degree] = 0
            score_notes_per_degree[degree] += notes

    all_score_degrees = sum(value for value in score_notes_per_degree.values())

    for degree, value in score_notes_per_degree.items():
        features[get_score_feature(DEGREE_RELATIVE_COUNT.format(key=degree))] = value
        features[get_score_feature(DEGREE_RELATIVE_PER.format(key=degree))] = (
            value / all_score_degrees if all_score_degrees != 0 else float("nan")
        )

    # Promote part-level relative degrees to score scope. Staves sharing an
    # abbreviation are one logical part: counts summed, percentages
    # recomputed (the old copy loop silently kept only the last staff).
    count_pattern = re.compile(DEGREE_RELATIVE_COUNT.format(key="(.+)"))

    part_degree_counts: Dict[str, Dict[str, int]] = {}
    for part_data, part_features in zip(parts_data, parts_features):
        part = part_data[DATA_PART_ABBREVIATION]
        counts = part_degree_counts.setdefault(part, {})
        for feature_name, value in part_features.items():
            match = count_pattern.fullmatch(feature_name)
            if match:
                degree = match.group(1)
                counts[degree] = counts.get(degree, 0) + value

    for part, counts in part_degree_counts.items():
        part_total = sum(counts.values())
        for degree, value in counts.items():
            features[
                get_part_feature(part, DEGREE_RELATIVE_COUNT.format(key=degree))
            ] = value
            features[
                get_part_feature(part, DEGREE_RELATIVE_PER.format(key=degree))
            ] = (value / part_total if part_total != 0 else float("nan"))

    score_features.update(features)
