"""Execute the specified stage in the active Python environment and retain its outputs."""

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path

import nbformat
from jupyter_client.kernelspec import KernelSpecManager
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

from notebooks._helpers import ROOT


def main():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    parser = argparse.ArgumentParser(description=__doc__)
    extra_notebooks = {
        "tuning": "tuning.ipynb", "monthly": "monthly_evaluation.ipynb", "test-plots": "test_plots.ipynb",
    }
    parser.add_argument("stage", choices=[*(str(i) for i in range(1, 8)), *extra_notebooks])
    args = parser.parse_args()
    pattern = extra_notebooks.get(args.stage, f"stage_{args.stage}_*.ipynb")
    path, = (ROOT / "notebooks").glob(pattern)
    notebook = nbformat.read(path, as_version=4)
    with tempfile.TemporaryDirectory() as directory:
        spec = Path(directory)
        (spec / "kernel.json").write_text(json.dumps({
            "argv": [sys.executable, "-X", "utf8", "-m", "ipykernel_launcher", "-f", "{connection_file}"],
            "display_name": "Transaction Forecast", "language": "python",
        }), encoding="utf-8")
        kernels = KernelSpecManager()
        kernels.install_kernel_spec(str(spec), kernel_name="transaction-forecast", prefix=sys.prefix)
    def show_output(cell, **_):
        for output in cell.get("outputs", ()):
            if output.output_type == "stream":
                print(output.text, end="", flush=True)

    client = NotebookClient(notebook, timeout=3600, kernel_name="transaction-forecast", on_cell_executed=show_output)
    try:
        client.execute(cwd=str(ROOT))
    except CellExecutionError:
        diagnostics = ROOT / ".local"
        diagnostics.mkdir(exist_ok=True)
        nbformat.write(notebook, diagnostics / f"failed_{path.name}")
        raise
    nbformat.write(notebook, path)


if __name__ == "__main__":
    main()
