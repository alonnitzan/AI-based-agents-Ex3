import json

import pytest

from deckgen.tool import BuildSession, load_sources
from tests import sample


@pytest.fixture(scope="session")
def sources():
    return load_sources()


@pytest.fixture
def session(tmp_path, sources):
    """A build session in a temporary workspace, plus a helper that saves a spec there."""
    workspace, output = tmp_path / "workspace", tmp_path / "output"
    (workspace / "runs").mkdir(parents=True)
    output.mkdir()
    result = BuildSession("test", workspace, output, sources)

    def save(spec, name="outline.json"):
        (workspace / "runs" / name).write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        return f"/runs/{name}"

    result.save_spec = save
    return result


@pytest.fixture
def full():
    return sample.full()


@pytest.fixture
def problems():
    """Collect failed checks from a tool result as {check id: text}."""
    return lambda result: {k["id"]: " ".join(k["problems"]) for k in result["failed_checks"]}
