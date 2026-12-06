import pytest

from remote.commands import parse
from remote.services import SERVICES_BY_ID, match_installed, resolve_app


@pytest.mark.parametrize("text, expected", [
    ("open netflix", [{"type": "launch", "service": "netflix"}]),
    ("Netflix", [{"type": "launch", "service": "netflix"}]),
    ("Hey Apple TV, put on TSN please", [{"type": "launch", "service": "tsn"}]),
    ("open Disney+", [{"type": "launch", "service": "disney"}]),
    ("launch amazon prime", [{"type": "launch", "service": "prime"}]),
    ("open bell fibe", [{"type": "launch", "service": "fibe"}]),
    ("go to the apple tv app", [{"type": "launch", "service": "appletv"}]),
    ("open youtube", [{"type": "launch", "app": "youtube"}]),
    ("pause", [{"type": "key", "key": "pause", "times": 1}]),
    ("resume", [{"type": "key", "key": "play", "times": 1}]),
    ("go back", [{"type": "key", "key": "menu", "times": 1}]),
    ("home", [{"type": "key", "key": "home", "times": 1}]),
    ("next episode", [{"type": "key", "key": "next", "times": 1}]),
    ("down 3", [{"type": "key", "key": "down", "times": 3}]),
    ("move right twice", [{"type": "key", "key": "right", "times": 2}]),
    ("go back 10 seconds", [{"type": "skip", "seconds": -10}]),
    ("rewind 2 minutes", [{"type": "skip", "seconds": -120}]),
    ("skip ahead 30 seconds", [{"type": "skip", "seconds": 30}]),
    ("fast forward", [{"type": "skip", "seconds": 30}]),
    ("start over", [{"type": "seek", "position": 0}]),
    ("volume up 3", [{"type": "volume", "direction": "up", "steps": 3}]),
    ("turn it down", [{"type": "volume", "direction": "down", "steps": 1}]),
    ("louder", [{"type": "volume", "direction": "up", "steps": 2}]),
    ("turn off the tv", [{"type": "power", "on": False}]),
    ("turn on", [{"type": "power", "on": True}]),
    ("what's playing", [{"type": "now_playing"}]),
    ("type hello", [{"type": "text", "text": "hello", "mode": "type"}]),
])
def test_single_commands(text, expected):
    assert parse(text) == expected


def test_search_keeps_and_in_titles():
    assert parse("search for tom and jerry on disney plus") == [
        {"type": "launch", "service": "disney"},
        {"type": "text", "text": "tom and jerry", "mode": "search"},
    ]


def test_chained_commands():
    assert parse("open prime video and search for reacher") == [
        {"type": "launch", "service": "prime"},
        {"type": "text", "text": "reacher", "mode": "search"},
    ]
    assert parse("go home then open netflix") == [
        {"type": "key", "key": "home", "times": 1},
        {"type": "launch", "service": "netflix"},
    ]


def test_play_title_on_service():
    assert parse("play bluey on disney+") == [
        {"type": "launch", "service": "disney"},
        {"type": "text", "text": "bluey", "mode": "search"},
    ]


def test_unknown_is_empty():
    assert parse("") == []
    assert parse("make me a sandwich") == []


APPS = [
    ("com.netflix.Netflix", "Netflix"),
    ("com.apple.TVWatchList", "TV"),
    ("ca.bellmedia.tsn", "TSN"),
    ("com.bell.fibe.tv", "Fibe TV"),
    ("com.google.ios.youtube", "YouTube"),
]


def test_resolve_by_bundle_and_name():
    assert resolve_app(SERVICES_BY_ID["netflix"], APPS) == "com.netflix.Netflix"
    assert resolve_app(SERVICES_BY_ID["appletv"], APPS) == "com.apple.TVWatchList"
    assert resolve_app(SERVICES_BY_ID["tsn"], APPS) == "ca.bellmedia.tsn"
    assert resolve_app(SERVICES_BY_ID["fibe"], APPS) == "com.bell.fibe.tv"


def test_resolve_falls_back_to_known_bundle_when_list_empty():
    assert resolve_app(SERVICES_BY_ID["disney"], []) == "com.disney.disneyplus"
    assert resolve_app(SERVICES_BY_ID["tsn"], []) is None


def test_match_installed():
    assert match_installed("youtube", APPS) == "com.google.ios.youtube"
    assert match_installed("you tube", APPS) == "com.google.ios.youtube"
    assert match_installed("spotify", APPS) is None
