"""Native JavaScript dialog atomics, independent of the browser extension."""

from astronverse.actionlib import DynamicsItem
from astronverse.actionlib.atomic import atomicMg
from astronverse.browser.browser import Browser
from astronverse.browser.core.dialog import run_dialog


class BrowserDialog:
    """Windows Chrome/Edge/Firefox/360 native dialog button and input operations."""

    @staticmethod
    @atomicMg.atomic("BrowserDialog", inputList=[atomicMg.param("timeout", required=False)])
    def click_dialog(browser_obj: Browser, button_text: str = "确定", timeout: float = 10):
        """按按钮文本精确匹配并点击网页原生弹窗按钮。"""
        run_dialog(browser_obj, timeout, "click", button_text)

    @staticmethod
    @atomicMg.atomic(
        "BrowserDialog",
        inputList=[atomicMg.param("timeout", required=False)],
        outputList=[atomicMg.param("dialog_message", types="Str")],
    )
    def get_dialog_message(browser_obj: Browser, timeout: float = 10) -> str:
        """Return the message text of the current alert, confirm, or prompt dialog."""
        return run_dialog(browser_obj, timeout, "message", "")

    @staticmethod
    @atomicMg.atomic(
        "BrowserDialog",
        inputList=[
            atomicMg.param("text", required=False),
            atomicMg.param("auto_click", required=False),
            atomicMg.param(
                "button_text",
                required=False,
                dynamics=[
                    DynamicsItem(
                        key="$this.button_text.show",
                        expression="return $this.auto_click.value == true",
                    )
                ],
            ),
            atomicMg.param("timeout", required=False),
        ],
    )
    def input_dialog(
        browser_obj: Browser,
        text: str = "",
        auto_click: bool = False,
        button_text: str = "确定",
        timeout: float = 10,
    ):
        """覆盖 prompt 输入框内容，可选地自动点击指定按钮。"""
        if auto_click and not isinstance(button_text, str):
            raise ValueError("自动点击时按钮文本必须是字符串")
        if auto_click and not button_text.strip():
            raise ValueError("自动点击时按钮文本不能为空")
        run_dialog(browser_obj, timeout, "input", text)
        if auto_click:
            run_dialog(browser_obj, timeout, "click", button_text)
