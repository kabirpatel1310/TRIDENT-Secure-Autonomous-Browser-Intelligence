import pytest

from backend.resolve.config import load_runtime_config
from backend.resolve.mocks import MockAegis, MockSentinel
from backend.resolve.service import ResolveService
from backend.resolve.skill import load_skill
from backend.resolve.store import Store
from backend.contracts import ExecutionMode, TaskCreateRequest, Goal


def make(tmp_path=None, mode=ExecutionMode.LIVE, sentinel=None, db=":memory:", brain=None, docs=None):
    cfg = load_runtime_config()
    if docs is not None:
        cfg.documents.directory = str(docs)
    cfg.execution.poll_interval_s = 0.01
    sent = sentinel or MockSentinel(mode=mode)
    aegis = MockAegis()
    svc = ResolveService(cfg, Store(db), aegis, sent, load_skill("warranty"), brain=brain)
    return svc, aegis, sent


@pytest.fixture
def env():
    return make()


def req(request_id="r1", goal=Goal.PREPARE_DRAFT, **kw):
    return TaskCreateRequest(request_id=request_id, complaint="Headphones stopped working; bought two months ago.",
                             goal=goal, **kw)


def prep(svc, task_id):
    """Run the 3 preparation ticks (documents, understand, plan) that precede the first dispatch."""
    for _ in range(3):
        svc.tick(task_id)


def make_pdf(lines):
    """Minimal valid text PDF, so extraction is tested against a real pypdf parse."""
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
