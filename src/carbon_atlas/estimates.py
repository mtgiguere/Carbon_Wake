"""CO2 estimates with uncertainty — the last pure link in the chain.

A region's DisturbedCarbon meets the preset catalog and becomes per-preset
CO2 quantities and an attributed range. All arithmetic flows through the
reactivity core's own functions: the mean and the uncertainty take the SAME
path (both are masses scaled by the same preset multiplier), so the pair can
never diverge, and there is exactly one place the disputed arithmetic lives.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from carbon_atlas.disturbance import (
    DisturbedCarbon,
    GearProfile,
    bounded_disturbed_carbon_kg,
    combine_disturbed,
)
from carbon_atlas.overlap import TrawledCell
from carbon_atlas.reactivity.presets import ReactivityPreset, estimate_co2, estimate_range

#: The model caveats that must travel with every served estimate — the
#: honest-labeling rule applied to the number itself. Full provenance:
#: SCIENCE_BASIS.md "The disturbed-carbon model" and ADR-0012.
ESTIMATE_CAVEATS: tuple[str, ...] = (
    "Covers effort on MAPPED seafloor carbon only; effort on unmapped seafloor "
    "is excluded from the estimate and reported in effort_coverage.",
    "Aqueous first-year CO2 basis: preset fractions are first-year "
    "remineralization efficiencies of disturbed carbon (resettlement included); "
    "atmospheric figures exist only where the cited source quantified outgassing.",
    "Uncertainty reflects the carbon layer's per-pixel uncertainty only; gear "
    "width, towing speed, and penetration depth carry real spread that is NOT "
    "quantified here.",
    "Gear widths are fleet-averages (effort-weighted, from GFW's vessel table), "
    "not per-vessel; the GFW 'trawlers' class includes midwater trawlers "
    "(ADR-0009), so swept bottom area is overstated where midwater effort is "
    "common.",
    "Within-year saturation is modeled (ADR-0014): per cell and gear, the "
    "disturbed footprint is 1 - exp(-SAR) — the trawling-footprint "
    "literature's estimator under random (Poisson) tow placement (Amoroso et "
    "al. 2018). Random placement overstates freshly swept area versus real "
    "aggregated trawling, so the bound is conservative-high; year-to-year "
    "depletion and recovery remain unmodeled.",
)


@dataclass(frozen=True)
class CO2Quantity:
    """A CO2 mass (kg): mean + uncertainty, inseparable — same discipline as
    every quantity in this codebase."""

    mean_kg: float
    uncertainty_kg: float

    def __post_init__(self) -> None:
        for name, value in (("mean_kg", self.mean_kg), ("uncertainty_kg", self.uncertainty_kg)):
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"{name} must be finite and non-negative; got {value!r}")


@dataclass(frozen=True)
class PresetCO2:
    """One preset's CO2 for a disturbed-carbon quantity, on both bases.

    ``atmospheric`` is None when the preset does not quantify outgassing —
    the gap is reported with the uncertainty machinery intact, never filled.
    """

    preset: ReactivityPreset
    aqueous: CO2Quantity
    atmospheric: CO2Quantity | None


@dataclass(frozen=True)
class RegionEstimate:
    """A region's full estimate: the disturbed carbon it is built from, one
    entry per preset (catalog order), and the attributed range ends."""

    disturbed: DisturbedCarbon
    per_preset: tuple[PresetCO2, ...]
    low: PresetCO2
    high: PresetCO2


def disturbed_from_cells(
    trawled: Iterable[TrawledCell], profiles: Mapping[str, GearProfile]
) -> DisturbedCarbon:
    """A region's disturbed carbon: the BOUNDED model (ADR-0014) applied per
    cell per gear — each gear priced by its own profile against the cell's
    true area — combined linearly (the correlated convention).

    A gear the profile set cannot price raises, naming the gear: silently
    skipping it would drop real effort from the estimate.
    """
    return combine_disturbed(
        bounded_disturbed_carbon_kg(
            fishing_hours=hours,
            profile=profiles[gear],
            density=cell.carbon,
            cell_area_m2=cell.cell.area_m2,
        )
        for cell in trawled
        for gear, hours in cell.fishing_hours_by_gear.items()
    )


def _preset_co2(disturbed: DisturbedCarbon, preset: ReactivityPreset) -> PresetCO2:
    """One preset's CO2: mean and uncertainty take the same path through the core."""
    mean = estimate_co2(disturbed.mean_kg, preset)
    uncertainty = estimate_co2(disturbed.uncertainty_kg, preset)
    return PresetCO2(
        preset=preset,
        aqueous=CO2Quantity(mean_kg=mean.aqueous, uncertainty_kg=uncertainty.aqueous),
        atmospheric=(
            None
            if mean.atmospheric is None
            else CO2Quantity(mean_kg=mean.atmospheric, uncertainty_kg=uncertainty.atmospheric)
        ),
    )


def estimate_region_co2(
    disturbed: DisturbedCarbon, presets: Sequence[ReactivityPreset]
) -> RegionEstimate:
    """The per-preset CO2 quantities and attributed range for ``disturbed``.

    The range ends are chosen by the reactivity core's own ``estimate_range``
    (one source of range semantics), then carried here with their
    uncertainties attached. Raises for an empty preset sequence — a range
    over nothing has no meaning.
    """
    per_preset = tuple(_preset_co2(disturbed, preset) for preset in presets)
    attributed = estimate_range(disturbed.mean_kg, presets)
    by_key = {entry.preset.key: entry for entry in per_preset}
    return RegionEstimate(
        disturbed=disturbed,
        per_preset=per_preset,
        low=by_key[attributed.low_preset.key],
        high=by_key[attributed.high_preset.key],
    )


#: The caveats of an AREA estimate; ``{cells_mapped}`` stands for the box's own
#: count. A template, so the static site can fill it in without rewording it.
AREA_CAVEAT_TEMPLATES: tuple[str, ...] = (
    *ESTIMATE_CAVEATS,
    "An area estimate is NOT what a closure would save: a hypothetical closure "
    "DISPLACES effort to other grounds rather than deleting it, and the carbon "
    "consequences of displacement are not modeled here.",
    "This box rests on {cells_mapped} mapped cells. Few cells mean wide relative "
    "uncertainty: the per-pixel carbon uncertainty does not average out, and "
    "a single busy cell can dominate the figure.",
)


def area_estimate_caveats(*, cells_mapped: int) -> tuple[str, ...]:
    """The model caveats plus the two an AREA estimate (a visitor's own box,
    IDEAS.md #1) needs on top: closures displace effort rather than deleting
    it, and a box resting on few cells has wide relative uncertainty — the
    cell count is stated so the reader can judge."""
    if cells_mapped < 0:
        raise ValueError(f"cells_mapped must be non-negative; got {cells_mapped!r}")
    return tuple(
        caveat.replace("{cells_mapped}", str(cells_mapped)) for caveat in AREA_CAVEAT_TEMPLATES
    )
