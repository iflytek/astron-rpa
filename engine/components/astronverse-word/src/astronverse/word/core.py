import os
import re
import tempfile
from abc import ABC
from contextlib import contextmanager
from functools import wraps

from astronverse.word import FileExistenceType
from astronverse.word.error import *
from astronverse.word.error import FILE_OVERWRITE_ERROR_FORMAT, FILE_RESTORE_ERROR_FORMAT


class IDocumentCore(ABC):
    @staticmethod
    def validate_path(param_name):
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                # 通过参数名称获取参数值
                path = kwargs.get(param_name)

                # 如果参数值不存在，抛出异常
                if not os.path.exists(path):
                    raise ValueError(f"{param_name} 路径不存在")

                if not (path.endswith(".docx") or path.endswith(".doc") or path.endswith(".wps")):
                    raise ValueError(f"{param_name} 路径必须是.docx 或.doc或.wps 结尾")
                # 如果校验通过，调用原函数
                return func(*args, **kwargs)

            return wrapper

        return decorator

    # 判断是否为正整数，并将浮点数化为整型
    @staticmethod
    def are_positive_integers(*values):
        for value in values:
            if isinstance(value, float):
                value = int(value)
            if not isinstance(value, int):
                return False
            if value <= 0:
                return False
        return True

    @staticmethod
    def _extract_table_content(table):
        # 提取表格内容并返回为列表，同时清理不可见字符
        table_content = []
        row_count = 1
        while row_count <= table.Rows.Count:
            row = table.Rows(row_count)
            cell_count = 1
            row_content = []
            while cell_count <= row.Cells.Count:
                cell = row.Cells(cell_count)
                cell_text = re.sub(r"[\x00-\x1F\x7F]", "", cell.Range.Text).strip()
                row_content.append(cell_text)
                cell_count += 1
            table_content.append(row_content)
            row_count += 1
        return table_content

    @staticmethod
    def check_file_in_path(file_path, file_name):
        # 检查文件路径是否存在
        if not os.path.exists(file_path):
            raise BaseException(
                DOCUMENT_PATH_ERROR_FORMAT.format(file_path),
                "填写的路径有误，请输入正确的路径！",
            )

        full_file_path = os.path.join(file_path, file_name)
        # 检查指定文件名是否在文件路径中
        if os.path.exists(full_file_path):
            return True

        return False

    @staticmethod
    @contextmanager
    def keep_until_saved(file_path):
        """把已存在的文件先挪到同目录的备份，保存成功后删除备份，保存失败则原样还原。

        文件被占用时挪不动，原文件保持不变并抛出可读的错误。
        """
        if not os.path.exists(file_path):
            yield
            return

        fd, backup_path = tempfile.mkstemp(
            dir=os.path.dirname(file_path), prefix=os.path.basename(file_path) + ".", suffix=".bak"
        )
        os.close(fd)
        try:
            os.replace(file_path, backup_path)
        except OSError as e:
            os.remove(backup_path)
            raise BaseException(
                FILE_OVERWRITE_ERROR_FORMAT.format(file_path),
                f"无法覆盖已存在的文件：{e}",
            ) from e

        try:
            yield
        except Exception as save_error:
            try:
                os.replace(backup_path, file_path)
            except OSError as restore_error:
                # 目标仍被占用、还原不了：原件只剩备份，告诉用户去哪里找
                raise BaseException(
                    FILE_RESTORE_ERROR_FORMAT.format(backup_path),
                    f"保存失败且无法还原原文件：{restore_error}",
                ) from save_error
            raise
        os.remove(backup_path)

    @staticmethod
    def handle_existence(file_path, exist_type):
        # 文件存在时的处理方式
        if exist_type == FileExistenceType.OVERWRITE:
            # 旧文件在保存时由 keep_until_saved 替换
            return file_path
        elif exist_type == FileExistenceType.RENAME:
            if os.path.exists(file_path):
                full_file_name = os.path.basename(file_path)
                file_name, file_ext = os.path.splitext(full_file_name)
                count = 1
                while True:
                    new_full_file_name = f"{file_name}_{count}{file_ext}"
                    new_file_path = os.path.join(os.path.dirname(file_path), new_full_file_name)
                    if os.path.exists(new_file_path):
                        count += 1
                    else:
                        return new_file_path
            return file_path
        elif exist_type == FileExistenceType.CANCEL:
            if os.path.exists(file_path):
                return ""
            else:
                return file_path
