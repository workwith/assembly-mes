from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

from .schemas import ImportReport, Issue, Mapping
from .workbook import Picture, WorkbookError, open_workbook

MAX_NODES = 10_000
MAX_LEVEL = 63
NUMBER = re.compile(r"^[+]?(?:[0-9]{1,24}(?:\.[0-9]{0,24})?|\.[0-9]{1,24})(?:[eE][+-]?[0-9]{1,3})?$")
SCALE = Decimal("0.000001")
QUANTITY_LIMIT = Decimal("1e18")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass
class Part:
    row: int
    position: str
    material_key: str
    name: str
    code: str | None
    specification: str | None
    material_grade: str | None
    unit: str
    quantity: Decimal
    source_total: Decimal | None
    instruction: str | None
    source_cells: dict[str, str]
    explicit_parent: str | None
    parent: str | None = None
    level: int = 0
    cumulative: Decimal = Decimal(0)
    pictures: list[Picture] = field(default_factory=list)


@dataclass
class ImportData:
    nodes: list[Part]
    report: ImportReport


def positive(raw: str) -> Decimal:
    if not NUMBER.fullmatch(raw):
        raise ValueError
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError from exc
    if value <= 0 or value >= QUANTITY_LIMIT or value != value.quantize(SCALE):
        raise ValueError
    return value if value.as_tuple().exponent >= -6 else value.quantize(SCALE)


