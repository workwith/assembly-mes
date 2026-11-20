from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import unquote
from xml.etree.ElementTree import Element, ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from PIL import Image, UnidentifiedImageError

from .schemas import Issue

MAX_UPLOAD = 50 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_IMAGE = 16 * 1024 * 1024
MAX_PIXELS = 20_000_000
CELL = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})$")
DISPIMG = re.compile(r'\bDISPIMG\s*\(\s*"([^"]+)"\s*[,;)]', re.IGNORECASE)
IMAGE_FORMULA = re.compile(r"\b(?:DISPIMG|IMAGE)\s*\(", re.IGNORECASE)
IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif", "WEBP": "image/webp"}


class WorkbookError(ValueError):
    pass


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def elements(node: Element, name: str):
    return (child for child in node.iter() if local(child.tag) == name)


def first(node: Element, name: str) -> Element | None:
    return next(elements(node, name), None)


def attribute(node: Element, name: str) -> str | None:
    return next((value for key, value in node.attrib.items() if local(key) == name), None)


def rich_text(node: Element) -> str:
    parts = []
    for child in node:
        if local(child.tag) == "t":
            parts.append(child.text or "")
        if local(child.tag) == "r":
            parts.extend(part.text or "" for part in elements(child, "t"))
    return "".join(parts)


def column_name(number: int) -> str:
    result = ""
    while number:
        number, digit = divmod(number - 1, 26)
        result = chr(65 + digit) + result
    return result


@dataclass
class Cell:
    address: str
    value: str
    formula: str = ""
    value_metadata: bool = False

    @property
    def column(self) -> str:
        return CELL.fullmatch(self.address).group(1)


@dataclass(frozen=True)
class Picture:
    cell: str
    row: int
    filename: str
    content_type: str
    digest: str
    content: bytes


@dataclass
class Sheet:
    rows: dict[int, dict[str, Cell]]
    pictures: list[Picture]
    issues: list[Issue]
    image_references: int


