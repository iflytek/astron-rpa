import json
from pathlib import Path

import pytest
from astronverse.actionlib.atomic import atomicMg
from astronverse.actionlib.locale import apply_locale, load_locale
from astronverse.baseline.error.error import BaseException
from astronverse.browser import WebSwitchType
from astronverse.browser import browser_software as browser_software_module
from astronverse.browser.browser import Browser
from astronverse.browser.browser_software import BrowserSoftware
from astronverse.browser.error import (
    INVALID_NEW_TAB_EXISTING_IDS,
    INVALID_NEW_TAB_OPENER,
    INVALID_NEW_TAB_TIMEOUT,
    NEW_TAB_TIMEOUT,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeBrowser(Browser):
    def __init__(self, tabs):
        super().__init__()
        self.tabs = tabs
        self.active_id = next(
            (tab["id"] for tab in tabs if isinstance(tab, dict) and tab.get("active")),
            None,
        )
        self.calls = []
        self.tab_responses = []

    def send_browser_extension(self, browser_type, key, data=None, data_path="", timeout=None):
        self.calls.append((key, data or {}))
        if key == "getAllTabs":
            if self.tab_responses:
                response = self.tab_responses.pop(0)
                if isinstance(response, Exception):
                    raise response
                return response
            return [dict(tab) for tab in self.tabs if isinstance(tab, dict)]
        if key == "getTabId":
            return self.active_id
        if key == "getUrl":
            return next(tab["url"] for tab in self.tabs if tab["id"] == self.active_id)
        if key == "switchTab":
            target_id = data.get("id")
            if target_id is None:
                target = next(
                    tab
                    for tab in self.tabs
                    if tab.get("url") == data.get("url") or tab.get("title") == data.get("title")
                )
                target_id = target["id"]
            for tab in self.tabs:
                tab["active"] = tab["id"] == target_id
            self.active_id = target_id
            return next(tab for tab in self.tabs if tab["id"] == target_id)
        if key == "closeTab":
            closing_id = self.active_id
            self.tabs = [tab for tab in self.tabs if tab["id"] != closing_id]
            if self.tabs:
                self.active_id = self.tabs[0]["id"]
                for tab in self.tabs:
                    tab["active"] = tab["id"] == self.active_id
            return True
        raise AssertionError(f"unexpected extension key: {key}")


def make_browser(tabs=None):
    if tabs is None:
        tabs = [
            {
                "id": 1,
                "title": "Opener",
                "url": "https://example.test/windows",
                "active": True,
                "windowId": 1,
            },
        ]
    return FakeBrowser(tabs)


def opener_tab(**overrides):
    tab = {
        "id": 1,
        "title": "Opener",
        "url": "https://example.test/windows",
        "active": True,
        "windowId": 1,
    }
    tab.update(overrides)
    return tab


def test_get_all_tabs_returns_id_title_url_and_active_state():
    browser = make_browser(
        [
            opener_tab(openerTabId=9),
            {"id": 2, "title": "New Window", "url": "https://example.test/new", "active": False},
            "ignored",
        ]
    )
    tabs = BrowserSoftware.get_all_tabs(browser)
    assert tabs == [
        {"id": 1, "title": "Opener", "url": "https://example.test/windows", "active": True},
        {"id": 2, "title": "New Window", "url": "https://example.test/new", "active": False},
    ]
    assert browser.calls == [("getAllTabs", {})]


def test_wait_new_tab_prefers_newest_tab_opened_by_opener():
    browser = make_browser(
        [
            opener_tab(active=False),
            {
                "id": 2,
                "title": "Older popup",
                "url": "https://example.test/old",
                "active": False,
                "openerTabId": 1,
                "windowId": 1,
            },
            {
                "id": 5,
                "title": "New Window",
                "url": "https://example.test/new",
                "active": True,
                "openerTabId": 1,
                "windowId": 1,
            },
        ]
    )
    assert BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=0) == 5


def test_wait_new_tab_excludes_existing_child_tab_when_new_tab_appears():
    browser = make_browser(
        [
            opener_tab(active=False),
            {
                "id": 2,
                "title": "Old child",
                "url": "https://example.test/old",
                "active": False,
                "openerTabId": 1,
                "windowId": 1,
            },
            {
                "id": 5,
                "title": "New Window",
                "url": "https://example.test/new",
                "active": True,
                "openerTabId": 1,
                "windowId": 1,
            },
        ]
    )
    assert BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=0, existing_tab_ids=[1, 2]) == 5


