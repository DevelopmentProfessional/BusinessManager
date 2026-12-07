from file_storage import resolve_upload_path


def test_resolve_upload_path_finds_legacy_upload_by_basename(tmp_path):
    legacy_file = tmp_path / "legacy-image.png"
    legacy_file.write_bytes(b"image")

    assert resolve_upload_path("old/uploads/legacy-image.png", str(tmp_path)) == str(legacy_file)


def test_resolve_upload_path_preserves_missing_path(tmp_path):
    legacy_path = str(tmp_path / "old" / "missing-image.png")
    upload_dir = str(tmp_path / "uploads")

    assert resolve_upload_path(legacy_path, upload_dir) == legacy_path


def test_resolve_upload_path_keeps_existing_absolute_path(tmp_path):
    absolute_file = tmp_path / "image.png"
    absolute_file.write_bytes(b"image")

    assert resolve_upload_path(str(absolute_file), str(tmp_path)) == str(absolute_file)
