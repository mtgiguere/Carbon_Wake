"""Behavioral contract for the disturbed-carbon model (pure core).

The model is Sala 2021's swept-volume chain instantiated per cell:
fishing hours x towing speed x gear width -> swept area; x penetration depth
-> disturbed volume; x OC density -> disturbed carbon mass. Every parameter
travels in a GearProfile that carries its provenance, and the mass inherits
the carbon density's uncertainty — never a bare number (see
docs/SCIENCE_BASIS.md "The disturbed-carbon model" and ADR-0012).

Written test-first per TDD_CONTRACT.md.
"""

import math

import pytest

from carbon_atlas.disturbance import (
    DEFAULT_GEAR_PROFILES,
    DisturbedCarbon,
    GearProfile,
    gear_profiles_for_year,
    swept_area_m2,
)


def _profile(
    *, width_m: float = 63.0, speed_knots: float = 3.0, depth_m: float = 0.0244
) -> GearProfile:
    return GearProfile(
        key="fixture",
        gear_width_m=width_m,
        towing_speed_knots=speed_knots,
        penetration_depth_m=depth_m,
        provenance="test fixture — not a real published parameter set",
    )


def test_one_hour_at_one_knot_with_one_km_of_gear_sweeps_exactly_one_nautical_mile_strip():
    """The load-bearing unit conversion: a knot is exactly 1852 m/h by
    definition, so 1 h x 1 kn x 1000 m of gear = 1,852,000 m^2. A wrong
    knots-to-meters factor would silently scale every estimate on the map."""
    area = swept_area_m2(fishing_hours=1.0, profile=_profile(width_m=1000.0, speed_knots=1.0))

    assert math.isclose(area, 1_852_000.0, rel_tol=1e-12)


def test_swept_area_for_a_realistic_trawl_hour():
    """3.1 knots with a 63 m door spread for one hour: 3.1 x 1852 x 63 m^2 —
    the arithmetic pinned once with explicit numbers, not re-derived."""
    area = swept_area_m2(fishing_hours=1.0, profile=_profile(width_m=63.0, speed_knots=3.1))

    assert math.isclose(area, 3.1 * 1852.0 * 63.0, rel_tol=1e-12)


@pytest.mark.parametrize("hours", [-0.1, float("nan"), float("inf")])
def test_invalid_fishing_hours_are_rejected(hours):
    """Negative, NaN, or infinite hours are corrupt input — raise, never
    absorb into a mass that reaches a CO2 figure."""
    with pytest.raises(ValueError):
        swept_area_m2(fishing_hours=hours, profile=_profile())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width_m": 0.0},
        {"width_m": -1.0},
        {"width_m": float("nan")},
        {"speed_knots": 0.0},
        {"speed_knots": -2.0},
        {"depth_m": 0.0},
        {"depth_m": 1.5},
        {"depth_m": float("inf")},
    ],
    ids=str,
)
def test_physically_impossible_gear_profiles_cannot_be_constructed(kwargs):
    """A gear that is 0 m wide, tows at 0 knots, doesn't touch the seabed, or
    penetrates deeper than a metre (an order of magnitude past hydraulic
    dredges) is a parameter error, not a gear. Reject at construction."""
    with pytest.raises(ValueError):
        _profile(**kwargs)


@pytest.mark.parametrize(
    ("mean_kg", "uncertainty_kg"),
    [(-0.1, 1.0), (1.0, -0.1), (float("nan"), 1.0), (1.0, float("inf"))],
)
def test_a_corrupt_disturbed_mass_cannot_be_constructed(mean_kg, uncertainty_kg):
    """Same discipline as CarbonDensity, one derivation later: a negative or
    non-finite mass (or uncertainty) is impossible to build, so nothing
    downstream ever has to check."""
    with pytest.raises(ValueError):
        DisturbedCarbon(mean_kg=mean_kg, uncertainty_kg=uncertainty_kg)


# --- The default profiles (ADR-0012) ------------------------------------------
# One profile per included GFW gear class (the ADR-0009 seam), every number
# citable: penetration depths quoted from Hiddink 2017 via Sala/Atwood; widths
# computed with Sala's own Eigaard relationships, effort-weighted over GFW's
# 2012 vessel table; speeds the midpoints of Sala's per-gear plausibility
# filters. Exact figures and computation: ADR-0012 / SCIENCE_BASIS.md.


def test_there_is_a_default_profile_for_each_included_gear_class():
    """The profile keys are exactly the ADR-0009 inclusion set — a gear the
    effort layer includes but the model cannot price would be a silent hole."""
    assert set(DEFAULT_GEAR_PROFILES) == {"trawlers", "dredge_fishing"}