def test_wait_new_tab_falls_back_to_active_tab_in_opener_window():
    browser = make_browser(
        [
            opener_tab(active=False),
            {"id": 3, "title": "New Window", "url": "https://example.test/new", "active": True, "windowId": 1},
            {"id": 9, "title": "Other window", "url": "https://other.test/", "active": True, "windowId": 2},
        ]
    )
    assert BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=0) == 3


@pytest.mark.parametrize(
    ("tabs", "existing_tab_ids"),
    [
        # Popup blocked / nothing opened: opener remains active in its window;
        # another window also has its own active tab.
        (
            [
                opener_tab(),
                {"id": 9, "title": "Other window", "url": "https://other.test/", "active": True, "windowId": 2},
            ],
            None,
        ),
        # Opener became inactive, but only another window has an active tab.
        (
            [
                opener_tab(active=False),
                {"id": 9, "title": "Other window", "url": "https://other.test/", "active": True, "windowId": 2},
            ],
            None,
        ),
        # An old child tab opened earlier by the same opener still exists.
        (
            [
                opener_tab(),
                {
                    "id": 2,
                    "title": "Old child",
                    "url": "https://example.test/old",
                    "active": False,
                    "openerTabId": 1,
                    "windowId": 1,
                },
            ],
            [1, 2],
        ),
        # A pre-existing active tab in the same window must be excluded explicitly.
        (
            [
                opener_tab(active=False),
                {"id": 3, "title": "Old active", "url": "https://example.test/old", "active": True, "windowId": 1},
            ],
            [1, 3],
        ),
        # Opener tab is missing from the returned list; never guess another tab.
        (
            [{"id": 9, "title": "Other window", "url": "https://other.test/", "active": True, "windowId": 2}],
            None,
        ),
        # Boolean tab IDs are not valid tab IDs.
        (
            [
                opener_tab(active=False),
                {"id": True, "title": "Bad id", "url": "https://bad.test/", "active": True, "windowId": 1},
            ],
            None,
        ),
    ],
)
def test_wait_new_tab_rejects_false_candidates_with_timeout(tabs, existing_tab_ids):
    browser = make_browser(tabs)
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(
            browser,
            opener_tab_id=1,
            timeout=0,
            existing_tab_ids=existing_tab_ids,
        )
    assert exc_info.value.code is NEW_TAB_TIMEOUT
    assert str(exc_info.value) == "等待新标签页超时"
    assert "{}" not in str(exc_info.value)


def test_wait_new_tab_polls_and_tolerates_transient_plugin_errors(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(browser_software_module, "time", clock)
    browser = make_browser()
    browser.tab_responses = [
        RuntimeError("extension busy"),
        [opener_tab()],
        [
            opener_tab(),
            {
                "id": 4,
                "title": "New Window",
                "url": "https://example.test/new",
                "active": False,
                "openerTabId": 1,
                "windowId": 1,
            },
        ],
    ]
    assert BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=1) == 4
    assert len([call for call in browser.calls if call[0] == "getAllTabs"]) == 3
    assert clock.sleeps == [0.2, 0.2]


def test_wait_new_tab_timeout_includes_last_plugin_error(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(browser_software_module, "time", clock)
    browser = make_browser()
    browser.tab_responses = [RuntimeError("plugin disconnected")] * 10
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=0.1)
    assert exc_info.value.code is NEW_TAB_TIMEOUT
    assert str(exc_info.value) == "等待新标签页超时"
    assert "plugin disconnected" in exc_info.value.message


def test_wait_new_tab_times_out_with_new_tab_timeout_error(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(browser_software_module, "time", clock)
    browser = make_browser()
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=0.5)
    assert exc_info.value.code is NEW_TAB_TIMEOUT
    assert str(exc_info.value) == "等待新标签页超时"
    assert clock.sleeps == pytest.approx([0.2, 0.2, 0.1])
    assert len([call for call in browser.calls if call[0] == "getAllTabs"]) == 4


@pytest.mark.parametrize("timeout", [-1, float("nan"), float("inf"), True, "1"])
def test_wait_new_tab_rejects_invalid_timeout(timeout):
    browser = make_browser()
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(browser, opener_tab_id=1, timeout=timeout)
    error = exc_info.value
    assert error.code is INVALID_NEW_TAB_TIMEOUT
    assert str(error) == "等待新标签页超时时间无效，必须为大于等于 0 的有限秒数"
    assert str(timeout) in error.message
    assert "{}" not in str(error)
    assert "{}" not in error.message
    assert browser.calls == []


