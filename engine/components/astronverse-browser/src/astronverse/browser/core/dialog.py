"""Window-scoped native dialog adapters. No extension RPC or page JavaScript."""

import math
import sys
import time
from dataclasses import dataclass


class DialogError(RuntimeError):
    """A dialog could not be identified or operated unambiguously."""


class DialogMessageUnavailable(DialogError):
    """A visible dialog exposes no readable message text."""


def _value(control, attribute, default=None):
    """Read a UIA property without aborting a scan when a node is stale."""
    try:
        return getattr(control, attribute)
    except Exception:
        return default


def _runtime_id(control):
    try:
        value = control.GetRuntimeId()
        return tuple(value) if value is not None else None
    except Exception:
        return None


def _children(control):
    try:
        return list(control.GetChildren())
    except Exception:
        return []


def validate_timeout(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout < 0:
        raise ValueError("等待时间必须是大于等于 0 的有限秒数")


def _walk(root, max_depth=12, max_nodes=1000):
    """Bounded traversal that tolerates stale UIA nodes and refreshes."""
    pending = [(root, (), 0)]
    visited = 0
    seen = set()
    while pending:
        node, ancestors, depth = pending.pop()
        visited += 1
        if visited > max_nodes:
            raise DialogError("浏览器 UIA 树超出查找范围")
        identifier = _runtime_id(node)
        if identifier is not None:
            if identifier in seen:
                continue
            seen.add(identifier)
        if _value(node, "ControlTypeName", "") == "DocumentControl":
            continue
        yield node, ancestors
        if depth < max_depth:
            pending.extend((child, (*ancestors, node), depth + 1) for child in reversed(_children(node)))


def _visible(node):
    return not bool(_value(node, "IsOffscreen", True))


def _message_text(node):
    """Return the stripped name of a visible, named TextControl, else None."""
    if _value(node, "ControlTypeName", "") != "TextControl" or not _visible(node):
        return None
    text = str(_value(node, "Name", "") or "").strip()
    return text or None


def _unique_controls(controls):
    unique = []
    seen = set()
    for control in controls:
        identifier = _runtime_id(control)
        if identifier is not None:
            if identifier in seen:
                continue
            seen.add(identifier)
        unique.append(control)
    return unique


@dataclass
class NativeDialog:
    client: object
    content: object


class _DialogAdapter:
    """Shared UIA operations for a browser-specific dialog shape."""

    root_class = "Chrome_WidgetWin_1"

    def _button_scope(self, dialog):
        raise NotImplementedError

    def message(self, dialog):
        """Return the message text displayed by the native web dialog.

        Chrome/Edge expose it as a Label TextControl under MessageBoxView and
        Firefox as a TextControl under dialogRow. Window/RootView names and the
        Firefox origin pane are captions, not the message, so only TextControl
        nodes inside the dialog subtree are considered.

        A message can be split into several sibling Label nodes (for example
        multi-line alert text in Chrome/Edge BoxLayoutView), so every readable
        TextControl sharing the first match's parent is joined in tree order.
        """
        for node, ancestors in _walk(dialog.content, max_depth=8):
            # The dialog container itself is not the message; only its descendants are.
            if not ancestors:
                continue
            if _message_text(node) is None:
                continue
            parts = [text for text in map(_message_text, _children(ancestors[-1])) if text is not None]
            # The parent listing can be stale; never lose the node we already matched.
            return "\n".join(parts) if parts else _message_text(node)
        # Chrome/Edge prompt dialogs expose no message Label: the prompt text is the
        # accessible Name of the Textfield EditControl. Its Value is user input and
        # is intentionally not read.
        for node, ancestors in _walk(dialog.content, max_depth=8):
            if not ancestors:
                continue
            if _value(node, "ControlTypeName", "") != "EditControl" or not _visible(node):
                continue
            text = str(_value(node, "Name", "") or "").strip()
            if text:
                return text
        raise DialogMessageUnavailable("网页原生对话框没有可读取的内容")

    def click(self, dialog, button_text):
        import uiautomation as auto

        buttons = _unique_controls(
            [
                button
                for button, _ in _walk(self._button_scope(dialog), max_depth=3)
                if _value(button, "ControlTypeName", "") == "ButtonControl"
                and _visible(button)
                and str(_value(button, "Name", "") or "").strip() == button_text
            ]
        )
        if len(buttons) > 1:
            raise DialogError("匹配指定文本的网页弹窗按钮不唯一")
        if not buttons:
            return False
        button = buttons[0]
        if not bool(_value(button, "IsEnabled", False)):
            raise DialogError("找到网页弹窗按钮，但按钮已禁用")
        try:
            button.SetFocus()
        except Exception:
            pass
        try:
            button.Click()
        except Exception as click_error:
            try:
                invoke = button.GetPattern(auto.PatternId.InvokePattern)
            except Exception:
                invoke = None
            if invoke is None:
                raise DialogError("网页弹窗按钮不支持 UIA Click/Invoke") from click_error
            invoke.Invoke()
        return True

    def input(self, dialog, text):
        import uiautomation as auto

        edits = _unique_controls(
            [
                node
                for node, _ in _walk(dialog.content, max_depth=8)
                if _value(node, "ControlTypeName", "") == "EditControl" and _visible(node)
            ]
        )
        if len(edits) > 1:
            raise DialogError("网页弹窗输入框不唯一")
        if not edits:
            raise DialogError("当前网页弹窗没有 prompt 输入框")
        edit = edits[0]
        if not bool(_value(edit, "IsEnabled", False)):
            raise DialogError("网页弹窗输入框不可写入")
        try:
            edit.SetFocus()
        except Exception:
            pass
        try:
            value = edit.GetValuePattern()
        except Exception:
            try:
                value = edit.GetPattern(auto.PatternId.ValuePattern)
            except Exception:
                value = None
        if value is not None and not bool(_value(value, "IsReadOnly", False)):
            try:
                value.SetValue(text)
                return True
            except Exception:
                pass
        try:
            edit.SendKeys("{Ctrl}a")
            edit.SendKeys(text or "{Del}")
        except Exception as error:
            raise DialogError("网页弹窗输入框不支持 ValuePattern/SendKeys") from error
        return True


class ChromeDialogAdapter(_DialogAdapter):
    """Recognize Chrome's native JS content and its button-row sibling."""

    root_class = "Chrome_WidgetWin_1"

    def find(self, root):
        candidates = []
        for node, ancestors in _walk(root):
            if _value(node, "ClassName", "") != "JavaScriptTabModalDialogViewViews" or not _visible(node):
                continue
            client = next(
                (parent for parent in reversed(ancestors) if _value(parent, "ClassName", "") == "DialogClientView"),
                None,
            )
            if client is not None:
                candidates.append(NativeDialog(client, node))
        if len(candidates) > 1:
            raise DialogError("目标浏览器窗口中存在多个网页弹窗")
        return candidates[0] if candidates else None

    def _button_scope(self, dialog):
        rows = [
            child
            for child, _ in _walk(dialog.client, max_depth=8)
            if _value(child, "ClassName", "") == "DialogClientView::ButtonRowContainer"
        ]
        if len(rows) != 1:
            raise DialogError("网页弹窗按钮行不唯一或不存在")
        return rows[0]


class EdgeDialogAdapter(_DialogAdapter):
    """Recognize Edge's RootView -> DialogClientView dialog shape."""

    def find(self, root):
        candidates = []
        for node, _ in _walk(root):
            if (
                _value(node, "ClassName", "") != "RootView"
                or _value(node, "ControlTypeName", "") != "WindowControl"
                or not _visible(node)
            ):
                continue
            clients = [
                child
                for child, _ in _walk(node, max_depth=6)
                if _value(child, "ClassName", "") == "DialogClientView"
                and _value(child, "ControlTypeName", "") == "PaneControl"
                and _visible(child)
            ]
            if len(clients) > 1:
                raise DialogError("目标 Edge 窗口中存在多个网页弹窗")
            if clients:
                candidates.append(NativeDialog(clients[0], clients[0]))
        if len(candidates) > 1:
            raise DialogError("目标 Edge 窗口中存在多个网页弹窗")
        return candidates[0] if candidates else None

    def _button_scope(self, dialog):
        return dialog.client


class FirefoxDialogAdapter(_DialogAdapter):
    """Recognize Firefox's browser window -> dialogFrame shape."""

    root_class = "MozillaWindowClass"

    def find(self, root):
        candidates = [
            NativeDialog(node, node)
            for node, _ in _walk(root)
            if "dialogframe" in str(_value(node, "ClassName", "") or "").lower()
            and _value(node, "ControlTypeName", "") == "PaneControl"
            and _visible(node)
        ]
        if len(candidates) > 1:
            raise DialogError("目标 Firefox 窗口中存在多个网页弹窗")
        return candidates[0] if candidates else None

    def _button_scope(self, dialog):
        return dialog.client

    def message(self, dialog):
        """Return the named GroupControl under dialogRow as the dialog message.

        Firefox exposes the message as a GroupControl Name under dialogRow; a
        TextControl child exists only for some texts (long messages have none).
        The system-font-size pane Name ("file:// 页面称：") is the origin caption.
        """
        for row, ancestors in _walk(dialog.content, max_depth=8):
            if not ancestors or _value(row, "ClassName", "") != "dialogRow":
                continue
            for node, _ in _walk(row, max_depth=4):
                if node is row or _value(node, "ControlTypeName", "") != "GroupControl" or not _visible(node):
                    continue
                text = str(_value(node, "Name", "") or "").strip()
                if text:
                    return text
        return super().message(dialog)


class Chrome360SEDialogAdapter(ChromeDialogAdapter):
    """360 Safe Browser uses the Chrome dialog shape under a 360se6_Frame window."""

    root_class = "360se6_Frame"


# Other browsers need verified adapters implementing root_class/find/_button_scope.
# Never fall back to window-wide OK button searches, which can select page UI.
DIALOG_ADAPTERS = {
    "chrome": ChromeDialogAdapter,
    "edge": EdgeDialogAdapter,
    "firefox": FirefoxDialogAdapter,
    # 360 browsers are Chromium based and are handled with the Chrome dialog shape.
    "360se": Chrome360SEDialogAdapter,
    "360ChromeX": ChromeDialogAdapter,
}


def window_identity(browser):
    if sys.platform != "win32":
        raise DialogError("网页原生弹窗处理目前仅支持 Windows")
    if browser is None or browser.browser_type.value not in DIALOG_ADAPTERS:
        raise DialogError(
            "该浏览器尚未适配网页原生弹窗；目前支持 Chrome、Edge、Firefox、360 极速浏览器和 360 安全浏览器"
        )
    control = browser.browser_control
    if control is None or not control.NativeWindowHandle:
        raise DialogError("浏览器对象没有可用的窗口句柄")
    return control.NativeWindowHandle, control.ProcessId, browser.browser_type.value


def _root(auto, identity):
    handle, process_id, browser_type = identity
    root = auto.ControlFromHandle(handle)
    if root is None or root.ProcessId != process_id or root.ClassName != DIALOG_ADAPTERS[browser_type].root_class:
        raise DialogError("目标浏览器窗口已关闭或发生变化")
    return root


def _focus_root(root):
    """Expose the browser's refreshed UIA subtree before scanning it."""
    try:
        root.SetFocus()
    except Exception:
        # Some browser windows reject UIA focus while still exposing the dialog.
        # Scanning remains valid in that case.
        pass


_OPERATIONS = {
    "click": lambda adapter, dialog, text: adapter.click(dialog, text),
    "input": lambda adapter, dialog, text: adapter.input(dialog, text),
    "message": lambda adapter, dialog, _text: adapter.message(dialog),
}

# Only message hands a value back to the caller; click and input report success.
_VALUE_RESULTS = {"message"}

_TIMEOUT_MESSAGES = {
    "click": "等待网页弹窗或匹配按钮超时：",
    "input": "等待网页输入弹窗超时",
    "message": "等待网页原生对话框内容超时",
}


def run_dialog(browser, timeout, operation, text):
    validate_timeout(timeout)
    if not isinstance(text, str):
        raise ValueError("按钮文本或输入内容必须是字符串")
    if operation not in _OPERATIONS:
        raise ValueError("未知网页弹窗操作")
    if operation == "click":
        text = text.strip()
        if not text:
            raise ValueError("按钮文本不能为空")
    identity = window_identity(browser)
    import uiautomation as auto

    adapter = DIALOG_ADAPTERS[identity[2]]()
    operate = _OPERATIONS[operation]
    deadline = time.monotonic() + timeout
    last_error = None
    _focus_root(_root(auto, identity))
    while True:
        dialog = adapter.find(_root(auto, identity))
        # A slow UIA search must not cause an expired operation to act later.
        if timeout > 0 and time.monotonic() >= deadline:
            break
        if dialog is not None:
            try:
                result = operate(adapter, dialog, text)
                if operation in _VALUE_RESULTS or result:
                    return result
            except DialogMessageUnavailable:
                # The dialog is already visible, so an unreadable message will not
                # improve by waiting; report it instead of spending the timeout.
                raise
            except DialogError as error:
                # UIA trees can expose the dialog before its controls are
                # refreshed. Retry transient lookup/interaction failures until
                # the caller's deadline, matching the standalone clicker.
                last_error = error
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(0.1, remaining))
    error = _TIMEOUT_MESSAGES[operation] + (text if operation == "click" else "")
    if last_error is not None:
        raise TimeoutError(f"{error}（最后一次 UIA 原因：{last_error}）") from last_error
    raise TimeoutError(error)
