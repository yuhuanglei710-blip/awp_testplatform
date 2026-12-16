"""命名 SQL 模板的离线参数渲染。"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import List, Mapping, Optional

PARAMETER_DECLARATION = re.compile(
    r"(?im)(^|;)(\s*)(?:(SET)(\s+))?"
    r"@([A-Za-z_][A-Za-z0-9_]*)(\s*:?=\s*)"
    r"(xxx\b|null\b|true\b|false\b|-?\d+(?:\.\d+)?\b|'(?:''|\\.|[^'])*')(?=\s*;)",
)


@dataclass(frozen=True)
class SqlTemplate:
    """一条可复用的功能数据 SQL 模板。"""

    template_id: str
    title: str
    sql: str

    @classmethod
    def from_mapping(cls, value: object) -> "SqlTemplate | None":
        if not isinstance(value, dict):
            return None
        template_id = str(value.get("template_id", "")).strip()
        title = str(value.get("title", "")).strip()
        sql = str(value.get("sql", "")).strip()
        if not template_id or not title or not sql:
            return None
        return cls(template_id, title, sql)


def template_parameter_names(template: SqlTemplate) -> List[str]:
    """按声明首次出现的顺序返回 SQL 模板参数名。"""
    names: List[str] = []
    known_names: set[str] = set()
    for match in PARAMETER_DECLARATION.finditer(template.sql):
        name = match.group(5)
        normalized = name.casefold()
        if normalized not in known_names:
            known_names.add(normalized)
            names.append(name)
    return names


SCENARIO_CHOICES = re.compile(
    r"(?i)@scenario\s+IN\s*\(\s*('[A-Za-z][A-Za-z0-9_]*'(?:\s*,\s*'[A-Za-z][A-Za-z0-9_]*')*)\s*\)"
)


def template_parameters(template: SqlTemplate) -> List[dict[str, str | list[str]]]:
    """Return editable literal SET assignments and their existing values."""
    found: List[dict[str, str | list[str]]] = []
    seen: set[str] = set()
    for match in PARAMETER_DECLARATION.finditer(template.sql):
        name = match.group(5)
        if name.casefold() in seen:
            continue
        seen.add(name.casefold())
        value = match.group(7)
        if value.casefold() == "xxx":
            value = ""
        elif value.startswith("'"):
            value = value[1:-1].replace("''", "'").replace("\\'", "'")
        spec = {"name": name, "default": value}
        if name.casefold() == "scenario":
            choices = SCENARIO_CHOICES.search(template.sql)
            if choices:
                spec["options"] = list(dict.fromkeys(re.findall(r"'([^']+)'", choices[1])))
        found.append(spec)
    return found


def parse_runtime_parameter(value: str) -> object:
    """把界面文本解析为常用 SQL 参数类型，普通文本保持为字符串。"""
    normalized = value.strip()
    if not normalized:
        raise ValueError("参数值不能为空")
    if normalized.casefold() == "null":
        return None
    if normalized.casefold() == "true":
        return True
    if normalized.casefold() == "false":
        return False
    try:
        parsed = json.loads(normalized)
    except json.JSONDecodeError:
        return normalized
    if isinstance(parsed, (dict, list)):
        return normalized
    return parsed


def _sql_literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        if not math.isfinite(float(value)):
            raise ValueError("SQL 参数不能是无穷大或 NaN")
        return str(value)
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = str(value)
    escaped = (
        text.replace("\\", "\\\\")
        .replace("'", "''")
        .replace("\0", "\\0")
        .replace("\r", "\\r")
        .replace("\n", "\\n")
    )
    return f"'{escaped}'"


def render_sql_template(
    template: SqlTemplate,
    user_id: Optional[int] = None,
    parameters: Optional[Mapping[str, object]] = None,
) -> str:
    """把 @参数名=xxx 声明替换为安全的 MySQL SET 语句。"""
    values = {
        str(name).casefold(): value
        for name, value in (parameters or {}).items()
    }
    if user_id is not None:
        values["userid"] = user_id
        values["uid"] = user_id

    missing: List[str] = []

    def replace_declaration(match: re.Match[str]) -> str:
        name = match.group(5)
        normalized_name = name.casefold()
        if normalized_name not in values:
            missing.append(name)
            return match.group(0)
        value = values[normalized_name]
        if normalized_name in {"uid", "userid"}:
            if isinstance(value, bool):
                raise ValueError("User ID 必须是大于 0 的整数")
            try:
                value = int(str(value).replace(",", "").strip())
            except (TypeError, ValueError) as error:
                raise ValueError("User ID 必须是大于 0 的整数") from error
            if value <= 0:
                raise ValueError("User ID 必须是大于 0 的整数")
        set_keyword = (
            f"{match.group(3)}{match.group(4)}"
            if match.group(3)
            else "SET "
        )
        return (
            f"{match.group(1)}{match.group(2)}{set_keyword}"
            f"@{name}{match.group(6)}{_sql_literal(value)}"
        )

    rendered = PARAMETER_DECLARATION.sub(replace_declaration, template.sql)
    if missing:
        raise ValueError(f"缺少 SQL 参数：{', '.join(dict.fromkeys(missing))}")
    if not template_parameter_names(template):
        raise ValueError("SQL 中未找到 @参数名=xxx 声明")
    return rendered
