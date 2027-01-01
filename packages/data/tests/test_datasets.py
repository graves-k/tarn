from tarn_data.elevation.datasets import DATASETS, DatasetId, get_dataset


def test_every_dataset_id_is_described() -> None:
    assert {get_dataset(dataset_id).id for dataset_id in DatasetId} == set(DatasetId)


def test_datasets_are_ordered_most_detailed_first() -> None:
    resolutions = [dataset.resolution_m for dataset in DATASETS]
    assert resolutions == sorted(resolutions)
