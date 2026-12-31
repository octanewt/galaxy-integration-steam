from unittest.mock import PropertyMock

import pytest

from typing import NamedTuple

from steam_network.games_cache import GamesCache, License, App, LicensesCache
from steam_network.protocol.protobuf_client import SteamLicense


class ProtoResponse(NamedTuple):
    package_id: int


@pytest.fixture()
def cache_version():
    return "1.0.0"


@pytest.fixture
def cache(mocker, cache_version):
    mocker.patch("steam_network.games_cache.GamesCache.version", new_callable=PropertyMock, return_value=cache_version)
    return GamesCache()


def test_packages_import_clean(cache):
    cache._storing_map.licenses = [License(package_id=111, shared=True)]
    licenses = [SteamLicense(ProtoResponse(123), True),
                SteamLicense(ProtoResponse(321), False)]
    cache.reset_storing_map()
    cache.start_packages_import(licenses)
    exp_result = [License(package_id='123',shared=True), License(package_id='321', shared=False)]
    assert cache._storing_map.licenses == exp_result


def test_packages_import_additive(cache):
    cache._storing_map.licenses = [License(package_id='111', shared=True)]
    licenses = [SteamLicense(ProtoResponse(123), True),
                SteamLicense(ProtoResponse(321), False)]
    cache.start_packages_import(licenses)
    exp_result = [License(package_id='111', shared=True), License(package_id='123', shared=True), License(package_id='321', shared=False)]
    assert cache._storing_map.licenses == exp_result


def test_cache_load_incompat_ver(cache):
    cache_to_load = r"""{"licenses": "{\"licenses\": [{\"package_id\": \"39661\", \"shared\": false, \"apps\": [\"286000\"]}], \"apps\":{\"286000\": {\"appid\": \"286000\", \"title\": \"Tooth and Tail\", \"type\": \"game\"}}}"}"""
    cache.loads(cache_to_load)
    assert not cache._storing_map.licenses


def test_cache_load_ok(cache):
    cache_to_load = r"""{"licenses": "{\"licenses\": [{\"package_id\": \"39661\", \"shared\": false, \"app_ids\": [\"286000\"]}], \"apps\":{\"286000\": {\"appid\": \"286000\", \"title\": \"Tooth and Tail\", \"type\": \"game\", \"parent\": null}}}", "version": "%s"}""" % cache.version
    cache.loads(cache_to_load)

    exp_result_licenses = [License(package_id="39661", shared=False, app_ids={"286000"})]
    exp_result_apps = {"286000": App(appid="286000", title="Tooth and Tail", type="game", parent=None)}
    assert cache._storing_map.licenses == exp_result_licenses
    assert cache._storing_map.apps == exp_result_apps


def test_cache_dump(cache):
    cache_map = LicensesCache()
    cache_map.licenses = [License(package_id="39661", shared=False, app_ids={"286000"})]
    cache_map.apps = {"286000": App(appid="286000", title="Tooth and Tail", type="game", parent=None)}
    cache._storing_map = cache_map
    exp_result = r"""{"licenses": "{\"licenses\": [{\"package_id\": \"39661\", \"shared\": false, \"app_ids\": [\"286000\"]}], \"apps\": {\"286000\": {\"appid\": \"286000\", \"title\": \"Tooth and Tail\", \"type\": \"game\", \"parent\": null}}}", "version": "%s"}""" % cache.version
    assert cache.dump() == exp_result


def _import_game(cache, package_id="1", appid="10"):
    cache.update_license_apps(package_id, appid)
    cache.finish_package(package_id)
    cache.update_app_title(appid, "Game", "game", None)


def test_not_ready_before_import_starts(cache):
    cache.update_app_title("10", "Game", "game", None)
    assert not cache.ready


def test_not_ready_until_all_apps_are_resolved(cache):
    cache.start_packages_import([SteamLicense(ProtoResponse(1), False)])
    assert not cache.ready
    cache.update_license_apps("1", "10")
    cache.finish_package("1")
    assert not cache.ready
    cache.update_app_title("10", "Game", "game", None)
    assert cache.ready


def test_stays_ready_when_app_info_is_received_again(cache):
    """Launching an owned game makes the client request its app info once more"""
    cache.start_packages_import([SteamLicense(ProtoResponse(1), False)])
    _import_game(cache)
    cache.update_app_title("10", "Game", "game", None)
    assert cache.ready


def test_ready_when_app_belongs_to_many_packages(cache):
    cache.start_packages_import([SteamLicense(ProtoResponse(1), False), SteamLicense(ProtoResponse(2), False)])
    for package_id in ("1", "2"):
        cache.update_license_apps(package_id, "10")
        cache.finish_package(package_id)
    cache.update_app_title("10", "Game", "game", None)
    assert cache.ready


def test_ready_when_package_is_both_owned_and_shared(cache):
    """Steam sends one response for a package, even if there are two licenses for it"""
    cache.start_packages_import([SteamLicense(ProtoResponse(1), True), SteamLicense(ProtoResponse(1), False)])
    _import_game(cache)
    assert cache.ready


def test_known_licenses_are_not_added_again(cache):
    """Packages without any apps are requested again on every start"""
    licenses = [SteamLicense(ProtoResponse(1), True), SteamLicense(ProtoResponse(2), False)]
    cache.start_packages_import(licenses)
    restarted_cache = GamesCache()
    restarted_cache.loads(cache.dump())

    restarted_cache.start_packages_import(licenses)

    assert restarted_cache._storing_map.licenses == [License("1", True), License("2", False)]
    assert not restarted_cache.ready
    restarted_cache.finish_package("1")
    restarted_cache.finish_package("2")
    assert restarted_cache.ready


def test_owned_and_shared_licenses_of_a_package_are_both_kept(cache):
    cache.start_packages_import([SteamLicense(ProtoResponse(1), True), SteamLicense(ProtoResponse(1), False)])
    assert cache._storing_map.licenses == [License("1", True), License("1", False)]
