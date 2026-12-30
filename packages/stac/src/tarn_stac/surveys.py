"""Mistakes in Planetary Computer's lidar terrain, survey by survey.

All of its files claim to be in meters, and some aren't. These lists come from comparing the average
height of the 94,216 files with ``3dep-seamless``, and then every file of the surveys that stood
out, pixel by pixel. The collection ends in 2020, so the lists shouldn't need updates.
"""

METERS_PER_FOOT = 0.3048

IN_FEET = frozenset(
    {
        "FL_CharlotteCounty_2007",
        "FL_EscambiaCo_2006",
        "FL_HillsboroughCo_2007",
        "FL_IndianRiver_2007",
        "FL_LeeCounty_2007",
        "FL_ManateeCo_2007",
        "FL_OkaloosaCo_2008",
        "FL_PascoCo_2007",
        "FL_PinellasCo_2007",
        "FL_Sarasota_2007",
        "FL_StJohnsCo_2008",
        "FL_SuwanneeRiver_North_2011",
        "FL_SuwanneeRiver_West_2011",
        "FL_WaltonCo_2006",
        "IL_Peoria_2008",
        "MO_BooneCo_2009",
        "NJ_SalemCo_2009",
        "USGS_LPC_CA_Sonoma_A2_2013_LAS_2017",
        "USGS_LPC_CA_Sonoma_A3_2013_LAS_2017",
        "USGS_LPC_CA_Sonoma_A4_2013_LAS_2017",
        "USGS_LPC_FL_Suwannee_NCentral_2014_LAS_2016",
        "USGS_LPC_IL_FordIroquoisLivingston_L1_2014_LAS_2017",
        "USGS_LPC_IL_LaSalle_B1_2017_LAS_2019",
        "USGS_LPC_IN_Hendricks_2011_LAS_2016",
        "USGS_LPC_IN_JohnsonCo_2011_LAS_2016",
        "USGS_LPC_IN_MarionCo_2011_LAS_2016",
        "USGS_LPC_IN_Monroe_2011_LAS_2016",
        "USGS_LPC_IN_Morgan_2011_LAS_2016",
        "USGS_LPC_MT_BitterrootNF_2010_LAS_2016",
        "USGS_LPC_OR_OLC_Wallowa_2015_LAS_2017",
        "USGS_LPC_SC_6County_Abbeville_2012_LAS_2017",
        "USGS_LPC_SC_6County_Aiken_2012_LAS_2017",
        "USGS_LPC_SC_6County_Barnwell_2012_LAS_2017",
        "USGS_LPC_SC_6County_Calhoun_2012_LAS_2017",
        "USGS_LPC_SC_6County_Edgefield_2012_LAS_2017",
        "USGS_LPC_SC_6County_McCormick_2012_LAS_2017",
    }
)

UNUSABLE = frozenset(
    {
        # Catalogued far from where they are.
        "CA_AlamedaCo_2006",
        "IL_BooneCo_2007",
        "USGS_LPC_IN_Marion_2011_LAS_2016",
        # About 27 m too high.
        "TX_Brazoria_2006",
        "TX_Chambers_2006",
        "TX_Galveston_2006",
        "TX_Jefferson_2006",
        # Units that change from file to file, or within one.
        "FL_CollierCo_2007",
        "USGS_LPC_KY_KYAPED_Area2_2012_LAS_2017",
        "USGS_LPC_MI_Baraga_2015_LAS_2018",
        # Converted to meters twice.
        "USGS_LPC_CA_Montecito_2018_LAS_2018",
    }
)


def survey_of(item_id: str) -> str:
    return item_id.partition("-dtm_native-")[0]


def meters_per_unit(item_id: str) -> float:
    """Return what to multiply an item's elevations by."""
    return METERS_PER_FOOT if survey_of(item_id) in IN_FEET else 1.0


def is_usable(item_id: str) -> bool:
    return survey_of(item_id) not in UNUSABLE
