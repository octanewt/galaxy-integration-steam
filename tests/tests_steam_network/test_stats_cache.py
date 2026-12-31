from steam_network.stats_cache import StatsCache


def test_ready_after_all_responses():
    cache = StatsCache()
    cache.start_game_stats_import(["1", "2"])
    cache.update_stats("1", [], [])
    assert cache.import_in_progress
    assert cache.games_to_import == {"2"}
    cache.update_stats("2", [], [])
    assert not cache.import_in_progress


def test_repeated_response_is_accepted():
    cache = StatsCache()
    cache.start_game_stats_import(["1", "2"])
    cache.update_stats("1", [], ["old"])
    cache.update_stats("1", [], ["new"])
    assert cache.get("1")["achievements"] == ["new"]
    assert cache.games_to_import == {"2"}


def test_new_import_replaces_an_unfinished_one():
    cache = StatsCache()
    cache.start_game_stats_import(["1"])
    cache.start_game_stats_import(["2"])
    cache.update_stats("2", [], [])
    assert not cache.import_in_progress