def test_the_trawlers_profile_pins_the_derived_parameters():
    """Otter-trawl treatment (Sala's own default for unclassified vessels):
    Hiddink's 2.44 cm penetration, 3.0 kn (midpoint of Sala's 2-4 kn otter
    filter), and the 77.28 m effort-weighted width computed from GFW's 2012
    vessel table with Sala's W = 10.6608 x KW^0.2921."""
    profile = DEFAULT_GEAR_PROFILES["trawlers"]

    assert profile.penetration_depth_m == 0.0244
    assert profile.towing_speed_knots == 3.0
    assert math.isclose(profile.gear_width_m, 77.28, rel_tol=1e-9)


def test_the_dredge_profile_pins_the_derived_parameters():
    """Towed-dredge treatment: Hiddink's 5.47 cm penetration, 2.25 kn
    (midpoint of Sala's 2-2.5 kn dredge filter), and the 26.02 m
    effort-weighted width from Sala's W = 0.3142 x LOA^1.2454."""
    profile = DEFAULT_GEAR_PROFILES["dredge_fishing"]

    assert profile.penetration_depth_m == 0.0547
    assert profile.towing_speed_knots == 2.25
    assert math.isclose(profile.gear_width_m, 26.02, rel_tol=1e-9)


def test_every_default_profile_carries_its_provenance():
    """A parameter without its source is not usable science: each profile
    names its sources, and the trawlers profile discloses the midwater
    caveat (ADR-0009) — the honest label follows the number everywhere."""
    for profile in DEFAULT_GEAR_PROFILES.values():
        provenance = profile.provenance.lower()
        assert "sala" in provenance
        assert "eigaard" in provenance
        assert "hiddink" in provenance
    assert "midwater" in DEFAULT_GEAR_PROFILES["trawlers"].provenance.lower()


# --- Year-resolved profiles (ADR-0012 consequence c, executed) ---------------
# Gear widths are effort-weighted means over GFW's vessel table FOR THAT YEAR:
# 2012's 77.28 m is itself a coverage artifact (only 5,654 classified trawlers,
# skewed large); by 2024 the fleet table holds 39,419 and the width settles
# near 63.5 m. Pricing a run with another year's widths is therefore a real
# error, not a rounding choice.


def test_each_year_resolves_to_its_own_profiles():
    """2012 and 2024 carry their own computed widths; constants (speeds,
    penetration depths) stay year-invariant; provenance names the year and
    its vessel count so the figure stays auditable."""
    p2012 = gear_profiles_for_year(2012)
    p2024 = gear_profiles_for_year(2024)

    assert math.isclose(p2012["trawlers"].gear_width_m, 77.28, rel_tol=1e-9)
    assert math.isclose(p2024["trawlers"].gear_width_m, 63.55, rel_tol=1e-9)
    assert math.isclose(p2024["dredge_fishing"].gear_width_m, 13.39, rel_tol=1e-9)
    for profiles in (p2012, p2024):
        assert profiles["trawlers"].towing_speed_knots == 3.0
        assert profiles["trawlers"].penetration_depth_m == 0.0244
        assert profiles["dredge_fishing"].penetration_depth_m == 0.0547
    assert "2024" in p2024["trawlers"].provenance
    assert "39,419" in p2024["trawlers"].provenance


def test_every_gfw_data_year_has_profiles():
    """The GFW v3 product spans 2012-2024; each year resolves, and each
    year's provenance names that year."""
    for year in range(2012, 2025):
        profiles = gear_profiles_for_year(year)
        assert set(profiles) == {"trawlers", "dredge_fishing"}
        assert str(year) in profiles["trawlers"].provenance


def test_a_year_outside_the_data_fails_loudly():
    """No silent fallback to some other year's fleet: an uncovered year
    raises, naming itself and the covered span."""
    with pytest.raises(KeyError, match=r"no gear profiles for year 2011.*2012-2024"):
        gear_profiles_for_year(2011)
    with pytest.raises(KeyError, match=r"no gear profiles for year 2025.*2012-2024"):
        gear_profiles_for_year(2025)


def test_the_penetration_ceiling_is_inclusive_at_exactly_one_metre():
    """Mutation audit 2026-09-10: `>` vs `>=` at the 1 m ceiling was untested.
    The ceiling exists to catch centimetres typed as metres; exactly 1.0 m is
    implausible but not a unit error, so it is accepted, and the first value
    past it is refused naming the likely mistake."""
    assert _profile(depth_m=1.0).penetration_depth_m == 1.0
    with pytest.raises(ValueError, match="centimeters"):
        _profile(depth_m=1.0 + 1e-9)