@pytest.mark.parametrize("opener_tab_id", [0, -1, True, "1"])
def test_wait_new_tab_rejects_invalid_opener_id(opener_tab_id):
    browser = make_browser()
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(browser, opener_tab_id=opener_tab_id, timeout=1)
    error = exc_info.value
    assert error.code is INVALID_NEW_TAB_OPENER
    assert str(error) == "原标签页 ID 无效，必须为正整数"
    assert str(opener_tab_id) in error.message
    assert "{}" not in str(error)
    assert "{}" not in error.message
    assert browser.calls == []


@pytest.mark.parametrize("existing_tab_ids", ["not-a-list", [True], [0], ["1"]])
def test_wait_new_tab_rejects_invalid_existing_tab_ids(existing_tab_ids):
    browser = make_browser()
    with pytest.raises(BaseException) as exc_info:
        BrowserSoftware.wait_new_tab(
            browser,
            opener_tab_id=1,
            timeout=1,
            existing_tab_ids=existing_tab_ids,
        )
    error = exc_info.value
    assert error.code is INVALID_NEW_TAB_EXISTING_IDS
    assert str(error) == "已有标签页 ID 列表无效"
    assert "{}" not in str(error)
    assert "{}" not in error.message
    assert browser.calls == []


def test_click_opened_tab_lifecycle_returns_to_opener(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(browser_software_module, "time", clock)
    browser = make_browser()
    opener_id = BrowserSoftware.get_current_tab_id(browser)
    assert opener_id == 1
    existing_ids = [tab["id"] for tab in BrowserSoftware.get_all_tabs(browser)]
    assert existing_ids == [1]

    browser.tabs.append(
        {
            "id": 2,
            "title": "New Window",
            "url": "https://example.test/new",
            "active": True,
            "openerTabId": 1,
            "windowId": 1,
        }
    )
    for tab in browser.tabs:
        tab["active"] = tab["id"] == 2
    browser.active_id = 2

    new_tab_id = BrowserSoftware.wait_new_tab(
        browser,
        opener_tab_id=opener_id,
        timeout=1,
        existing_tab_ids=existing_ids,
    )
    assert new_tab_id == 2
    BrowserSoftware.web_switch(browser, switch_type=WebSwitchType.TabId, tab_id=new_tab_id)
    assert BrowserSoftware.get_current_tab_id(browser) == new_tab_id
    assert browser.get_url() == "https://example.test/new"

    BrowserSoftware.web_close(browser)
    assert BrowserSoftware.get_current_tab_id(browser) == opener_id
    assert browser.get_url() == "https://example.test/windows"


def test_new_tab_atoms_have_localized_metadata():
    atomicMg.register(BrowserSoftware)
    locale_dir = Path(__file__).parents[1] / "locale"
    for language in ("zh_CN", "en_US"):
        locale = load_locale(language, locale_dir)
        if language == "zh_CN":
            zh_wait = locale["BrowserSoftware.wait_new_tab"]
            zh_texts = [
                zh_wait["comment"].replace("@{opener_tab_id}", ""),
                zh_wait["inputList"]["opener_tab_id"]["title"],
                zh_wait["inputList"]["opener_tab_id"]["tip"],
                zh_wait["inputList"]["existing_tab_ids"]["title"],
                zh_wait["inputList"]["existing_tab_ids"]["tip"],
                zh_wait["outputList"]["new_tab_id"]["tip"],
            ]
            assert all("opener" not in text.lower() for text in zh_texts)
        metadata = apply_locale(json.loads(atomicMg.json()), locale)
        assert metadata["BrowserSoftware.get_all_tabs"]["title"] == locale["BrowserSoftware.get_all_tabs"]["title"]
        wait_meta = metadata["BrowserSoftware.wait_new_tab"]
        assert wait_meta["title"] == locale["BrowserSoftware.wait_new_tab"]["title"]
        inputs = {item["key"]: item for item in wait_meta["inputList"]}
        assert set(inputs) == {"browser_obj", "opener_tab_id", "timeout", "existing_tab_ids"}
        assert inputs["opener_tab_id"]["types"] == "Int"
        assert inputs["timeout"]["required"] is True
        assert inputs["timeout"]["default"] == 20
        assert inputs["existing_tab_ids"]["required"] is False
        assert inputs["existing_tab_ids"]["types"] == "List"
        outputs = {item["key"]: item for item in wait_meta["outputList"]}
        assert outputs["new_tab_id"]["types"] == "Int"
