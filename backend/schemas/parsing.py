"""Immutable parser output and JSON-compatible evidence locators."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, StringConstraints, model_validator

from backend.ai.contracts import Region
from backend.core.file_formats import FileType

Label = Annotated[str, StringConstraints(pattern=r"\S", max_length=255)]
UnitScore = Annotated[float, Field(ge=0, le=1)]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, allow_inf_nan=False, hide_input_in_errors=True,
    )


class Geometry(Record):
    region: Region
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    unit: Literal["px", "pt", "emu"]
    rotation: Literal[0, 90, 180, 270] = 0
    # Optional source-to-normalized affine matrix in a,b,c,d,e,f order.
    transform: tuple[float, float, float, float, float, float] | None = None


class Page(Record):
    kind: Literal["page"]
    page: PositiveInt
    geometry: Geometry | None = None


class Slide(Record):
    kind: Literal["slide"]
    slide: PositiveInt
    shape_id: PositiveInt | None = None
    paragraph: PositiveInt | None = None
    notes: bool = False
    geometry: Geometry | None = None


class Word(Record):
    kind: Literal["word"]
    section: PositiveInt
    part: Literal["body", "header", "footer"] = "body"
    variant: Literal["default", "first", "even"] = "default"
    paragraph: PositiveInt | None = None
    table: PositiveInt | None = None
    headings: tuple[Label, ...] = ()


class Sheet(Record):
    kind: Literal["sheet"]
    sheet: Label
    address: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]{0,6}(:[A-Z]{1,3}[1-9][0-9]{0,6})?$")
    hidden: bool = False
    row_hidden: bool = False
    column_hidden: bool = False

    @model_validator(mode="after")
    def valid_range(self) -> Self:
        from openpyxl.utils.cell import range_boundaries

        left, top, right, bottom = range_boundaries(self.address)
        if not (left <= right <= 16384 and top <= bottom <= 1048576):
            raise ValueError("Invalid worksheet range.")
        return self


class LineSpan(Record):
    first: PositiveInt
    last: PositiveInt

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.last < self.first:
            raise ValueError("Reversed line span.")
        return self


class Lines(LineSpan):
    kind: Literal["lines"]


class CsvRecord(LineSpan):
    kind: Literal["csv"]
    record: PositiveInt
    column: PositiveInt | None = None


class Frame(Record):
    kind: Literal["frame"]
    frame: PositiveInt
    geometry: Geometry | None = None


Location = Annotated[Page | Slide | Word | Sheet | Lines | CsvRecord | Frame,
                     Field(discriminator="kind")]

LOCATIONS = {
    "pdf": "page", "docx": "word", "xlsx": "sheet", "pptx": "slide",
    "txt": "lines", "csv": "csv", "png": "frame", "jpg": "frame",
    "jpeg": "frame", "tif": "frame", "tiff": "frame",
}


class Cell(Record):
    row: PositiveInt
    column: PositiveInt
    row_span: PositiveInt = 1
    column_span: PositiveInt = 1
    text: str = Field(repr=False)
    location: Location
    header: bool = False
    value_type: Label | None = None
    number_format: str | None = None
    formula: str | None = Field(default=None, repr=False)
    cached_value: str | None = Field(default=None, repr=False)


class Extraction(Record):
    method: Literal["native", "ocr", "vision"]
    engine: Label
    version: Label
    confidence: UnitScore | None = None
    raw_confidence: float | None = None
    languages: tuple[Label, ...] = ()
    render_scale: float | None = Field(default=None, gt=0)
    preprocessing: tuple[Label, ...] = ()


class Block(Record):
    block_id: Label
    order: PositiveInt
    kind: Literal["heading", "paragraph", "table", "image", "diagram", "blank"]
    location: Location
    extraction: Extraction
    text: str | None = Field(default=None, repr=False)
    cells: tuple[Cell, ...] = ()

    @model_validator(mode="after")
    def content(self) -> Self:
        if (self.kind == "table") != bool(self.cells):
            raise ValueError("Only tables require cells.")
        if self.kind in ("heading", "paragraph") and not (self.text or "").strip():
            raise ValueError("Text block requires original text.")
        if self.kind == "blank" and self.text is not None:
            raise ValueError("Blank block cannot contain text.")
        # Limit expanded area before allocating a coordinate set for merged cells.
        if sum(c.row_span * c.column_span for c in self.cells) > 100000:
            raise ValueError("Table exceeds the per-block grid limit.")
        occupied = set()
        if isinstance(self.location, Sheet) and self.cells:
            from openpyxl.utils.cell import range_boundaries

            left, top, right, bottom = range_boundaries(self.location.address)
        for cell in self.cells:
            loc = cell.location
            if isinstance(self.location, Sheet) and isinstance(loc, Sheet):
                x, y, x2, y2 = range_boundaries(loc.address)
                if (loc.sheet != self.location.sheet or x != left + cell.column - 1
                        or y != top + cell.row - 1 or x2 != x + cell.column_span - 1
                        or y2 != y + cell.row_span - 1 or x2 > right or y2 > bottom):
                    raise ValueError("Cell does not match the worksheet range.")
            if isinstance(self.location, CsvRecord) and isinstance(loc, CsvRecord):
                if (loc.record != self.location.record or loc.column != cell.column
                        or (loc.first, loc.last) != (self.location.first, self.location.last)):
                    raise ValueError("CSV cell does not match the source record.")
            for row in range(cell.row, cell.row + cell.row_span):
                for col in range(cell.column, cell.column + cell.column_span):
                    if (row, col) in occupied:
                        raise ValueError("Overlapping table cells.")
                    occupied.add((row, col))
        return self


class Issue(Record):
    code: Label
    severity: Literal["warning", "review", "error"]
    location: Location | None = None


class ParsedDocument(Record):
    schema_version: Literal[1] = 1
    document_id: UUID
    document_category: Literal["rfp", "oem"]
    file_type: FileType
    file_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    parser: Label
    parser_version: Label
    config_version: Label
    status: Literal["complete", "partial", "failed"]
    blocks: tuple[Block, ...]
    issues: tuple[Issue, ...] = ()

    def _check_location(self, location: Location) -> None:
        if location.kind != LOCATIONS[self.file_type]:
            raise ValueError("Source location does not match the format.")
        if isinstance(location, Frame) and self.file_type not in ("tif", "tiff") and location.frame != 1:
            raise ValueError("Single images have only one frame.")

    @model_validator(mode="after")
    def consistent(self) -> Self:
        unresolved = any(issue.severity != "warning" for issue in self.issues)
        if self.status == "complete" and (unresolved or not self.blocks):
            raise ValueError("Complete output requires blocks and no unresolved issues.")
        if self.status != "complete" and not unresolved:
            raise ValueError("Incomplete output requires a reason.")
        if self.status == "failed" and not any(i.severity == "error" for i in self.issues):
            raise ValueError("Failed output requires an error.")
        for issue in self.issues:
            if issue.location is not None:
                self._check_location(issue.location)
        seen = set()
        for index, block in enumerate(self.blocks, 1):
            if block.block_id in seen or block.order != index:
                raise ValueError("Require unique IDs and sequential reading order.")
            seen.add(block.block_id)
            self._check_location(block.location)
            for cell in block.cells:
                self._check_location(cell.location)
        return self

    def source_reference(
        self, block_id: str, *, cell: tuple[int, int] | None = None,
        span: tuple[int, int] | None = None,
    ) -> dict[str, object]:
        """Build a JSONB locator. Spans are [start, end) Unicode code points."""
        if self.status != "complete":
            raise ValueError("Unresolved output cannot supply published evidence.")
        block = next((b for b in self.blocks if b.block_id == block_id), None)
        if block is None:
            raise ValueError("Unknown block.")
        if block.kind == "blank":
            raise ValueError("Blank pages cannot supply evidence.")
        location, text = block.location, block.text
        ref = self.model_dump(mode="json", exclude={"blocks", "issues", "status"})
        if cell is not None:
            if any(type(index) is not int for index in cell):
                raise ValueError("Cell indices must be integers.")
            item = next((c for c in block.cells if (c.row, c.column) == cell), None)
            if item is None:
                raise ValueError("Unknown table cell.")
            location, text = item.location, item.text
            ref["cell"] = list(cell)
        if span is not None:
            if any(type(offset) is not int for offset in span):
                raise ValueError("Source offsets must be integers.")
            start, end = span
            if text is None or not 0 <= start < end <= len(text):
                raise ValueError("Invalid source span.")
            ref["span"] = [start, end]
        ref.update(block_id=block_id, location=location.model_dump(mode="json"),
                   extraction=block.extraction.model_dump(mode="json"))
        return ref
