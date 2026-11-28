"""Writes a synthetic text invoice to data/documents/inv-001.pdf:  python -m backend.resolve.sample_invoice"""
import sys
from pathlib import Path

from .config import load_runtime_config

LINES = ["INVOICE", "Retailer: ShopMart", "Manufacturer: Acme", "Product: Acme X1 Headphones",
         "SKU: AX1-BLK", "Order Number: O42", "Purchase Date: 2026-09-28", "Total: INR 4,999"]


def make_pdf(lines: list[str]) -> bytes:
    esc = lambda t: t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 12 Tf 50 750 Td 16 TL " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


if __name__ == "__main__":
    target = load_runtime_config().documents_dir()
    target.mkdir(parents=True, exist_ok=True)
    path = target / (sys.argv[1] if len(sys.argv) > 1 else "inv-001.pdf")
    path.write_bytes(make_pdf(LINES))
    print(f"Wrote {path}")
