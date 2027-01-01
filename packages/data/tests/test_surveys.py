from tarn_data.elevation.surveys import IN_FEET, UNUSABLE, is_usable, meters_per_unit


def test_corrects_surveys_by_item() -> None:
    assert meters_per_unit("MO_BooneCo_2009-dtm_native-2m-0-1") == 0.3048
    assert meters_per_unit("UT_StatewideSouth_2_2020-dtm_native-2m-0-7") == 1
    assert meters_per_unit("NASADEM_HGT_n39w106") == 1
    assert not is_usable("TX_Galveston_2006-dtm_native-2m-0-1")
    assert is_usable("MO_BooneCo_2009-dtm_native-2m-0-1")
    assert not IN_FEET & UNUSABLE
