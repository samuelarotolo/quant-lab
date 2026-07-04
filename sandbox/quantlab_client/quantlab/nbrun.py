"""Execute a Jupyter notebook in place: `python -m quantlab.nbrun analysis.ipynb`.

Runs all cells top-to-bottom with nbclient and writes outputs back into the
same file, so the workspace re-ingest picks up the executed notebook and the
UI renders plots/tables. Exits non-zero if any cell raises.
"""

import argparse
import sys
from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

DEFAULT_CELL_TIMEOUT_S = 120


def run(path: str, cell_timeout_s: int = DEFAULT_CELL_TIMEOUT_S) -> int:
    nb_path = Path(path)
    if not nb_path.exists():
        print(f"notebook not found: {path}", file=sys.stderr)
        return 2

    nb = nbformat.read(nb_path, as_version=4)
    client = NotebookClient(
        nb,
        timeout=cell_timeout_s,
        kernel_name="python3",
        resources={"metadata": {"path": str(nb_path.parent) or "."}},
        allow_errors=False,
    )
    try:
        client.execute()
        return 0
    except CellExecutionError as exc:
        # Error output is already embedded in the failing cell; summarize on stderr.
        print(f"notebook execution failed: {exc}", file=sys.stderr)
        return 1
    finally:
        # Persist whatever executed (including the traceback cell on failure).
        nbformat.write(nb, nb_path)
        code_cells = [c for c in nb.cells if c.cell_type == "code"]
        executed = sum(1 for c in code_cells if c.get("execution_count"))
        print(f"executed {executed}/{len(code_cells)} code cells -> {nb_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute a notebook in place")
    parser.add_argument("notebook", help="path to the .ipynb file")
    parser.add_argument(
        "--cell-timeout",
        type=int,
        default=DEFAULT_CELL_TIMEOUT_S,
        help=f"per-cell timeout in seconds (default {DEFAULT_CELL_TIMEOUT_S})",
    )
    args = parser.parse_args()
    sys.exit(run(args.notebook, cell_timeout_s=args.cell_timeout))


if __name__ == "__main__":
    main()
