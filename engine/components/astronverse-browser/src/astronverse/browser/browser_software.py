import base64
import math
import os
import sys
import threading
import time
from ast import literal_eval
import requests
from astronverse.actionlib import AtomicFormType, AtomicFormTypeMeta, AtomicLevel, DynamicsItem
from astronverse.actionlib.atomic import atomicMg
from astronverse.actionlib.types import PATH, URL, WebPick
from astronverse.baseline.logger.logger import logger
from astronverse.browser import *
from astronverse.browser.browser import Browser
from astronverse.browser.core.core_win import BrowserCore
from astronverse.browser.error import *
from astronverse.software.software import Software
from astronverse.browser.core.launcher import BrowserLauncher


_EMPTY_TAB_IDS: list = []


def _tab_opener_id(tab: dict):
    return tab.get("openerTabId", tab.get("opener_tab_id"))


def _tab_id(tab: dict):
    tab_id = tab.get("id")
    if isinstance(tab_id, bool) or not isinstance(tab_id, int) or tab_id <= 0:
        return None
    return tab_id


def _find_new_tab(tabs: list[dict], opener_tab_id: int, existing_tab_ids=None):
    """Find the newest tab opened by opener, excluding pre-existing tabs."""
    excluded = {opener_tab_id}
    for tab_id in existing_tab_ids or []:
        if isinstance(tab_id, int) and not isinstance(tab_id, bool):
            excluded.add(tab_id)

    candidates = []
    for tab in tabs:
        tab_id = _tab_id(tab)
        if tab_id is not None and tab_id not in excluded:
            candidates.append(tab)

    opened_by_opener = [tab for tab in candidates if _tab_opener_id(tab) == opener_tab_id]
    if opened_by_opener:
        return max(opened_by_opener, key=_tab_id)

    opener_tab = next((tab for tab in tabs if _tab_id(tab) == opener_tab_id), None)
    if opener_tab is None or opener_tab.get("active") is not False:
        return None

    opener_window_id = opener_tab.get("windowId")
    active_candidates = []
    for tab in candidates:
        if tab.get("active") is not True:
            continue
        tab_window_id = tab.get("windowId")
        if opener_window_id is not None and tab_window_id is not None and tab_window_id != opener_window_id:
            continue
        active_candidates.append(tab)
    if not active_candidates:
        return None
    return max(active_candidates, key=_tab_id)


