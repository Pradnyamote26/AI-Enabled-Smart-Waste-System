"""
Configurable Waste Segregation & Municipal Disposal Guidance.
Follows standard municipal two/three-stream segregation rules (Wet, Dry Recyclable, Hazardous).
"""

CANONICAL_CATEGORIES = [
    "ORGANIC",
    "PLASTIC",
    "PAPER",
    "METAL",
    "GLASS",
    "HAZARDOUS",
    "UNKNOWN",
]

CATEGORY_ALIASES = {
    "ORGANIC": "ORGANIC",
    "ORGANIC WASTE": "ORGANIC",
    "WET": "ORGANIC",
    "WET WASTE": "ORGANIC",
    "FOOD": "ORGANIC",
    "COMPOST": "ORGANIC",
    "PLASTIC": "PLASTIC",
    "PLASTIC WASTE": "PLASTIC",
    "PAPER": "PAPER",
    "PAPER WASTE": "PAPER",
    "CARDBOARD": "PAPER",
    "METAL": "METAL",
    "METAL WASTE": "METAL",
    "ALUMINUM": "METAL",
    "TIN": "METAL",
    "GLASS": "GLASS",
    "GLASS WASTE": "GLASS",
    "HAZARDOUS": "HAZARDOUS",
    "HAZARDOUS WASTE": "HAZARDOUS",
    "E-WASTE": "HAZARDOUS",
    "EWASTE": "HAZARDOUS",
    "MEDICAL": "HAZARDOUS",
    "CHEMICAL": "HAZARDOUS",
    "BATTERY": "HAZARDOUS",
    "UNKNOWN": "UNKNOWN",
    "MIXED": "UNKNOWN",
    "UNKNOWN / MIXED": "UNKNOWN",
    "UNKNOWN / MIXED WASTE": "UNKNOWN",
    "GENERAL_MIXED": "UNKNOWN",
}

