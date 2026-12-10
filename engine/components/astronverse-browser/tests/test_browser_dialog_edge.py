import sys
import time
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
    # Real Edge hierarchy: BrowserRootView > RootView(title) > NonClientView
    #   > BubbleFrameView > DialogClientView > JavaScriptTabModalDialogViewViews.
    label = Node("这是一个简单的 Alert 对话框！", "Label", "TextControl")
    box = Node("", "BoxLayoutView", "PaneControl", [label])
    marker = Node(
        "",
        "JavaScriptTabModalDialogViewViews",
        "PaneControl",
        [
            Node(
                "",
                "MessageBoxView",
                "PaneControl",
                [Node("", "ScrollView", "PaneControl", [Node("", "ScrollView::Viewport", "PaneControl", [box])])],
            )
        ],
    )
    client = Node("", "DialogClientView", "PaneControl", [marker, button])
    frame = Node("", "BubbleFrameView", "PaneControl", [client])
    non_client = Node("", "NonClientView", "PaneControl", [frame])
    root_view = Node("此页面显示", "RootView", "WindowControl", [non_client])
    browser_root = Node("此页面显示", "BrowserRootView", "PaneControl", [root_view])
    root = Node(
        "JavaScript Dialog Test - Alert/Confirm/Prompt - 用户配置 1 - Microsoft Edge",
        "Chrome_WidgetWin_1",
        "WindowControl",
        [browser_root],
    )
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


def test_edge_dialog_message_not_root_view_caption(edge):
    root, _, _ = edge
    dialog = core.EdgeDialogAdapter().find(root)
    message = core.EdgeDialogAdapter().message(dialog)
    assert message == "这是一个简单的 Alert 对话框！"
    assert message != "此页面显示"


def test_chrome_dialog_message_not_root_view_caption():
    # Hierarchy observed in a real Chrome window: the RootView name is a generic
    # caption ("此网页显示"); the message is the Label deep in the dialog view.
    label = Node("这是一个简单的 Alert 对话框！", "Label", "TextControl")
    box = Node("", "BoxLayoutView", "PaneControl", [label])
    marker = Node(
        "",
        "JavaScriptTabModalDialogViewViews",
        "PaneControl",
        [
            Node(
                "",
                "MessageBoxView",
                "PaneControl",
                [Node("", "ScrollView", "PaneControl", [Node("", "ScrollView::Viewport", "PaneControl", [box])])],
            )
        ],
    )
    row = Node("", "DialogClientView::ButtonRowContainer", "PaneControl")
    client = Node("", "DialogClientView", "PaneControl", [marker, row])
    frame = Node("", "BubbleFrameView", "PaneControl", [client])
    non_client = Node("", "NonClientView", "PaneControl", [frame])
    root_view = Node("此网页显示", "RootView", "WindowControl", [non_client])
    browser_root = Node("JavaScript Dialog Test - 用户1", "BrowserRootView", "PaneControl", [root_view])
    root = Node("JavaScript Dialog Test - Google Chrome", "Chrome_WidgetWin_1", "WindowControl", [browser_root])
    dialog = core.ChromeDialogAdapter().find(root)
    assert dialog is not None
    message = core.ChromeDialogAdapter().message(dialog)
    assert message == "这是一个简单的 Alert 对话框！"
    assert message != "此网页显示"


def test_chrome_prompt_message_comes_from_edit_name():
    # Real Chrome prompt: MessageBoxView holds a Textfield EditControl whose
    # accessible Name is the prompt message; there is no Label TextControl.
    edit = Node("请输入您的名字：", "Textfield", "EditControl")
    message_box = Node("", "MessageBoxView", "PaneControl", [edit])
    marker = Node("", "JavaScriptTabModalDialogViewViews", "PaneControl", [message_box])
    row = Node("", "DialogClientView::ButtonRowContainer", "PaneControl")
    client = Node("", "DialogClientView", "PaneControl", [marker, row])
    frame = Node("", "BubbleFrameView", "PaneControl", [client])
    non_client = Node("", "NonClientView", "PaneControl", [frame])
    root_view = Node("此网页显示", "RootView", "WindowControl", [non_client])
    browser_root = Node("JavaScript Dialog Test - 用户1", "BrowserRootView", "PaneControl", [root_view])
    root = Node("JavaScript Dialog Test - Google Chrome", "Chrome_WidgetWin_1", "WindowControl", [browser_root])
    dialog = core.ChromeDialogAdapter().find(root)
    assert dialog is not None
    assert core.ChromeDialogAdapter().message(dialog) == "请输入您的名字："


def test_dialog_message_ignores_offscreen_text(edge):
    root, _, _ = edge
    dialog = core.EdgeDialogAdapter().find(root)
    hidden = Node("隐藏文本", "", "TextControl")
    hidden.IsOffscreen = True
    dialog.content.children.insert(0, hidden)
    assert core.EdgeDialogAdapter().message(dialog) == "这是一个简单的 Alert 对话框！"


def test_dialog_message_joins_sibling_labels(edge):
    root, _, _ = edge
    dialog = core.EdgeDialogAdapter().find(root)
    label = next(node for node, _ in core._walk(dialog.content) if node.ClassName == "Label")
    box = next(node for node, _ in core._walk(dialog.content) if node.ClassName == "BoxLayoutView")
    hidden = Node("隐藏行", "Label", "TextControl")
    hidden.IsOffscreen = True
    box.children = [label, Node("", "Label", "TextControl"), hidden, Node("第二行内容", "Label", "TextControl")]
    assert core.EdgeDialogAdapter().message(dialog) == "这是一个简单的 Alert 对话框！\n第二行内容"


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
    # Message text appears twice in a real Firefox dialog (group and text nodes).
    message_text = Node("这是一个简单的 Alert 对话框！", "", "TextControl")
    message_group = Node("这是一个简单的 Alert 对话框！", "", "GroupControl", [message_text])
    row = Node("", "dialogRow", "GroupControl", [Node("", "", "GroupControl", [message_group])])
    dialog_label = Node(
        "file:// 页面称：",
        "system-font-size",
        "PaneControl",
        [Node("", "", "GroupControl", [row]), button],
    )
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


