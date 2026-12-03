def test_version() -> None:
    import riag

    assert riag.version != ""
    assert riag.storage_version > 0
    assert riag.version == riag.__version__
