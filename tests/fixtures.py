"""Use the checked-in sample corpus and ignore local shared document additions."""
import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.config import ROOT
from backend.search.loader import stable_doc_id


def copy_sample_corpus(target, selected=None):
    snapshots = json.loads((ROOT / "evaluation" / "corpus_manifest.json").read_text(encoding="utf-8"))["snapshots"]
    expected = set(snapshots[0]["documents"])
    files = {stable_doc_id(path.name): path for path in (ROOT / "corpus").glob("*.txt")}
    missing = expected - files.keys()
    if missing:
        raise RuntimeError("The checked-in evaluation corpus is incomplete.")
    target.mkdir(parents=True, exist_ok=True)
    for doc_id in sorted(expected):
        path = files[doc_id]
        if selected is None or path.name in selected:
            shutil.copyfile(path, target / path.name)


@contextmanager
def sample_corpus():
    with TemporaryDirectory(prefix="virelix-samples-") as folder:
        target = Path(folder)
        copy_sample_corpus(target)
        yield target
