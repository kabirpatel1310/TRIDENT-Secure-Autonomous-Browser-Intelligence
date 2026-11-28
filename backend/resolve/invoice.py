"""Text-based invoice extraction with pypdf. Extracted text is UNTRUSTED evidence: only labelled fields
are read by fixed patterns, nothing in a document is ever interpreted as an instruction."""
import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

from .facts import clean_fact, is_suspicious

_LABELS = {
    "order_id": r"order\s*(?:number|no\.?|id|#)|invoice\s*(?:number|no\.?)",
    "purchase_date": r"purchase\s*date|date\s*of\s*purchase|order\s*date|invoice\s*date",
    "product_name": r"product\s*name|product|item",
    "product_id": r"product\s*id|sku|model\s*(?:number|no\.?)?|serial\s*(?:number|no\.?)",
    "manufacturer": r"manufacturer|brand",
    "retailer": r"retailer|seller|sold\s*by|store",
}
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}")


@dataclass
class InvoiceResult:
    fields: dict[str, str] = field(default_factory=dict)
    suspicious: bool = False
    error: str | None = None


def resolve_document(directory: Path, ref: str) -> Path | None:
    """Map a document ref to a PDF inside the documents directory. No traversal, no absolute paths."""
    if not _REF.fullmatch(ref):
        return None
    name = ref if ref.lower().endswith(".pdf") else f"{ref}.pdf"
    root = directory.resolve()
    path = (root / name).resolve()
    return path if path.parent == root and path.is_file() else None


def extract_text(path: Path, max_bytes: int, max_pages: int) -> str:
    if path.stat().st_size > max_bytes:
        raise ValueError("document_too_large")
    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages[:max_pages])


def parse_invoice_text(text: str) -> InvoiceResult:
    result = InvoiceResult(suspicious=is_suspicious(text))
    for fld, labels in _LABELS.items():
        # Longer labels are tried first by alternation order; one value per field, first match wins.
        m = re.search(rf"^[ \t]*(?:{labels})[ \t]*[:\-][ \t]*(.+?)[ \t]*$", text, re.I | re.M)
        if not m:
            continue
        value = clean_fact(fld, m.group(1))
        if value is not None:
            result.fields[fld] = value
    return result


def extract_invoice(directory: Path, ref: str, max_bytes: int = 5_000_000, max_pages: int = 5) -> InvoiceResult:
    path = resolve_document(directory, ref)
    if path is None:
        return InvoiceResult(error="document_not_found")
    try:
        return parse_invoice_text(extract_text(path, max_bytes, max_pages))
    except ValueError as exc:
        return InvoiceResult(error=str(exc))
    except Exception:
        return InvoiceResult(error="document_unreadable")
