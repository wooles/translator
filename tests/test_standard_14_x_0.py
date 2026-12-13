# -*- coding: utf-8 -*-
"""
Regression tests for Standard 14.x-0 (0a -> 0b -> 0c -> 0d -> 0e).
100% Z1-pure (zero anime/character proper names, zero network calls).
"""

from types import SimpleNamespace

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