class BrowserSoftware:
    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("wait_load_success", level=AtomicLevel.NORMAL, required=False),
            atomicMg.param(
                "browser_abs_path",
                level=AtomicLevel.NORMAL,
                required=False,
                formType=AtomicFormTypeMeta(
                    type=AtomicFormType.INPUT_VARIABLE_PYTHON_FILE.value,
                    params={"file_type": "file"},
                ),
            ),
            atomicMg.param("open_args", level=AtomicLevel.ADVANCED, required=False),
            atomicMg.param(
                "open_with_incognito",
                formType=AtomicFormTypeMeta(type=AtomicFormType.CHECKBOX.value),
                level=AtomicLevel.ADVANCED,
                required=False,
            ),
            atomicMg.param(
                "timeout",
                level=AtomicLevel.NORMAL,
                dynamics=[
                    DynamicsItem(
                        key="$this.timeout.show",
                        expression="return $this.wait_load_success.value == true",
                    )
                ],
            ),
            atomicMg.param(
                "timeout_handle_type",
                level=AtomicLevel.NORMAL,
                dynamics=[
                    DynamicsItem(
                        key="$this.timeout_handle_type.show",
                        expression="return $this.wait_load_success.value == true",
                    )
                ],
            ),
        ],
        outputList=[
            atomicMg.param("web_open", types="Browser"),
        ],
    )
    def browser_open(
        url: URL,
        browser_type: CommonForBrowserType = CommonForBrowserType.BTChrome,
        browser_abs_path: PATH = "",
        open_args: str = "",
        open_with_incognito: bool = False,
        wait_load_success: bool = True,
        timeout: int = 20,
        timeout_handle_type: CommonForTimeoutHandleType = CommonForTimeoutHandleType.ExecError,
    ) -> Browser:
        start_time = time.time()

        # 检查browser_abs_path是否合法
        if browser_abs_path and sys.platform == "win32":
            app_exe = os.path.basename(browser_abs_path)
            software_tag = BROWSER_SOFTWARE_TAG.get(browser_type.value, None)
            if not (software_tag and software_tag.lower() in app_exe.lower()):
                raise BaseException(SELECT_MATCHING_APP_PATH.format(app_exe.lower()), "请选择跟浏览器匹配的应用路径")

        # 检查browser_abs_path的路径
        if not browser_abs_path:
            browser_abs_path = BrowserCore.get_browser_path(browser_type.value)
            if not browser_abs_path:
                raise BaseException(BROWSER_PATH_EMPTY, "注册表中未找到浏览器路径{}".format(browser_type))

        # 内置浏览器加载插件
        if browser_type == CommonForBrowserType.BTChromium:
            extension_path = (
                f"{os.getcwd()}/python_core/Lib/site-packages/astronverse/browser_plugin/plugins/chromium-extension"
            )
            extension_path = extension_path.replace("/", os.sep)
            open_args += f" --load-extension='{extension_path}'"

        # 默认新窗口
        if "--new-window" not in open_args:
            open_args += " --new-window"

        # 使用隐身模式
        if open_with_incognito:
            incognito_arg = BROWSER_PRIVATE_MAP.get(browser_type.value, "")
            if incognito_arg:
                open_args += f" --{incognito_arg}"

        # 打开浏览器
        is_open = True
        control = BrowserCore.get_browser_control(browser_type.value)
        if not control:
            is_open = False
            BrowserLauncher.open(browser_abs_path, str(url), open_args)

            open_timeout = timeout / 2
            while open_timeout >= 0:
                time.sleep(1)
                open_timeout -= 1
                control = BrowserCore.get_browser_control(browser_type.value)
                if control:
                    break
            if not control:
                raise BaseException(BROWSER_OPEN_TIMEOUT, "打开浏览器超时")

        try:
            # 置顶最大化
            BrowserCore.browser_top_and_max(control)
        except Exception as e:
            pass

        res = Browser()
        res.browser_type = browser_type
        res.browser_abs_path = browser_abs_path
        res.browser_control = control

        # 插件通信连接，打开Tab
        retry_count = 3
        retry_time = timeout / 2 / retry_count
        web_open_err = None
        while retry_count > 0:
            try:
                if is_open:
                    res.send_browser_extension(
                        browser_type=res.browser_type.value, key="openNewTab", data={"url": str(url)}
                    )
                    web_open_err = None
                    break
                else:
                    res.send_browser_extension(
                        browser_type=res.browser_type.value,
                        key="updateTab",
                        data={"url": str(url)},
                    )
                    web_open_err = None
                    break
            except Exception as e:
                web_open_err = e
                time.sleep(retry_time)
            finally:
                retry_count -= 1
        if web_open_err:
            raise web_open_err

        # 插件置顶最大化
        BrowserSoftware.browser_max_window(res)

        try:
            # 插件通信连接，等待网页加载完成
            elapsed = time.time() - start_time - timeout

            if wait_load_success:
                result = BrowserSoftware.wait_web_load(browser_obj=res, timeout=(5 if elapsed < 5 else elapsed))
                if not result and timeout_handle_type == CommonForTimeoutHandleType.ExecError:
                    BrowserSoftware.stop_web_load(browser_obj=res)
        except Exception as e:
            pass

        return res

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def browser_close(browser_obj: Browser):
        """
        close 关闭浏览器
        """
        if not browser_obj.browser_abs_path:
            browser_obj.browser_abs_path = BrowserCore.get_browser_path(browser_obj.browser_type.value)
        Software.close(browser_obj.browser_abs_path)

    @staticmethod
    def browser_max_window(browser_obj: Browser) -> bool:
        """最大化浏览器窗口"""
        try:
            browser_obj.send_browser_extension(browser_type=browser_obj.browser_type.value, key="maxWindow")
        except Exception:
            return False
        return True

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("cookie_path", required=False),
        ],
        outputList=[
            atomicMg.param("cookie_input", types="Str"),
        ],
    )
    def set_cookies(
        browser_obj: Browser,
        url: URL,
        cookie_name: str,
        cookie_val: str,
        cookie_path: str = "",
        page_timeout: float = 10,
    ):
        """
        设置cookies
        """
        browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="setCookies",
            data={
                "url": str(url),
                "name": cookie_name,
                "value": cookie_val,
                "path": cookie_path,
            },
            timeout=page_timeout,
        )
        return cookie_val

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("cookie_path", required=False),
        ],
        outputList=[
            atomicMg.param("get_cookie", types="Str"),
        ],
    )
    def get_cookies(
        browser_obj: Browser, url: URL, cookie_name: str, cookie_path: str = "", page_timeout: float = 10
    ) -> str:
        """
        获取cookies
        """
        data = browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="getCookie",
            data={
                "url": str(url),
                "name": cookie_name,
                "path": cookie_path,
            },
            timeout=page_timeout,
        )
        if isinstance(data, list):
            result = str(data)
        elif isinstance(data, dict):
            result = data.get("value", "")
        else:
            result = ""
        return result

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("cookie_path", required=False),
        ],
        outputList=[],
    )
    def empty_cookies(
        browser_obj: Browser,
        url: URL,
        cookie_path: str = "",
        page_timeout: float = 10,
    ):
        """
        清空cookies
        """
        browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="emptyCookies",
            data={
                "url": str(url),
                "path": cookie_path,
            },
            timeout=page_timeout,
        )

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        outputList=[
            atomicMg.param("web_new_page", types="Browser"),
        ],
    )
    def web_open(browser_obj: Browser, new_tab_url: URL = "", wait_page: bool = True) -> "Browser":
        """打开新网页"""
        browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="openNewTab",
            data={"url": str(new_tab_url)},
        )
        if wait_page:
            BrowserSoftware.wait_web_load(browser_obj=browser_obj, timeout=20)
        return browser_obj

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param(
                "tab_url",
                dynamics=[
                    DynamicsItem(
                        key="$this.tab_url.show",
                        expression=f"return $this.switch_type.value == '{WebSwitchType.URL.value}'",
                    )
                ],
            ),
            atomicMg.param(
                "tab_title",
                dynamics=[
                    DynamicsItem(
                        key="$this.tab_title.show",
                        expression=f"return $this.switch_type.value == '{WebSwitchType.TITLE.value}'",
                    )
                ],
            ),
            atomicMg.param(
                "tab_id",
                types="Int",
                dynamics=[
                    DynamicsItem(
                        key="$this.tab_id.show",
                        expression=f"return $this.switch_type.value == '{WebSwitchType.TabId.value}'",
                    )
                ],
            ),
        ],
    )
    def web_switch(
        browser_obj: Browser,
        switch_type: WebSwitchType = WebSwitchType.URL,
        tab_url: str = "",
        tab_title: str = "",
        tab_id: int = 0,
    ):
        """切换网页"""
        started = time.monotonic()
        if switch_type == WebSwitchType.URL:
            browser_obj.send_browser_extension(
                browser_type=browser_obj.browser_type.value,
                key="switchTab",
                data={"url": tab_url},
            )
        elif switch_type == WebSwitchType.TabId:
            browser_obj.send_browser_extension(
                browser_type=browser_obj.browser_type.value,
                key="switchTab",
                data={"id": tab_id},
            )
        else:
            browser_obj.send_browser_extension(
                browser_type=browser_obj.browser_type.value,
                key="switchTab",
                data={"title": tab_title},
            )
        target = (
            tab_id
            if switch_type == WebSwitchType.TabId
            else (tab_url if switch_type == WebSwitchType.URL else tab_title)
        )
        logger.info(
            f"tab action=switch switch_type={switch_type.value} target={target} "
            f"duration={time.monotonic() - started:.3f}s"
        )
        return tab_url if switch_type == WebSwitchType.URL else tab_title

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        outputList=[atomicMg.param("tabs", types="List")],
    )
    def get_all_tabs(browser_obj: Browser) -> list[dict]:
        """获取所有标签页的 ID、标题、网址和激活状态。"""
        started = time.monotonic()
        raw_tabs = browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="getAllTabs",
            data={},
        )
        tabs = [
            {
                "id": tab.get("id"),
                "title": tab.get("title") or "",
                "url": tab.get("url") or "",
                "active": bool(tab.get("active", False)),
            }
            for tab in (raw_tabs or [])
            if isinstance(tab, dict)
        ]
        logger.info(f"tab action=list count={len(tabs)} duration={time.monotonic() - started:.3f}s")
        return tabs

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("opener_tab_id", types="Int"),
            atomicMg.param("timeout", required=True),
            atomicMg.param("existing_tab_ids", types="List", required=False),
        ],
        outputList=[atomicMg.param("new_tab_id", types="Int")],
    )
    def wait_new_tab(
        browser_obj: Browser,
        opener_tab_id: int,
        timeout: float = 20,
        existing_tab_ids: list = _EMPTY_TAB_IDS,
    ) -> int:
        """等待原标签页打开的新标签页并返回其 ID，超时抛出 NEW_TAB_TIMEOUT。"""
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout < 0
        ):
            detail = f"等待时间必须是大于等于 0 的有限秒数！{timeout}"
            raise BaseException(INVALID_NEW_TAB_TIMEOUT, detail)
        if isinstance(opener_tab_id, bool) or not isinstance(opener_tab_id, int) or opener_tab_id <= 0:
            detail = f"原标签页 ID 必须是正整数！{opener_tab_id}"
            raise BaseException(INVALID_NEW_TAB_OPENER, detail)

        if existing_tab_ids is None:
            excluded_ids = []
        elif isinstance(existing_tab_ids, (list, tuple, set)):
            excluded_ids = []
            for tab_id in existing_tab_ids:
                if isinstance(tab_id, bool) or not isinstance(tab_id, int) or tab_id <= 0:
                    detail = f"已有标签页 ID 列表必须只包含正整数！{tab_id}"
                    raise BaseException(INVALID_NEW_TAB_EXISTING_IDS, detail)
                excluded_ids.append(tab_id)
        else:
            detail = f"已有标签页 ID 列表必须是整数列表！{existing_tab_ids}"
            raise BaseException(INVALID_NEW_TAB_EXISTING_IDS, detail)

        started = time.monotonic()
        deadline = started + timeout
        checked_tabs = 0
        last_error = None
        while True:
            try:
                raw_tabs = browser_obj.send_browser_extension(
                    browser_type=browser_obj.browser_type.value,
                    key="getAllTabs",
                    data={},
                )
                tabs = [tab for tab in (raw_tabs or []) if isinstance(tab, dict)]
                checked_tabs = len(tabs)
                last_error = None
                new_tab = _find_new_tab(tabs, opener_tab_id, excluded_ids)
                tab_id = _tab_id(new_tab) if new_tab else None
                if tab_id is not None:
                    duration = time.monotonic() - started
                    logger.info(
                        f"tab action=wait_new result=found tab_id={tab_id} "
                        f"url={new_tab.get('url') or ''} duration={duration:.3f}s"
                    )
                    return tab_id
            except Exception as exc:
                last_error = exc

            now = time.monotonic()
            if now >= deadline:
                break
            time.sleep(min(0.2, deadline - now))

        duration = time.monotonic() - started
        logger.info(
            f"tab action=wait_new result=timeout opener_tab_id={opener_tab_id} "
            f"tabs={checked_tabs} last_error={last_error} duration={duration:.3f}s"
        )
        detail = f"等待新标签页超时，原标签页={opener_tab_id}，超时={timeout}s"
        if last_error is not None:
            detail += f"，最后错误: {last_error}"
        raise BaseException(NEW_TAB_TIMEOUT, detail)

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def wait_web_load(browser_obj: Browser, timeout: float = 20) -> bool:
        """
        等待页面加载完成，直到超时或页面加载完成。
        """
        if timeout < 0:
            raise BaseException(
                PARAMETER_INVALID_FORMAT.format(timeout),
                f"等待时间不能小于0！{timeout}",
            )

        end = time.time() + timeout
        while time.time() < end:
            try:
                data = browser_obj.send_browser_extension(
                    browser_type=browser_obj.browser_type.value, key="loadComplete"
                )
                if data:
                    return True
            except Exception:
                pass
            time.sleep(0.3)
        return False

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def stop_web_load(browser_obj: Browser):
        """
        停止加载网页
        """
        browser_obj.send_browser_extension(browser_type=browser_obj.browser_type.value, key="stopLoad")

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def web_refresh(browser_obj: Browser):
        """
        刷新网页
        """
        browser_obj.send_browser_extension(browser_type=browser_obj.browser_type.value, key="reloadTab")

    @staticmethod
    @atomicMg.atomic("BrowserSoftware", inputList=[atomicMg.param("url", required=False)])
    def web_close(browser_obj: Browser, url: str = ""):
        """
        关闭网页
        """
        started = time.monotonic()
        browser_obj.send_browser_extension(
            browser_type=browser_obj.browser_type.value,
            key="closeTab",
            data={"url": url},
        )
        logger.info(f"tab action=close url={url} duration={time.monotonic() - started:.3f}s")

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param(
                "image_path",
                formType=AtomicFormTypeMeta(
                    type=AtomicFormType.INPUT_VARIABLE_PYTHON_FILE.value,
                    params={"file_type": "folder"},
                ),
            ),
        ],
        outputList=[
            atomicMg.param("web_screen", types="Str"),
        ],
    )
    def screenshot(
        browser_obj: Browser,
        shot_range: ScreenShotForShotRangeFlag = ScreenShotForShotRangeFlag.Visual,
        image_path: str = "",
        image_name: str = "",
        page_timeout: float = 10,
    ) -> str:
        """截图网页"""
        if not image_name.endswith((".png", ".jpg", ".jpeg")):
            image_name += ".jpg"
        dest_path = os.path.join(image_path, image_name)
        if shot_range == ScreenShotForShotRangeFlag.Visual:
            data = browser_obj.send_browser_extension(
                browser_type=browser_obj.browser_type.value,
                key="captureScreen",
                data={"": ""},
                timeout=page_timeout,
            )
        elif shot_range == ScreenShotForShotRangeFlag.All:
            data = browser_obj.send_browser_extension(
                browser_type=browser_obj.browser_type.value,
                key="capturePage",
                data={"": ""},
                timeout=page_timeout,
            )
        else:
            raise NotImplementedError()
        if data:
            data = data.replace("data:image/jpeg;base64,", "")
        else:
            raise Exception("插件返回数据为空")
        with open(dest_path, "wb") as f:
            f.write(base64.b64decode(data))
        return dest_path

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def browser_forward(
        browser_obj: Browser,
    ):
        """前进网页"""
        browser_obj.send_browser_extension(browser_type=browser_obj.browser_type.value, key="forward")

    @staticmethod
    @atomicMg.atomic("BrowserSoftware")
    def browser_back(
        browser_obj: Browser,
    ):
        """后退网页"""
        browser_obj.send_browser_extension(browser_type=browser_obj.browser_type.value, key="backward")

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param(
                "activate_window",
                formType=AtomicFormTypeMeta(type=AtomicFormType.CHECKBOX.value),
                level=AtomicLevel.ADVANCED,
                required=False,
            ),
        ],
        outputList=[
            atomicMg.param("browser_obj", types="Browser"),
        ],
    )
    def get_current_obj(
        browser_type: CommonForBrowserType = CommonForBrowserType.BTChrome,
        activate_window: bool = True,
    ) -> Browser:
        """获取当前浏览器对象；默认置顶并最大化，只读流程应显式关闭 activate_window。"""

        control = None
        open_timeout = 10
        while open_timeout >= 0:
            control = BrowserCore.get_browser_control(browser_type.value)
            if control:
                break
            time.sleep(1)
            open_timeout -= 1
        if not control:
            raise BaseException(BROWSER_OPEN_TIMEOUT, "打开浏览器超时")

        if activate_window:
            try:
                BrowserCore.browser_top_and_max(control)
            except Exception:
                pass

        browser = Browser()
        browser.browser_type = browser_type
        browser.browser_abs_path = ""
        browser.browser_control = control
        return browser

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        outputList=[
            atomicMg.param("get_url", types="Str"),
        ],
    )
    def get_current_url(browser_obj: Browser) -> str:
        """获取当前网页地址"""
        return browser_obj.get_url()

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        outputList=[
            atomicMg.param("get_page_title", types="Str"),
        ],
    )
    def get_current_title(browser_obj: Browser) -> str:
        """获取当前网页标题"""
        return browser_obj.get_title()

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        outputList=[
            atomicMg.param("get_tab_id", types="Int"),
        ],
    )
    def get_current_tab_id(browser_obj: Browser) -> int:
        """获取当前网页tabid"""
        started = time.monotonic()
        tab_id = browser_obj.get_tabid()
        logger.info(f"tab action=get_current_id tab_id={tab_id} duration={time.monotonic() - started:.3f}s")
        return tab_id

    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("custom_flag", required=False),
            atomicMg.param(
                "save_path",
                formType=AtomicFormTypeMeta(
                    type=AtomicFormType.INPUT_VARIABLE_PYTHON_FILE.value,
                    params={"file_type": "folder"},
                ),
            ),
            atomicMg.param(
                "simulate_flag",
                required=False,
                dynamics=[
                    DynamicsItem(
                        key="$this.simulate_flag.show",
                        expression=f"return $this.download_mode.value == '{DownloadModeForFlag.Click.value}'",
                    )
                ],
            ),
            atomicMg.param("is_wait", required=False),
            atomicMg.param(
                "time_out",
                required=False,
                dynamics=[
                    DynamicsItem(
                        key="$this.time_out.show",
                        expression="return $this.is_wait.value == true",
                    )
                ],
            ),
            atomicMg.param(
                "element_data",
                dynamics=[
                    DynamicsItem(
                        key="$this.element_data.show",
                        expression=f"return $this.download_mode.value == '{DownloadModeForFlag.Click.value}'",
                    )
                ],
            ),
            atomicMg.param(
                "link_str",
                dynamics=[
                    DynamicsItem(
                        key="$this.link_str.show",
                        expression=f"return $this.download_mode.value == '{DownloadModeForFlag.Link.value}'",
                    )
                ],
            ),
            atomicMg.param(
                "file_name",
                dynamics=[
                    DynamicsItem(
                        key="$this.file_name.show",
                        expression="return $this.custom_flag.value == true",
                    )
                ],
            ),
        ],
        outputList=[
            atomicMg.param("load_file", types="Str"),
        ],
    )
    def download_web_file(
        browser_obj: Browser,
        element_data: WebPick,
        download_mode: DownloadModeForFlag = DownloadModeForFlag.Click,
        link_str: str = "",
        save_path: str = "",
        custom_flag: bool = False,
        file_name: str = "",
        simulate_flag: bool = True,
        is_wait: bool = True,
        time_out: int = 60,
    ):
        """下载文件"""
        if download_mode == DownloadModeForFlag.Click:
            from astronverse.browser.browser_element import BrowserElement

            BrowserElement.click(
                browser_obj=browser_obj,
                element_data=element_data,
                simulate_flag=simulate_flag,
                assistive_key=ButtonForAssistiveKeyFlag.Nothing,
                button_type=ButtonForClickTypeFlag.Left,
                element_timeout=10,
            )
            dest_path = BrowserCore.download_window_operate(
                browser_type=browser_obj.browser_type,
                is_wait=is_wait,
                time_out=time_out,
                file_name=file_name,
                custom_flag=custom_flag,
                save_path=save_path,
            )
            return dest_path
        elif download_mode == DownloadModeForFlag.Link:
            file_path_arr = []
            if not (link_str and save_path):
                raise ValueError("请提供正确的url链接和文件存储路径")
            try:
                link_strs = literal_eval(link_str)
            except Exception:
                link_strs = [link_str]
            down_tag = []

            def download_from_req(file_name_out):
                for link_item in link_strs:
                    url_file = link_item.split("?")[0]
                    res = requests.get(link_item, timeout=300, allow_redirects=True, stream=True)
                    if res.status_code != 200:
                        raise requests.RequestException("请求的地址异常")
                    if not custom_flag:
                        file_name_out = url_file.split("/")[-1]
                    else:
                        file_name_out = file_name_out + "." + url_file.split("/")[-1].rsplit(".", 1)[-1]
                    file_path = os.path.join(save_path, file_name_out)
                    file_path_arr.append(file_path)
                    with open(file_path, "wb") as f:
                        for chunk in res.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)
                down_tag.append(1)

            if is_wait:
                if time_out == 0 or time_out == "":
                    download_from_req(file_name)
                else:
                    threading.Thread(target=download_from_req, args=(file_name,)).start()
                    try:
                        wait_time_download = int(time_out)
                    except Exception:
                        wait_time_download = 60
                    while wait_time_download > 0:
                        wait_time_download = wait_time_download - 3
                        if len(down_tag) > 0:
                            break
                        time.sleep(3)
                    # 需要确定好链接下载是多个还是单个
                    # if wait_time_download<=0 and not os.path.exists(file_name):
                    #     raise Exception("等待下载完成超时")
                return file_path_arr
            else:
                threading.Thread(target=download_from_req, args=(file_name,)).start()
                return save_path

    # 上传文件逻辑
    @staticmethod
    @atomicMg.atomic(
        "BrowserSoftware",
        inputList=[
            atomicMg.param("simulate_flag", required=False),
            atomicMg.param(
                "upload_path",
                formType=AtomicFormTypeMeta(
                    type=AtomicFormType.INPUT_VARIABLE_PYTHON_FILE.value,
                    params={"file_type": "file"},
                ),
            ),
        ],
        outputList=[
            atomicMg.param("download_file", types="Str"),
        ],
    )
    def upload_web_file(
        browser_obj: Browser,
        element_data: WebPick = None,
        upload_path: str = "",
        simulate_flag: bool = True,
    ):
        """上传文件"""

        from astronverse.browser.browser_element import BrowserElement

        BrowserElement.click(
            browser_obj=browser_obj,
            element_data=element_data,
            simulate_flag=simulate_flag,
            assistive_key=ButtonForAssistiveKeyFlag.Nothing,
            button_type=ButtonForClickTypeFlag.Left,
            element_timeout=10,
        )
        BrowserCore.upload_window_operate(browser_type=browser_obj.browser_type, upload_path=upload_path)
