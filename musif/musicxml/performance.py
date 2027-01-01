"""
The order in which the measures of a MusicXML file are played, read from the
file's own marks: repeat barlines, voltas, segno, coda, *Fine*, *da capo* and
*dal segno* (as ``<sound>`` attributes or as words).

This is the fallback of the unfolding of repeats when the MuseScore file of a
score is missing or cannot be used: the order is otherwise the one that ms3
gives the MuseScore file. It follows the same conventions as MuseScore's
playback, which ms3 reproduces:

* a backward repeat goes back to the last forward repeat, or to the measure
  after the previous backward repeat, or to the beginning; it is taken
  ``times - 1`` times (once by default);
* a volta is played in the passes its numbers name, and skipped otherwise;
* *da capo* and *dal segno* jump, at the end of their measure, to the first
  measure or to the segno; after the jump repeats are not taken again and the
  last volta of each repeat is played; the music then stops at the end of the
  measure marked *Fine*, or goes from *To Coda* to the coda.
"""
import re
import xml.etree.ElementTree as ET
from typing import List, Optional

_DA_CAPO = re.compile(r"^\W*(da\s*capo|d\.\s*c\.?)(\W|$)", re.IGNORECASE)
_DAL_SEGNO = re.compile(r"^\W*(dal\s*segno|d\.\s*s\.?)(\W|$)", re.IGNORECASE)
_FINE = re.compile(r"^\W*fine\W*$", re.IGNORECASE)
_TO_CODA = re.compile(r"^\W*(to\s+coda|al\s+coda)\W*$", re.IGNORECASE)


class _Measure:
    def __init__(self):
        self.forward = False
        self.backward = 0          # times of a backward repeat (0: none)
        self.volta = None          # numbers of the volta the measure belongs to
        self.volta_end = False     # the volta ends with this measure
        self.segno = False
        self.coda = False
        self.to_coda = False
        self.fine = False
        self.da_capo = False
        self.dal_segno = False


def _volta_numbers(text: str) -> List[int]:
    return [int(n) for n in re.findall(r"\d+", text or "")]


def read_marks(file_path: str) -> Optional[List[_Measure]]:
    """The repeat marks of each measure of the first part of a MusicXML
    file, in the order of the file. None if the file cannot be read."""
    try:
        root = ET.parse(file_path).getroot()
    except Exception:
        return None
    part = root.find("part")
    if part is None:
        return None
    measures, volta = [], None
    for element in part.findall("measure"):
        m = _Measure()
        starts_volta = None
        for barline in element.iter("barline"):
            repeat = barline.find("repeat")
            if repeat is not None:
                if repeat.get("direction") == "forward":
                    m.forward = True
                elif repeat.get("direction") == "backward":
                    m.backward = int(repeat.get("times") or 2)
            ending = barline.find("ending")
            if ending is not None:
                if ending.get("type") == "start":
                    starts_volta = _volta_numbers(ending.get("number"))
                elif ending.get("type") in ("stop", "discontinue"):
                    m.volta_end = True
        if starts_volta:
            volta = starts_volta
        m.volta = volta
        if m.volta_end:
            volta = None
        for sound in element.iter("sound"):
            m.segno |= sound.get("segno") is not None
            m.coda |= sound.get("coda") is not None
            m.to_coda |= sound.get("tocoda") is not None
            m.fine |= sound.get("fine") is not None
            m.da_capo |= sound.get("dacapo") == "yes"
            m.dal_segno |= sound.get("dalsegno") is not None
        for direction_type in element.iter("direction-type"):
            m.segno |= direction_type.find("segno") is not None
            m.coda |= direction_type.find("coda") is not None
            for words in direction_type.iter("words"):
                text = (words.text or "").strip()
                m.fine |= bool(_FINE.match(text))
                m.to_coda |= bool(_TO_CODA.match(text))
                m.da_capo |= bool(_DA_CAPO.match(text))
                m.dal_segno |= bool(_DAL_SEGNO.match(text))
        # a coda sign in a measure that also says "To Coda" is the departure
        if m.to_coda:
            m.coda = False
        measures.append(m)
    return measures


def _volta_end(measures: List[_Measure], index: int) -> int:
    """Index of the last measure of the volta that starts at `index`."""
    numbers = measures[index].volta
    j = index
    while j + 1 < len(measures) and measures[j + 1].volta == numbers and not measures[j].volta_end:
        j += 1
    return j


def _last_volta_number(measures: List[_Measure], index: int) -> int:
    """The highest volta number of the repeat the volta at `index` belongs to."""
    highest = max(measures[index].volta)
    j = index
    while j + 1 < len(measures):
        j += 1
        if measures[j].volta:
            highest = max(highest, max(measures[j].volta))
        elif measures[j - 1].volta_end or measures[j - 1].volta is None:
            break
    return highest


def performance_order_from_marks(measures: List[_Measure]) -> List[int]:
    """The 1-based positions of the measures in the order they are played."""
    n = len(measures)
    order = []
    i = 0
    section_start = 0
    pass_number = 1
    taken = {}
    jumped = False
    arrived_by_repeat = False
    guard = 20 * n + 100
    while i < n and len(order) < guard:
        m = measures[i]
        if m.forward and not arrived_by_repeat and not jumped:
            section_start, pass_number = i, 1
        arrived_by_repeat = False
        if m.volta:
            wanted = _last_volta_number(measures, i) if jumped else pass_number
            if wanted not in m.volta:
                i = _volta_end(measures, i) + 1
                continue
        order.append(i + 1)
        if jumped and m.fine:
            break
        if jumped and m.to_coda:
            target = next((j for j in range(i + 1, n) if measures[j].coda), None)
            if target is None:
                break
            i = target
            continue
        if m.backward and not jumped:
            count = taken.get(i, 0) + 1
            if count < m.backward:
                taken[i] = count
                pass_number += 1
                i = section_start
                arrived_by_repeat = True
                continue
            taken[i] = 0
            pass_number = 1
            section_start = i + 1
        if not jumped and (m.da_capo or m.dal_segno):
            jumped = True
            if m.dal_segno:
                target = next((j for j in range(n) if measures[j].segno), None)
                i = target if target is not None else 0
            else:
                i = 0
            continue
        i += 1
    return order


def musicxml_performance_order(file_path: str) -> Optional[List[int]]:
    """
    The order in which the measures of a MusicXML file are played: the
    1-based position of each measure played, in the order of the file (as
    ms3's ``mc``). None if the file cannot be read.
    """
    measures = read_marks(file_path)
    if not measures:
        return None
    return performance_order_from_marks(measures)


def has_repeats(file_path: str) -> bool:
    """Whether a MusicXML file has any repeat barline, volta or jump."""
    measures = read_marks(file_path) or []
    return any(
        m.forward or m.backward or m.volta or m.da_capo or m.dal_segno
        for m in measures
    )


def align_measures(reference: list, target: list) -> dict:
    """
    A mapping from the 1-based positions of the measures of one file to those
    of another file of the same music barred differently, by their lengths:
    runs of measures of equal lengths are matched, and so are runs of equal
    size that differ (an upbeat written otherwise). Positions that cannot be
    matched are left out.
    """
    from difflib import SequenceMatcher

    mapping = {}
    matcher = SequenceMatcher(None, reference, target, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                mapping[i1 + k + 1] = j1 + k + 1
    return mapping
