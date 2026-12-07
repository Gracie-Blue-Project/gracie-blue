import gracie_blue


def test_package_imports() -> None:
    assert gracie_blue is not None


def test_seam_allowance_example() -> None:
    finished_square = 4.0
    seam_allowance = 0.25
    cut_size = finished_square + (2 * seam_allowance)
    assert cut_size == 4.5
