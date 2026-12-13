# -*- coding: utf-8 -*-
"""
Regression tests for Standard 14.x-0 (0a -> 0b -> 0c -> 0d -> 0e).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

_TOOLS_DIR = str(Path(__file__).resolve().parent.parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from audit_e1_gate import _PL_FORMAL_TV_RE, _PL_INFORMAL_TV_RE, evaluate_episode_e1
from translator import (
    _extract_tv_directive_from_desc,
    _resolve_tv_address_form,
)


def test_14x0a_playful_peer_titular_nickname_resolves_to_na_ty_while_formal_stays_pan_pani():
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Żartobliwa relacja uczennica-mistrz)")
        == "na ty (Mistrzu)"
    )
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Mistrzu' (Uczennica i mentor w sprawach sercowych)")
        == "na ty (Mistrzu)"
    )

    # Profile relationship tuple with relationship_type propagated through _resolve_tv_address_form
    ep_profile = SimpleNamespace(
        characters=[
            SimpleNamespace(
                speaker="StudentA",
                listener="MentorB",
                address_form="Mistrzu",
                relationship_type="Żartobliwa relacja uczennica-mistrz",
            )
        ]
    )
    assert _resolve_tv_address_form("StudentA", "MentorB", series_bible=None, episode_profile=ep_profile) == "na ty (Mistrzu)"

    # True formal titular / explicit pan/pani remain formal
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Kapitanie' (Podwładny i przełożony)")
        == "pan/pani (Kapitanie)"
    )
    assert (
        _extract_tv_directive_from_desc("Zwrot: 'Panie Janie' (Żartobliwa relacja)")
        == "pan/pani (Panie Janie)"
    )


def test_14x0b_informal_tv_regex_matches_extended_2p_verbs_and_excludes_false_positives():
    for positive in (
        "Dlaczego o to spytasz?",
        "Jeśli zniszczysz tę pieczęć, wszystko przepadnie.",
        "Co teraz uczynisz?",
        "Czy potrafisz to udowodnić?",
        "Czy mógłbyś otworzyć bramę?",
        "Natychmiast przestań!",
    ):
        assert _PL_INFORMAL_TV_RE.search(positive), f"Expected informal T-V match in: {positive}"

    for negative in (
        "To jest nasz dom.",
        "To wasz obowiązek.",
        "Wciśnij ten klawisz.",
        "Niech pan zapyta jutro.",
        "Proszę zaczekać tutaj.",
    ):
        assert not _PL_INFORMAL_TV_RE.search(negative), f"Unexpected informal T-V match in: {negative}"
    assert _PL_FORMAL_TV_RE.search("Niech pan zapyta jutro.")
    assert _PL_FORMAL_TV_RE.search("Proszę zaczekać tutaj.")
