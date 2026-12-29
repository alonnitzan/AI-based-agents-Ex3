"""The tool must refuse to read or write outside its folders."""

import pytest


@pytest.mark.parametrize("name", [
    "../evil.pptx", "..\\evil.pptx", "/tmp/evil.pptx", "C:\\evil.pptx", "C:evil.pptx", "sub/deck.pptx",
    "..", "", "deck.pdf", "deck.pptx\n", ".pptx", "\\\\server\\share\\deck.pptx",
])
def test_output_name_rejected(session, full, name):
    result = session.build(session.save_spec(full), name)
    assert result["status"] == "rejected_path" and result["path"] is None
    assert not list(session.folder.parent.parent.rglob("*.pptx"))
    assert session.rounds == []


@pytest.mark.parametrize("path", [
    "/../secret.json", "runs/../../secret.json", "C:\\secret.json", "C:/secret.json", "//server/x.json",
    "/runs/missing.json", "/runs", "/runs\\outline.json",
])
def test_spec_path_rejected(session, path):
    (session.workspace.parent / "secret.json").write_text("{}")
    assert session.build(path, "deck.pptx")["status"] == "rejected_path"
    assert session.validate(path)["status"] == "rejected_path"


def test_link_out_of_the_workspace_rejected(session, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    link = session.workspace / "runs" / "link.json"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("this Windows account may not create symbolic links")
    assert session.build("/runs/link.json", "deck.pptx")["status"] == "rejected_path"
