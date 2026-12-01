import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from astronverse.browser import CommonForBrowserType
from astronverse.browser import browser_dialog as browser_dialog_module
from astronverse.browser.browser import Browser
from astronverse.browser.browser_dialog import BrowserDialog
from astronverse.browser.core import dialog as core


class Node:
    def __init__(self, name="", class_name="", control_type="PaneControl", children=()):
        self.Name = name
        self.ClassName = class_name
        self.ControlTypeName = control_type
        self.children = list(children)
        self.IsEnabled = True
        self.IsOffscreen = False
        self.BoundingRectangle = SimpleNamespace(left=0, top=0, right=100, bottom=100)
        self.patterns = {}

    def GetChildren(self):  # noqa: N802
        return self.children

    def GetPattern(self, pattern_id):  # noqa: N802
        return self.patterns.get(pattern_id)


def edge_tree():
    button = Node("确定", "MdTextButton", "ButtonControl")
    invoke = Mock()
    button.patterns["invoke"] = invoke
    client = Node("", "DialogClientView", "PaneControl", [button])
    root_view = Node(
        "此页面显示",
        "RootView",
        "WindowControl",
        [
            Node(
                "",
                "NonClientView",
                "PaneControl",
                [
                    Node("", "BubbleFrameView", "PaneControl", [client]),
                ],
            ),
        ],
    )
    browser_root = Node(
        "JavaScript Dialog Test - Alert/Confirm/Prompt - Microsoft Edge", "BrowserRootView", "PaneControl", [root_view]
    )
    root = Node("edge", "Chrome_WidgetWin_1", "WindowControl", [browser_root])
    return root, button, invoke


@pytest.fixture
def edge(monkeypatch):
    root, button, invoke = edge_tree()
    root.NativeWindowHandle = 123
    root.ProcessId = 456
    fake_auto = SimpleNamespace(
        PatternId=SimpleNamespace(InvokePattern="invoke", ValuePattern="value"),
        ControlFromHandle=Mock(return_value=root),
    )
    monkeypatch.setitem(sys.modules, "uiautomation", fake_auto)
    monkeypatch.setattr(core.sys, "platform", "win32")
    return root, button, invoke


def browser(root, browser_type=CommonForBrowserType.BTEdge):
    value = Browser()
    value.browser_type = browser_type
    value.browser_control = root
    return value


def test_edge_path_finds_direct_button_under_dialog_client(edge):
    root, button, invoke = edge
    dialog = core.EdgeDialogAdapter().find(root)
    assert dialog is not None
    assert core.EdgeDialogAdapter().click(dialog, "确定") is True
    invoke.Invoke.assert_called_once()
    assert core.EdgeDialogAdapter().click(dialog, "取消") is False


def test_edge_click_atomic_uses_edge_adapter(edge):
    root, button, invoke = edge
    BrowserDialog.click_dialog(browser_obj=browser(root), button_text="确定", timeout=0)
    invoke.Invoke.assert_called_once()


def test_edge_unsupported_shape_does_not_search_global_button(edge):
    root, _, _ = edge
    root.children.append(Node("确定", "MdTextButton", "ButtonControl"))
    root.children[0].children = []
    assert core.EdgeDialogAdapter().find(root) is None


def test_edge_duplicate_dialogs_are_rejected(edge):
    root, _, _ = edge
    root.children.append(root.children[0])
    with pytest.raises(core.DialogError, match="多个"):
        core.EdgeDialogAdapter().find(root)


def firefox_tree():
    button = Node("确定", "", "ButtonControl")
    invoke = Mock()
    button.patterns["invoke"] = invoke
    dialog_label = Node("file:// 页面称：", "system-font-size", "PaneControl", [button])
    dialog_frame = Node("", "dialogFrame", "PaneControl", [dialog_label])
    browser_sidebar = Node("", "browserSidebarContainer deck-selected", "PaneControl", [dialog_frame])
    root = Node(
        "JavaScript Dialog Test - Alert/Confirm/Prompt — Mozilla Firefox",
        "MozillaWindowClass",
        "WindowControl",
        [browser_sidebar],
    )
    root.NativeWindowHandle = 456
    root.ProcessId = 789
    return root, button, invoke


@pytest.fixture
def firefox(monkeypatch):
    root, button, invoke = firefox_tree()
    fake_auto = SimpleNamespace(
        PatternId=SimpleNamespace(InvokePattern="invoke", ValuePattern="value"),
        ControlFromHandle=Mock(return_value=root),
    )
    monkeypatch.setitem(sys.modules, "uiautomation", fake_auto)
    monkeypatch.setattr(core.sys, "platform", "win32")
    return root, button, invoke


def firefox_browser(root):
    value = Browser()
    value.browser_type = CommonForBrowserType.BTFirefox
    value.browser_control = root
    return value


def test_firefox_path_finds_button_without_class_name(firefox):
    root, button, invoke = firefox
    dialog = core.FirefoxDialogAdapter().find(root)
    assert dialog is not None
    assert button.ClassName == ""
    assert core.FirefoxDialogAdapter().click(dialog, "确定") is True
    invoke.Invoke.assert_called_once()


def test_firefox_click_atomic_uses_firefox_adapter(firefox):
    root, _, invoke = firefox
    BrowserDialog.click_dialog(browser_obj=firefox_browser(root), button_text="确定", timeout=0)
    invoke.Invoke.assert_called_once()


def test_firefox_input_uses_dialog_frame_scope(firefox):
    root, _, _ = firefox
    dialog = core.FirefoxDialogAdapter().find(root)
    edit = Node("", "", "EditControl")
    value = Mock(IsReadOnly=False)
    edit.patterns["value"] = value
    dialog.content.children[0].children.insert(0, edit)
    assert core.FirefoxDialogAdapter().input(dialog, "张三") is True
    value.SetValue.assert_called_once_with("张三")


def test_click_prefers_uia_click_and_input_falls_back_to_send_keys(firefox):
    root, button, invoke = firefox
    button.Click = Mock()
    dialog = core.FirefoxDialogAdapter().find(root)
    assert core.FirefoxDialogAdapter().click(dialog, "确定") is True
    button.Click.assert_called_once()
    invoke.Invoke.assert_not_called()

    edit = Node("", "", "EditControl")
    edit.GetValuePattern = Mock(side_effect=RuntimeError("pattern unavailable"))
    edit.SetFocus = Mock()
    edit.SendKeys = Mock()
    dialog.content.children[0].children.insert(0, edit)
    assert core.FirefoxDialogAdapter().input(dialog, "输入") is True
    edit.SetFocus.assert_called_once()
    edit.SendKeys.assert_any_call("{Ctrl}a")
    edit.SendKeys.assert_any_call("输入")


def test_input_atomic_can_click_configured_button_after_input(monkeypatch):
    calls = []

    def fake_run(browser_obj, timeout, operation, text):
        calls.append((browser_obj, timeout, operation, text))

    monkeypatch.setattr(browser_dialog_module, "run_dialog", fake_run)
    browser = Browser()
    BrowserDialog.input_dialog(
        browser_obj=browser,
        text="张三",
        auto_click=True,
        button_text="OK",
        timeout=12,
    )
    assert [(item[2], item[3]) for item in calls] == [("input", "张三"), ("click", "OK")]
    assert [item[1] for item in calls] == [12, 12]


def test_input_atomic_requires_button_text_when_auto_click_is_enabled():
    with pytest.raises(ValueError, match="不能为空"):
        BrowserDialog.input_dialog(browser_obj=Browser(), auto_click=True, button_text="", timeout=0)