class Workbook:
    def __init__(self, archive: ZipFile):
        self.archive = archive
        infos = archive.infolist()
        if len(infos) > 10000 or sum(info.file_size for info in infos) > MAX_EXPANDED:
            raise WorkbookError("工作簿解压后超过处理上限。")
        self.names = set(archive.namelist())
        if len(self.names) != len(infos):
            raise WorkbookError("工作簿含重复的内部文件路径。")
        root_rels = self.relationships("")
        self.book_path = next((path for kind, path in root_rels.values()
                               if kind.lower() == "officedocument" and path), "xl/workbook.xml")
        self.book_rels = self.relationships(self.book_path)
        book = self.xml(self.book_path)
        self.sheets = {}
        for entry in elements(book, "sheet"):
            kind, part = self.book_rels.get(attribute(entry, "id"), ("", None))
            if kind == "worksheet" and part:
                self.sheets[entry.get("name")] = part
        if not self.sheets:
            raise WorkbookError("工作簿没有可读取的工作表。")

    def xml(self, path: str) -> Element:
        return fromstring(self.archive.read(path))

    def relationships(self, part: str) -> dict[str, tuple[str, str | None]]:
        parent, name = posixpath.split(part)
        path = posixpath.join(parent, "_rels", f"{name}.rels")
        if path not in self.names:
            return {}
        result = {}
        for relation in elements(self.xml(path), "Relationship"):
            target = unquote(relation.get("Target", ""))
            if (not target or relation.get("TargetMode", "").lower() == "external"
                    or ":" in target or "\\" in target):
                resolved = None
            else:
                resolved = posixpath.normpath(target.lstrip("/") if target.startswith("/")
                                               else posixpath.join(parent, target))
                if resolved.startswith("../") or resolved == "..":
                    resolved = None
            result[relation.get("Id")] = (relation.get("Type", "").rsplit("/", 1)[-1], resolved)
        return result

    def cell_images(self) -> dict[str, str | None]:
        parts = {part for kind, part in self.book_rels.values()
                 if kind.lower() == "cellimage" and part}
        parts.update(path for path in self.names if posixpath.basename(path).lower() == "cellimages.xml")
        result = {}
        for part in sorted(parts):
            rels = self.relationships(part)
            for picture in elements(self.xml(part), "pic"):
                name, blip = first(picture, "cNvPr"), first(picture, "blip")
                if name is None or not name.get("name"):
                    continue
                key = name.get("name")
                kind, target = rels.get(attribute(blip, "embed"), ("", None)) if blip is not None else ("", None)
                result[key] = target if key not in result and kind == "image" else None
        return result

    def shared_strings(self) -> list[str]:
        path = next((part for kind, part in self.book_rels.values() if kind == "sharedStrings"), None)
        return [rich_text(node) for node in elements(self.xml(path), "si")] if path else []

    def grid(self, root: Element) -> dict[int, dict[str, Cell]]:
        shared = self.shared_strings()
        result = {}
        count = 0
        data = first(root, "sheetData")
        if data is None:
            return result
        for cell in elements(data, "c"):
            match = CELL.fullmatch(cell.get("r", ""))
            if not match:
                raise WorkbookError("工作表含无效的单元格坐标。")
            col, row = match.group(1), int(match.group(2))
            value_el, formula_el, inline_el = first(cell, "v"), first(cell, "f"), first(cell, "is")
            value = (value_el.text or "") if value_el is not None else ""
            if cell.get("t") == "s" and value:
                index = int(value)
                if index < 0:
                    raise WorkbookError("工作表含无效的共享文本索引。")
                value = shared[index]
            if inline_el is not None:
                value = rich_text(inline_el)
            formula = (formula_el.text or "") if formula_el is not None else ""
            has_metadata = cell.get("vm") is not None
            if value or formula or has_metadata:
                result.setdefault(row, {})[col] = Cell(match.group(), value, formula, has_metadata)
                count += 1
                if count > 250_000:
                    raise WorkbookError("工作表的非空单元格超过 250,000 个。")
        return result

    def read_sheet(self, name: str) -> Sheet:
        part = self.sheets.get(name)
        if not part:
            raise WorkbookError("未找到指定工作表。")
        root = self.xml(part)
        grid = self.grid(root)
        pictures: list[Picture] = []
        issues: list[Issue] = []
        references = 0
        decoded: dict[str, tuple[str, bytes, str] | None] = {}
        image_parts = None

        def add(cell: str | None, target: str | None, code: str, reason: str) -> None:
            nonlocal references
            references += 1
            row = int(CELL.fullmatch(cell).group(2)) if cell else None
            payload = None
            if target and row:
                if target not in decoded:
                    decoded[target] = self.decode_image(target)
                payload = decoded[target]
            if payload is None:
                issues.append(Issue(severity="warning", code=code, message=reason, row=row, cell=cell))
                return
            content_type, content, digest = payload
            pictures.append(Picture(cell, row, PurePosixPath(target).name, content_type, digest, content))

        for row in grid.values():
            for cell in row.values():
                expression = cell.formula or cell.value
                if not (IMAGE_FORMULA.search(expression) or cell.value_metadata):
                    continue
                matches = list(DISPIMG.finditer(expression))
                if not matches:
                    add(cell.address, None, "UNSUPPORTED_CELL_IMAGE", "单元格图片类型或引用无法解析。")
                    continue
                if image_parts is None:
                    try:
                        image_parts = self.cell_images()
                    except (KeyError, ParseError, DefusedXmlException):
                        image_parts = {}
                for match in matches:
                    image_id = match.group(1)
                    add(cell.address, image_parts.get(image_id), "DISPIMG_UNRESOLVED",
                        f"图片 {image_id[:120]} 缺少关系、文件或有效图片数据。")
        sheet_rels = self.relationships(part)
        for drawing in list(elements(root, "drawing")) + list(elements(root, "legacyDrawing")):
            kind, drawing_part = sheet_rels.get(attribute(drawing, "id"), ("", None))
            if kind != "drawing" or not drawing_part or drawing_part not in self.names:
                add(None, None, "DRAWING_UNRESOLVED", "嵌入图形的关系或格式无法解析。")
                continue
            try:
                draw = self.xml(drawing_part)
                rels = self.relationships(drawing_part)
            except (KeyError, ParseError, DefusedXmlException):
                add(None, None, "DRAWING_UNRESOLVED", "嵌入图形的 XML 或关系文件无法解析。")
                continue
            for anchor in draw:
                origin = first(anchor, "from")
                cell = None
                if origin is not None:
                    try:
                        row = int(first(origin, "row").text)
                        col = int(first(origin, "col").text)
                        if 0 <= row < 1048576 and 0 <= col < 16384:
                            cell = f"{column_name(col + 1)}{row + 1}"
                    except (AttributeError, TypeError, ValueError):
                        pass
                pictures_in_anchor = list(elements(anchor, "pic"))
                unmatched = sum(1 for _ in elements(anchor, "blip")) - sum(
                    first(pic, "blip") is not None for pic in pictures_in_anchor
                )
                for _ in range(max(0, unmatched)):
                    add(cell, None, "UNSUPPORTED_DRAWING_IMAGE", "图片嵌在不支持的绘图对象中。")
                for pic in pictures_in_anchor:
                    blip = first(pic, "blip")
                    kind, path = rels.get(attribute(blip, "embed"), ("", None)) if blip is not None else ("", None)
                    add(cell, path if kind == "image" else None, "DRAWING_IMAGE_UNRESOLVED",
                        "嵌入图片缺少有效锚点、关系、文件或图片数据。")
        return Sheet(grid, pictures, issues, references)

    def decode_image(self, path: str) -> tuple[str, bytes, str] | None:
        try:
            member = self.archive.getinfo(path)
            if member.file_size > MAX_IMAGE:
                return None
            content = self.archive.read(member)
            with Image.open(BytesIO(content)) as image:
                content_type = IMAGE_TYPES.get(image.format)
                if not content_type or image.width * image.height > MAX_PIXELS:
                    return None
                image.verify()
            with Image.open(BytesIO(content)) as image:
                image.load()
            return content_type, content, sha256(content).hexdigest()
        except (KeyError, OSError, ValueError, SyntaxError, BadZipFile,
                UnidentifiedImageError, Image.DecompressionBombError, RuntimeError, NotImplementedError):
            return None


@contextmanager
def open_workbook(content: bytes):
    if len(content) > MAX_UPLOAD:
        raise WorkbookError("上传文件超过 50 MiB。")
    try:
        with ZipFile(BytesIO(content)) as archive:
            yield Workbook(archive)
    except WorkbookError:
        raise
    except (BadZipFile, KeyError, IndexError, ParseError, DefusedXmlException,
            UnicodeError, RuntimeError, NotImplementedError, ValueError) as exc:
        raise WorkbookError("无法读取 Excel 工作簿或内部文件已损坏。") from exc
