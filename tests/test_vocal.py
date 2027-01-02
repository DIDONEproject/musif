"""Vocal features (module ``vocal``), the tessitura (module ``ambitus``) and
the order of the measures read from a MusicXML file's marks."""
import textwrap

import pytest
from music21 import chord, expressions, meter, note, stream, tie

from musif.extract.features.ambitus.handler import tessitura_pitches, weighted_quantile
from musif.extract.features.vocal.constants import (
    FAST_RUN_MAX,
    FERMATAS,
    HELD_NOTE_MAX,
    MELISMA_MAX,
    PHRASE_P90,
)
from musif.extract.features.vocal.handler import vocal_events, vocal_statistics
from musif.musicxml.performance import align_measures, musicxml_performance_order


def _note(pitch, ql, lyric=None, fermata=False):
    n = note.Note(pitch, quarterLength=ql)
    if lyric:
        n.addLyric(lyric)
    if fermata:
        n.expressions.append(expressions.Fermata())
    return n


def _part(measures, ts="4/4"):
    """A part from lists of notes and rests, one list per measure."""
    part = stream.Part()
    for index, elements in enumerate(measures):
        m = stream.Measure(number=index + 1)
        if index == 0 and ts:
            m.insert(0, meter.TimeSignature(ts))
        for element in elements:
            m.append(element)
        part.append(m)
    return part


def _stats(part):
    return vocal_statistics(vocal_events(part))


class TestVocalFeatures:
    def test_melisma_counts_the_notes_of_one_syllable(self):
        part = _part([
            [_note("C5", 1, "a"), _note("D5", 0.5), _note("E5", 0.5), _note("F5", 1, "mor"), _note("G5", 1)],
        ])
        assert _stats(part)[MELISMA_MAX] == 3

    def test_a_rest_ends_the_melisma(self):
        part = _part([
            [_note("C5", 1, "a"), _note("D5", 1), note.Rest(quarterLength=1), _note("E5", 0.5), _note("F5", 0.5)],
        ])
        assert _stats(part)[MELISMA_MAX] == 2

    def test_fast_run_counts_consecutive_semiquavers_or_shorter(self):
        run = [_note("C5", 0.25) for _ in range(5)]
        part = _part([[_note("C5", 1, "a")] + run + [_note("D5", 0.5)] + [_note("E5", 0.25) for _ in range(3)]])
        assert _stats(part)[FAST_RUN_MAX] == 5

    def test_fermatas_are_counted_on_notes(self):
        part = _part([[_note("C5", 2, "a", fermata=True), _note("D5", 2, "mor", fermata=True)]])
        assert _stats(part)[FERMATAS] == 2

    def test_tied_notes_are_one_note(self):
        first, second = _note("C5", 4, "a"), _note("C5", 2)
        first.tie, second.tie = tie.Tie("start"), tie.Tie("stop")
        part = _part([[first], [second, note.Rest(quarterLength=2)]])
        assert _stats(part)[HELD_NOTE_MAX] == 6

    def test_a_fermata_on_the_last_note_of_a_tie_is_counted_once(self):
        first, second = _note("C5", 4, "a"), _note("C5", 2, fermata=True)
        first.tie, second.tie = tie.Tie("start"), tie.Tie("stop")
        part = _part([[first], [second, note.Rest(quarterLength=2)]])
        assert _stats(part)[FERMATAS] == 1
        assert not first.expressions  # the part itself is not modified

    def test_a_fermata_on_every_note_of_a_tie_is_counted_once(self):
        first, second = _note("C5", 4, "a", fermata=True), _note("C5", 2, fermata=True)
        first.tie, second.tie = tie.Tie("start"), tie.Tie("stop")
        part = _part([[first], [second, note.Rest(quarterLength=2)]])
        assert _stats(part)[FERMATAS] == 1

    def test_durations_are_in_metrical_beats(self):
        # a semibreve is two beats in 2/2 and four in 4/4
        assert _stats(_part([[_note("C5", 4, "a")]], ts="2/2"))[HELD_NOTE_MAX] == 2
        assert _stats(_part([[_note("C5", 4, "a")]], ts="4/4"))[HELD_NOTE_MAX] == 4
        # 3/8 has one beat, a dotted crotchet, per bar
        assert _stats(_part([[_note("C5", 1.5, "a")]], ts="3/8"))[HELD_NOTE_MAX] == 1

    def test_the_beat_follows_a_change_of_metre(self):
        part = _part([[_note("C5", 4, "a")], [_note("D5", 4)]])
        part.getElementsByClass(stream.Measure)[1].insert(0, meter.TimeSignature("2/2"))
        events = vocal_events(part)
        assert [e[2] for e in events] == [4, 2]

    def test_phrases_end_at_any_rest(self):
        # phrases of 4, 2 and 6 beats
        part = _part([
            [_note("C5", 2, "a"), _note("D5", 2)],
            [note.Rest(quarterLength=0.5), _note("E5", 2, "b"), note.Rest(quarterLength=1.5)],
            [_note("F5", 4, "c")], [_note("G5", 2), note.Rest(quarterLength=2)],
        ])
        stats = _stats(part)
        assert stats["phrases"] == [4, 2, 6]
        assert stats[PHRASE_P90] == pytest.approx(5.6)

    def test_grace_notes_are_left_out(self):
        grace = _note("B4", 1).getGrace()
        part = _part([[grace, _note("C5", 4, "a")]])
        assert len([e for e in vocal_events(part) if e[0] == "note"]) == 1

    def test_no_notes_gives_no_statistics(self):
        assert _stats(_part([[note.Rest(quarterLength=4)]])) is None

    def test_a_window_keeps_the_notes_whose_onset_lies_in_it(self):
        part = _part([[_note("C5", 4, "a")], [_note("D5", 2, "b"), _note("E5", 2)]])
        events = vocal_events(part, start=4, end=8)
        assert [e[1] for e in events] == [2, 2]


