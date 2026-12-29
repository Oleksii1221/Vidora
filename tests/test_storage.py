from vidora.storage import Store


def test_settings_and_history_persist_without_duplicates(tmp_path):
    store = Store(tmp_path)
    store.settings["language"] = "en"
    store.settings["theme"] = "dark"
    store.settings["playlist_subfolder"] = False
    store.save_settings()
    store.add_file("first", "song.mp3", "audio")
    store.add_file("renamed", "song.mp3", "audio")
    restored = Store(tmp_path)
    assert restored.settings["language"] == "en"
    assert restored.settings["theme"] == "dark"
    assert restored.settings["playlist_subfolder"] is False
    assert len(restored.history) == 1
    assert restored.history[0]["title"] == "renamed"
    restored.clear_history()
    assert Store(tmp_path).history == []


def test_corrupt_settings_and_history_recover(tmp_path):
    (tmp_path / "settings.json").write_text("{broken")
    (tmp_path / "history.json").write_text('[null, {}, {"path": 42}]')
    store = Store(tmp_path)
    assert store.settings["language"] == "uk"
    assert store.history == []
