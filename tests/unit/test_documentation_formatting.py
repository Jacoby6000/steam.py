from pathlib import Path

import pytest

pytest.importorskip("blacken_docs")

from scripts import blacken_docs_correctly


@pytest.mark.parametrize("valid", [True, False])
def test_documentation_formatter_propagates_errors(
    valid: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(blacken_docs_correctly, "find_project_root", lambda paths: (tmp_path, "pyproject.toml"))
    (tmp_path / "pyproject.toml").write_text('[tool.blacken-docs]\ntarget-version = ["py311"]\n')
    document = tmp_path / "example.md"
    document.write_text("```python\nx=1\n```\n" if valid else "```python\nx = (\n```\n")
    excluded = tmp_path / ".venv" / "excluded.md"
    excluded.parent.mkdir()
    excluded.write_text("```python\nx = (\n```\n")

    if valid:
        blacken_docs_correctly.main()
        assert document.read_text() == "```python\nx = 1\n```\n"
    else:
        with pytest.raises(SystemExit) as caught:
            blacken_docs_correctly.main()
        assert caught.value.code == 2