def test_firefox_dialog_message_not_origin_caption(firefox):
    root, _, _ = firefox
    dialog = core.FirefoxDialogAdapter().find(root)
    message = core.FirefoxDialogAdapter().message(dialog)
    assert message == "这是一个简单的 Alert 对话框！"
    assert message != "file:// 页面称："


def test_firefox_dialog_message_reads_named_group_without_text_child():
    # Real Firefox long-text alert: the message is the Name of a GroupControl
    # under dialogRow, with no TextControl child.
    long_text = (
        "这是一个包含较长文本的 Alert 对话框。 在实际 RPA 场景中，对话框的文本长度可能会影响 "
        "CV 图像识别或 UIA 元素定位的准确性。 建议在测试时考虑不同文本长度的情况。"
    )
    message_group = Node(long_text, "", "GroupControl")
    row = Node("", "dialogRow", "GroupControl", [Node("", "", "GroupControl", [message_group])])
    dialog_label = Node("file:// 页面称：", "system-font-size", "PaneControl", [Node("", "", "GroupControl", [row])])
    dialog_frame = Node("", "dialogFrame", "PaneControl", [dialog_label])
    root = Node(
        "JavaScript Dialog Test - Alert/Confirm/Prompt — Mozilla Firefox",
        "MozillaWindowClass",
        "WindowControl",
        [Node("", "browserSidebarContainer deck-selected", "PaneControl", [dialog_frame])],
    )
    dialog = core.FirefoxDialogAdapter().find(root)
    assert dialog is not None
    assert core.FirefoxDialogAdapter().message(dialog) == long_text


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


def test_get_dialog_message_atomic_returns_adapter_message(monkeypatch):
    runner = Mock(return_value="这是一个简单的 Alert 对话框！")
    monkeypatch.setattr(browser_dialog_module, "run_dialog", runner)
    browser = Browser()
    assert BrowserDialog.get_dialog_message(browser_obj=browser, timeout=3) == "这是一个简单的 Alert 对话框！"
    runner.assert_called_once_with(browser, 3, "message", "")


def test_get_dialog_message_atomic_reads_message_through_run_dialog(edge):
    root, _, _ = edge
    assert BrowserDialog.get_dialog_message(browser_obj=browser(root), timeout=0) == "这是一个简单的 Alert 对话框！"


def test_get_dialog_message_reports_missing_message_without_retrying(monkeypatch):
    client = Node("", "DialogClientView", "PaneControl", [Node("", "", "TextControl")])
    root_view = Node("", "RootView", "WindowControl", [client])
    root = Node("edge", "Chrome_WidgetWin_1", "WindowControl", [root_view])
    root.NativeWindowHandle = 123
    root.ProcessId = 456
    fake_auto = SimpleNamespace(
        PatternId=SimpleNamespace(InvokePattern="invoke", ValuePattern="value"),
        ControlFromHandle=Mock(return_value=root),
    )
    monkeypatch.setitem(sys.modules, "uiautomation", fake_auto)
    monkeypatch.setattr(core.sys, "platform", "win32")
    started = time.monotonic()
    with pytest.raises(core.DialogMessageUnavailable):
        BrowserDialog.get_dialog_message(browser_obj=browser(root), timeout=2)
    # A visible dialog with no readable message must not be retried until the deadline.
    assert time.monotonic() - started < 1.0


@pytest.mark.parametrize(
    ("browser_type", "adapter_class", "root_class"),
    [
        (CommonForBrowserType.BT360X, core.ChromeDialogAdapter, "Chrome_WidgetWin_1"),
        (CommonForBrowserType.BT360SE, core.Chrome360SEDialogAdapter, "360se6_Frame"),
    ],
)
def test_360_browsers_use_chrome_dialog_shape(monkeypatch, browser_type, adapter_class, root_class):
    assert core.DIALOG_ADAPTERS[browser_type.value] is adapter_class
    assert issubclass(adapter_class, core.ChromeDialogAdapter)
    label = Node("这是一个简单的 Alert 对话框！", "Label", "TextControl")
    box = Node("", "BoxLayoutView", "PaneControl", [label])
    marker = Node(
        "",
        "JavaScriptTabModalDialogViewViews",
        "PaneControl",
        [Node("", "MessageBoxView", "PaneControl", [box])],
    )
    row = Node("", "DialogClientView::ButtonRowContainer", "PaneControl")
    client = Node("", "DialogClientView", "PaneControl", [marker, row])
    root_view = Node("此网页显示", "RootView", "WindowControl", [client])
    root = Node("360", root_class, "WindowControl", [root_view])
    root.NativeWindowHandle = 321
    root.ProcessId = 654
    fake_auto = SimpleNamespace(
        PatternId=SimpleNamespace(InvokePattern="invoke", ValuePattern="value"),
        ControlFromHandle=Mock(return_value=root),
    )
    monkeypatch.setitem(sys.modules, "uiautomation", fake_auto)
    monkeypatch.setattr(core.sys, "platform", "win32")
    message = BrowserDialog.get_dialog_message(browser_obj=browser(root, browser_type), timeout=0)
    assert message == "这是一个简单的 Alert 对话框！"
