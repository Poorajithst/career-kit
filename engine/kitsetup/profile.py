"""The profile sections: `contact` (identity keys), `links` (link keys) and `forms` (standard answers, custom
answers, approval, and the outbound setting). All three edit profile.yaml; each checks the whole staged profile
with autofill.validate_profile and stages it only when it passes."""
from __future__ import annotations

import re

import autofill
from kitsetup.state import Staged

_KEYED = re.compile(r"^[A-Za-z]\w*(\[\d+\])?(\.\w+)*:")  # a message that starts with the key it is about
PROFILE = "profile.yaml"
SETTINGS = "settings.yaml"
OUTBOUND = ("ask", "resume_only")
LINK_KEYS = ("linkedin", "portfolio", "github", "scholar", "orcid", "licenseLookup")
CONTACT_KEYS = tuple(k for k in autofill.PROFILE_KEYS
                     if k not in autofill.IDENTITY_EXCLUDED and k not in LINK_KEYS and k != "medium")
FORMS_KEYS = ("standard", "custom", "approved", "outbound")


def _unknown_keys(section: dict, allowed: tuple, name: str, problems: list[str]) -> bool:
    bad = [k for k in section if k not in allowed]
    for key in bad:
        why = f"{autofill.EEO_MESSAGE}" if autofill._is_eeo_key(key) else f"unknown key; known: {', '.join(allowed)}"
        problems.append(f"{name}.{key}: {why}")
    return not bad


def _stage_profile(name: str, profile: dict, st: Staged, problems: list[str]) -> bool:
    """Check the whole profile; stage it when valid, else report the problem under `name`."""
    try:
        autofill.validate_profile(profile)
    except autofill.ValidationError as e:
        problems.append(f"{name}.{e}" if _KEYED.match(str(e)) else f"{name}: {e}")
        return False
    st.write_yaml(PROFILE, profile)
    return True


def _merge(profile: dict, keys: dict) -> dict:
    """A new profile with the given keys set; a None value removes the key."""
    out = dict(profile)
    for key, value in keys.items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = value
    return out


def _existing(name: str, st: Staged, problems: list[str]) -> dict | None:
    profile = st.read_yaml(PROFILE)
    if not profile:
        problems.append(f"{name}: write the contact section first")
        return None
    return profile


def stage_contact(section: dict, st: Staged, problems: list[str]) -> None:
    if not isinstance(section, dict):
        problems.append(f"contact: expected a mapping, got {type(section).__name__}")
        return
    if not _unknown_keys(section, CONTACT_KEYS, "contact", problems):
        return
    profile = st.read_yaml(PROFILE) or {"version": 1, "approved": False}
    _stage_profile("contact", _merge(profile, section), st, problems)


def stage_links(section: dict, st: Staged, problems: list[str]) -> None:
    if not isinstance(section, dict):
        problems.append(f"links: expected a mapping, got {type(section).__name__}")
        return
    profile = _existing("links", st, problems)
    if profile is None or not _unknown_keys(section, LINK_KEYS, "links", problems):
        return
    _stage_profile("links", _merge(profile, section), st, problems)


def stage_forms(section: dict, st: Staged, problems: list[str]) -> None:
    if not isinstance(section, dict):
        problems.append(f"forms: expected a mapping, got {type(section).__name__}")
        return
    profile = _existing("forms", st, problems)
    ok = profile is not None and _unknown_keys(section, FORMS_KEYS, "forms", problems)
    keys: dict = {}
    for key, check in (("standard", autofill.validate_standard), ("custom", autofill.validate_custom)):
        if key in section:
            try:
                keys[key] = check(section[key])
            except autofill.ValidationError as e:
                problems.append(f"forms.{e}" if str(e).startswith(key) else f"forms.{key}: {e}")
                ok = False
    if "approved" in section:
        if isinstance(section["approved"], bool):
            keys["approved"] = section["approved"]
        else:
            problems.append("forms.approved: expected true or false")
            ok = False
    # Left out: keep the choice already in settings.yaml; `ask` only when there is none yet.
    outbound = section["outbound"] if "outbound" in section else st.read_yaml(SETTINGS).get("outbound", "ask")
    if outbound not in OUTBOUND:
        problems.append(f"forms.outbound: must be one of: {', '.join(OUTBOUND)}")
        ok = False
    if ok and _stage_profile("forms", _merge(profile, keys), st, problems):
        st.update_yaml(SETTINGS, {"outbound": outbound})