SEGREGATION_RULES = {
    "ORGANIC": {
        "category": "ORGANIC",
        "display_name": "Organic Waste",
        "recommended_bin": "Wet Waste (Green Bin)",
        "bin_color": "green",
        "disposal_method": "Composting / Biomethanation",
        "instructions": "Keep food scraps, vegetable peels, and garden waste separate from dry recyclables and plastic bags.",
        "dos": [
            "Drain excess liquids before placing in the green wet-waste bin.",
            "Remove plastic wrappers, foil, or rubber bands from food waste.",
        ],
        "donts": [
            "Do not mix with plastics, glass, or chemical cleaners.",
        ],
        "safety_warnings": [
            "Decomposes rapidly in warm weather; ensure bin lid stays closed to prevent odor and pests.",
        ],
        "requires_human_review": False,
    },
    "PLASTIC": {
        "category": "PLASTIC",
        "display_name": "Plastic Waste",
        "recommended_bin": "Dry Recyclable Waste (Blue Bin)",
        "bin_color": "blue",
        "disposal_method": "Plastic Recycling / Material Recovery Facility",
        "instructions": "Clean, empty, and dry recyclable plastic containers before disposal in the dry recyclable stream.",
        "dos": [
            "Rinse out food or beverage residue and flatten bottles to save bin space.",
            "Keep caps attached if accepted locally so small pieces are not lost during sorting.",
        ],
        "donts": [
            "Do not burn plastic waste or mix soiled food trays with clean recyclables.",
        ],
        "safety_warnings": [],
        "requires_human_review": False,
    },
    "PAPER": {
        "category": "PAPER",
        "display_name": "Paper Waste",
        "recommended_bin": "Dry Waste (Blue Bin)",
        "bin_color": "blue",
        "disposal_method": "Paper & Cardboard Recycling",
        "instructions": "Keep paper, newspapers, and flattened cardboard clean and dry so fibers remain recyclable.",
        "dos": [
            "Flatten cardboard boxes and bundle loose paper together.",
            "Keep dry and separate from wet organic waste.",
        ],
        "donts": [
            "Do not place oil-soaked food boxes or wet tissue in clean paper recycling.",
        ],
        "safety_warnings": [],
        "requires_human_review": False,
    },
    "METAL": {
        "category": "METAL",
        "display_name": "Metal Waste",
        "recommended_bin": "Dry Recyclable Waste (Blue Bin)",
        "bin_color": "blue",
        "disposal_method": "Metal Recycling",
        "instructions": "Separate metal cans, tins, and scrap metal objects from general household waste for recovery.",
        "dos": [
            "Empty and lightly rinse beverage or food cans before recycling.",
            "Keep aerosol or pressurized canisters completely empty before disposal.",
        ],
        "donts": [
            "Do not place paint cans with wet chemical residue or lithium batteries into regular metal recycling.",
        ],
        "safety_warnings": [
            "Watch for sharp tin edges or jagged scrap metal when handling.",
        ],
        "requires_human_review": False,
    },
    "GLASS": {
        "category": "GLASS",
        "display_name": "Glass Waste",
        "recommended_bin": "Dry Recyclable Waste (Blue Bin)",
        "bin_color": "blue",
        "disposal_method": "Glass Recycling",
        "instructions": "Handle glass items carefully; rinse intact bottles/jars and wrap broken glass safely before disposal.",
        "dos": [
            "Separate glass bottles and jars from wet garbage.",
            "Wrap broken shards in thick newspaper or cardboard and label clearly.",
        ],
        "donts": [
            "Do not leave loose broken glass in thin plastic bags where sanitation workers can be injured.",
        ],
        "safety_warnings": [
            "Sharp glass hazard: handle broken glass with gloves and protective wrapping.",
        ],
        "requires_human_review": False,
    },
    "HAZARDOUS": {
        "category": "HAZARDOUS",
        "display_name": "Hazardous Waste",
        "recommended_bin": "Separate Hazardous Waste Collection (Red / Special Drop-off)",
        "bin_color": "red",
        "disposal_method": "Authorized Hazardous Waste / E-Waste Protocol",
        "instructions": "Do not mix batteries, chemicals, paint, medical sharps, or e-waste with regular household or recyclable waste.",
        "dos": [
            "Keep items in sealed original containers when possible and store away from water or heat.",
            "Hand over only to authorized municipal hazardous waste collection crews or drop-off centers.",
        ],
        "donts": [
            "Never compact, crush, burn, or pour chemical/medical waste into drains or general bins.",
        ],
        "safety_warnings": [
            "Potential toxic, fire, biohazard, or chemical risk. Keep clear of children and animals.",
            "Automated visual AI cannot reliably verify chemical/hazardous composition; supervisor verification is required.",
        ],
        "requires_human_review": True,
    },
    "UNKNOWN": {
        "category": "UNKNOWN",
        "display_name": "Unknown / Mixed Waste",
        "recommended_bin": "Manual Verification / Mixed Sorting Station",
        "bin_color": "amber",
        "disposal_method": "Manual Verification & Multi-Stream Sorting",
        "instructions": "Image appears mixed, unclear, or contains multiple materials. Separate dry recyclables from wet waste where safely possible.",
        "dos": [
            "Remove clearly identifiable recyclable bottles, cans, or dry cardboard if safe to do so.",
            "Wait for municipal crew inspection if hazardous or unidentifiable materials may be present.",
        ],
        "donts": [
            "Do not force mixed or contaminated loads into clean recycling bins.",
        ],
        "safety_warnings": [
            "Manual supervisor verification recommended because automated vision confidence is low or multiple waste streams are mixed.",
        ],
        "requires_human_review": True,
    },
}


def normalize_waste_category(raw_category: str | None) -> str:
    if not raw_category:
        return "UNKNOWN"
    cleaned = str(raw_category).strip().upper()
    return CATEGORY_ALIASES.get(cleaned, "UNKNOWN")


def get_segregation_guidance(
    category: str | None,
    is_mixed: bool = False,
    extra_warnings: list[str] | None = None,
) -> dict:
    canonical = normalize_waste_category(category)
    base = dict(SEGREGATION_RULES.get(canonical, SEGREGATION_RULES["UNKNOWN"]))
    base["dos"] = list(base["dos"])
    base["donts"] = list(base["donts"])
    base["safety_warnings"] = list(base["safety_warnings"])

    if is_mixed and canonical != "UNKNOWN":
        base["safety_warnings"].append(
            "Multiple waste materials appear in frame; separate clean recyclables from wet or contaminated items where safe."
        )

    if extra_warnings:
        for w in extra_warnings:
            if w and w not in base["safety_warnings"]:
                base["safety_warnings"].append(w)

    return base
