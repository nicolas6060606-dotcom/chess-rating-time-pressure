"""Execute a project notebook and save its outputs using explicit UTF-8."""

import argparse
from pathlib import Path

import nbformat
from nbclient import NotebookClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path, nargs="?", default=Path("analysis.ipynb"))
    path = parser.parse_args().notebook.resolve()
    with path.open(encoding="utf-8") as file:
        notebook = nbformat.read(file, as_version=4)
    print(f"Executing {path.name}", flush=True)
    NotebookClient(
        notebook, timeout=180, kernel_name="python3",
        resources={"metadata": {"path": str(path.parent)}},
    ).execute()
    temporary = path.with_suffix(".ipynb.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as file:
        nbformat.write(notebook, file)
    temporary.replace(path)
    print(f"Saved executed outputs in {path.name}")


if __name__ == "__main__":
    main()
