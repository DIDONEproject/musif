MELISMA_MAX = "MelismaMax"
FAST_RUN_MAX = "FastRunMax"
FERMATAS = "Fermatas"
PHRASE_P90 = "PhraseP90"
HELD_NOTE_MAX = "HeldNoteMax"

VOCAL_FEATURES = [MELISMA_MAX, FAST_RUN_MAX, FERMATAS, PHRASE_P90, HELD_NOTE_MAX]

# A fast run is made of notes of a semiquaver or shorter (in quarter notes)
FAST_NOTE_QL = 0.25
# Percentile of the phrase lengths reported by PhraseP90
PHRASE_QUANTILE = 0.9