class TestTessitura:
    def test_weighted_quantiles(self):
        # three crotchets of C5 against one minim of G5: half the time on C5
        assert weighted_quantile([72, 72, 72, 79], [1, 1, 1, 2], 0.5) == 72
        assert weighted_quantile([72, 72, 72, 79], [1, 1, 1, 2], 0.75) == 79

    def test_chords_share_their_duration_and_grace_notes_weigh_nothing(self):
        part = _part([[chord.Chord(["C5", "E5"], quarterLength=2), _note("G5", 2), _note("A5", 1).getGrace()]])
        pitches, durations = tessitura_pitches(part)
        assert pitches == [72, 76, 79]
        assert durations == [1, 1, 2]


def _musicxml(tmp_path, measures_xml):
    body = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(measures_xml))
    text = textwrap.dedent(f"""\
        <?xml version="1.0" encoding="UTF-8"?>
        <score-partwise version="3.1"><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list>
        <part id="P1">{body}</part></score-partwise>""")
    path = tmp_path / "score.xml"
    path.write_text(text)
    return str(path)


FORWARD = '<barline location="left"><repeat direction="forward"/></barline>'
BACKWARD = '<barline location="right"><repeat direction="backward"/></barline>'


def _volta(number, kind):
    location = "left" if kind == "start" else "right"
    return f'<barline location="{location}"><ending number="{number}" type="{kind}"/></barline>'


class TestMusicXMLPerformanceOrder:
    def test_no_repeats(self, tmp_path):
        assert musicxml_performance_order(_musicxml(tmp_path, ["", "", ""])) == [1, 2, 3]

    def test_a_repeated_section(self, tmp_path):
        path = _musicxml(tmp_path, ["", FORWARD, BACKWARD, ""])
        assert musicxml_performance_order(path) == [1, 2, 3, 2, 3, 4]

    def test_a_repeat_without_a_forward_sign_goes_back_to_the_start(self, tmp_path):
        assert musicxml_performance_order(_musicxml(tmp_path, ["", BACKWARD, ""])) == [1, 2, 1, 2, 3]

    def test_voltas(self, tmp_path):
        path = _musicxml(tmp_path, [
            FORWARD, "", _volta(1, "start") + BACKWARD.replace("right", "right") + _volta(1, "stop"),
            _volta(2, "start") + _volta(2, "discontinue"), "",
        ])
        assert musicxml_performance_order(path) == [1, 2, 3, 1, 2, 4, 5]

    def test_da_capo_al_fine(self, tmp_path):
        fine = '<direction><direction-type><words>Fine</words></direction-type><sound fine="yes"/></direction>'
        dc = '<direction><direction-type><words>D.C.</words></direction-type><sound dacapo="yes"/></direction>'
        path = _musicxml(tmp_path, ["", fine, "", dc])
        assert musicxml_performance_order(path) == [1, 2, 3, 4, 1, 2]

    def test_da_capo_does_not_take_the_repeats_again(self, tmp_path):
        fine = '<direction><direction-type><words>Fine</words></direction-type></direction>'
        dc = '<direction><direction-type><words>Da capo</words></direction-type></direction>'
        path = _musicxml(tmp_path, ["", BACKWARD + fine, "", dc])
        assert musicxml_performance_order(path) == [1, 2, 1, 2, 3, 4, 1, 2]

    def test_dal_segno(self, tmp_path):
        segno = '<direction><direction-type><segno/></direction-type><sound segno="s1"/></direction>'
        fine = '<direction><direction-type><words>Fine</words></direction-type></direction>'
        ds = '<direction><direction-type><words>D.S.</words></direction-type><sound dalsegno="s1"/></direction>'
        path = _musicxml(tmp_path, ["", segno, fine, "", ds])
        assert musicxml_performance_order(path) == [1, 2, 3, 4, 5, 2, 3]


class TestAlignMeasures:
    def test_an_upbeat_written_differently_is_matched(self):
        assert align_measures([1, 4, 4, 4], [2, 4, 4, 4]) == {1: 1, 2: 2, 3: 3, 4: 4}

    def test_an_extra_measure_is_skipped(self):
        # measures described by (length, notes), as in the extraction
        mapping = align_measures([(4, 5), (3, 2), (4, 8), (4, 6)], [(4, 5), (4, 8), (4, 6)])
        assert mapping == {1: 1, 3: 2, 4: 3}