def material_identity(code: str, reference: str, name: str, specification: str, unit: str) -> str:
    if code:
        values = ("code", code.casefold())
    elif reference:
        values = ("key", reference.casefold())
    else:
        values = ("description", name.casefold(), specification.casefold(), unit.casefold())
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def parse_import(content: bytes, mapping: Mapping) -> ImportData:
    with open_workbook(content) as workbook:
        sheet = workbook.read_sheet(mapping.sheet)
    if mapping.craftsman:
        header = sheet.rows.get(mapping.header_row, {})
        for col, label in {"H": "$文件名", "J": "$数量小计", "U": "$本级别数量", "AG": "$配置名"}.items():
            if col not in header or header[col].value.strip() != label:
                raise WorkbookError(f"大国工匠级别表缺少 {col} 列 {label}")
    rows = sorted(row for row in sheet.rows if row > mapping.header_row)
    if len(rows) > MAX_NODES:
        raise WorkbookError(f"BOM 工作表最多接受 {MAX_NODES} 行数据。")
    issues = [item.model_copy(update={"sheet": mapping.sheet}) for item in sheet.issues]
    columns = mapping.columns
    by_position: dict[str, Part] = {}
    stack: list[Part] = []

    def issue(severity, code: str, message: str, row: int | None = None, col: str | None = None):
        issues.append(Issue(severity=severity, code=code, message=message, row=row,
                            cell=f"{col}{row}" if col and row else None, sheet=mapping.sheet))

    mapped_cols = mapping.columns.model_dump(exclude={"material_grade"})
    if columns.name == "S":
        mapped_cols.pop("fallback_name")
    used_columns = {c for c in mapped_cols.values() if c} | set(mapping.marker_columns)
    required_cols = {c for key, c in mapped_cols.items() if c and (key, c) not in {("name", "S"), ("code", "R")}}
    required_cols.update(mapping.marker_columns)
    workbook_key = hashlib.sha256(content).hexdigest() if mapping.craftsman or columns.code == "R" else None
    real_cols = {c for row in sheet.rows.values() for c in row}
    for column in sorted(required_cols - real_cols):
        issue("error", "MISSING_COLUMN", f"映射列 {column} 在该工作表中没有数据。")

    for row in rows:
        source = sheet.rows[row]

        def get(column: str | None) -> str:
            cell = source.get(column)
            return cell.value.strip() if cell else ""

        if not any(get(col) for col in used_columns):
            continue

        starting_errors = len(issues)
        name = get(columns.name)
        if not name and columns.name != "S":
            name = get(columns.fallback_name)
        if (not name and columns.name != "S") or len(name) > 1000 or CONTROL.search(name):
            issue("error", "INVALID_NAME", "物料名称缺失或格式无效。", row, columns.name)
        code = get(columns.code)
        level = 0
        parent = None
        if mapping.hierarchy != "parent":
            if mapping.hierarchy == "markers":
                markers = [index for index, col in enumerate(mapping.marker_columns) if get(col)]
                level = markers[0] if len(markers) == 1 else -1
            else:
                raw = get(columns.level)
                level = int(raw) - mapping.base_level if re.fullmatch(r"[0-9]{1,3}", raw) else -1
            if not 0 <= level <= MAX_LEVEL:
                issue("error", "INVALID_LEVEL", "层级无效。请检查层级值或该行的标记列。", row, columns.level)
                stack.clear()
                continue
            del stack[level:]
            if level > len(stack):
                issue("error", "PARENT_LEVEL_MISSING", "层级跳跃或上一级行无效。", row, columns.level)
                continue
            parent = stack[-1].position if stack else None

        position = get(columns.position) if columns.position else f"row:{row}"
        if not position or len(position) > 1000 or CONTROL.search(position):
            issue("error", "INVALID_POSITION", "缺少有效的安装位置键。", row, columns.position)
        elif position in by_position:
            issue("error", "DUPLICATE_POSITION", f"安装位置 {position[:120]} 已存在。", row, columns.position)
        unit = get(columns.unit) or mapping.default_unit or ""
        if (not unit or len(unit) > 40 or CONTROL.search(unit)
                or mapping.allowed_units and unit not in mapping.allowed_units):
            issue("error", "INVALID_UNIT", "单位缺失、格式无效或不在允许列表。", row, columns.unit)
        try:
            quantity = positive(get(columns.quantity))
        except ValueError:
            quantity = Decimal(0)
            issue("error", "INVALID_QUANTITY", "数量必须为正数，最多 18 位整数和 6 位小数。", row, columns.quantity)
        if starting_errors != len(issues):
            continue
        source_total_raw = get(columns.source_total)
        source_total = None
        if source_total_raw:
            try:
                source_total = positive(source_total_raw)
            except ValueError:
                issue("warning", "INVALID_SOURCE_TOTAL", "原表总量无法作为有效数量核对。", row, columns.source_total)
        specification = get(columns.specification)
        if mapping.craftsman:
            filename, config, drawing = get("H"), get("AG"), get("N")
            if not re.fullmatch(r"(?=.*[0-9])[\w.-]{3,}", drawing):
                drawing = ""
            match = re.match(r"^([^\s_]+-[^\s_]*\d)[_\s]+(.+)$", filename)
            code = drawing or (match[1] if match else "")
            name = (match[2] if match else filename) or name or get("O")
            if not name or len(name) > 1000 or CONTROL.search(name):
                issue("error", "INVALID_FILENAME", "请检查零件名称及文件名。", row, "H")
            if not code:
                issue("warning", "CHECK_DRAWING", "无可靠图号，按源文件和配置区分，请核对。", row, "H")
            if not config:
                issue("warning", "CHECK_CONFIG", "缺少配置，按位置独立处理。", row, "AG")
            source_key = code or (workbook_key, get("T"))
            if not (code or get("T")) or not config:
                source_key = (workbook_key, position)
            identity = hashlib.sha256(json.dumps(
                ["craftsman", source_key, config, specification, get(columns.material_grade), unit]
            ).encode()).hexdigest()
            specification = " · ".join(filter(None, (config, specification)))
        elif workbook_key and not code:
            identity = hashlib.sha256(json.dumps(("uncoded-position", workbook_key, mapping.sheet, position),
                                         ensure_ascii=False).encode()).hexdigest()
        else:
            identity = material_identity(code, get(columns.material_key), name, specification, unit)
        part = Part(
            row, position, identity,
            name, code or None, specification or None, get(columns.material_grade) or None, unit, quantity, source_total,
            get(columns.instruction) or None,
            {col: f"={cell.formula}" if cell.formula else cell.value for col, cell in source.items()},
            get(columns.parent) or None, parent, level,
        )
        by_position[position] = part
        if mapping.hierarchy != "parent":
            stack.append(part)

    if mapping.hierarchy == "parent":
        children = defaultdict(list)
        pending = deque()
        for node in by_position.values():
            if node.explicit_parent:
                node.parent = node.explicit_parent
                children[node.parent].append(node)
                if node.parent not in by_position:
                    issue("error", "PARENT_NOT_FOUND", "指定父位置在数据中不存在。", node.row, columns.parent)
            else:
                pending.append(node)
        nodes = []
        linked = set()
        while pending:
            node = pending.popleft()
            linked.add(node.position)
            if node.level > MAX_LEVEL:
                issue("error", "INVALID_LEVEL", "树的深度超过 64 层。", node.row, columns.parent)
            else:
                nodes.append(node)
            for child in children[node.position]:
                child.level = node.level + 1
                pending.append(child)
        for node in by_position.values():
            if node.position not in linked and node.parent in by_position:
                issue("error", "UNREACHABLE_PARENT", "父链无有效根节点，可能存在循环或孤立父级。", node.row, columns.parent)
    else:
        nodes = list(by_position.values())

    if not nodes:
        issue("error", "EMPTY_BOM", "当前映射没有生成有效 BOM 节点。")
    record_by_row = {part.row: part for part in nodes}
    with localcontext() as ctx:
        ctx.prec = 1600
        for part in nodes:
            parent = by_position.get(part.parent)
            part.cumulative = parent.cumulative * part.quantity if parent else part.quantity
            if mapping.craftsman:
                try:
                    subtotal = Decimal(sheet.rows[part.row]["J"].value.strip())
                    if not subtotal.is_finite() or subtotal != part.cumulative:
                        raise ValueError
                except (KeyError, InvalidOperation, ValueError):
                    issue("error", "SUBTOTAL_MISMATCH", f"数量小计缺失或与父链计算值 {part.cumulative:f} 不符。", part.row, "J")
            elif part.source_total is not None and part.source_total != part.cumulative:
                issue("warning", "SOURCE_TOTAL_MISMATCH",
                      f"原表总量 {part.source_total:f}，按父链计算为 {part.cumulative:f}。", part.row, columns.source_total)

    for picture in sheet.pictures:
        node = record_by_row.get(picture.row)
        if node is None:
            issues.append(Issue(severity="warning", code="IMAGE_ROW_UNMAPPED",
                                message="图片所在行没有可关联的 BOM 节点。", row=picture.row, cell=picture.cell))
        else:
            node.pictures.append(picture)
    attached = [picture for node in nodes for picture in node.pictures]
    materials = {node.material_key for node in nodes}
    levels = Counter(node.level for node in nodes)
    errors = sum(entry.severity == "error" for entry in issues)
    return ImportData(nodes, ImportReport(
        node_count=len(nodes), level_counts=dict(sorted(levels.items())), material_count=len(materials),
        repeated_positions=len(nodes) - len(materials), image_references=sheet.image_references,
        images_mapped=len(attached), images_failed=sheet.image_references - len(attached),
        unique_images=len({pic.digest for pic in attached}), error_count=errors,
        warning_count=len(issues) - errors, issues=issues,
    ))
