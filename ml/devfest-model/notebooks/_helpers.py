from pathlib import Path
from hashlib import file_digest, sha256
import json

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
PALETTE = ("#2563eb", "#0f998b", "#d07a1f", "#a44fb0", "#d95764", "#495871")


def plot_folder(stage):
    folder = ROOT / f"plots/stage_{stage}"
    folder.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "axes.titleweight": "bold",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.labelcolor": "#273247", "axes.titlecolor": "#1a2640",
        "figure.facecolor": "white", "axes.facecolor": "#f6f8fb",
        "grid.color": "#e1e7f1", "axes.axisbelow": True,
    })
    return folder


def save(fig, folder, name):
    fig.savefig(folder / name, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def verify_plots(folder, *names):
    for name in names:
        png = folder / name
        assert png.stat().st_size > 1000
        with png.open("rb") as f:
            assert f.read(8) == b"\x89PNG\r\n\x1a\n"


def training_cells():
    import nbformat

    path = ROOT / "notebooks/stage_3_train_catboost_lgbm.ipynb"
    notebook = nbformat.read(path, as_version=4)
    return path, [cell.source for cell in notebook.cells
                  if "shared-training" in cell.get("metadata", {}).get("tags", ())]


def load_training_definitions(namespace):
    """Reuse Stage 3's fitting cells in validation and final retraining."""
    path, sources = training_cells()
    for source in sources:
        exec(compile(source, str(path), "exec"), namespace)


def load_tuning_definitions(namespace):
    import nbformat

    path = ROOT / "notebooks/tuning.ipynb"
    for cell in nbformat.read(path, as_version=4).cells:
        if "shared-tuning" in cell.metadata.get("tags", ()):
            exec(compile(cell.source, str(path), "exec"), namespace)


def training_signature(horizon, config, cutoff):
    _, sources = training_cells()
    with (ROOT / f"data/features_h{horizon}.parquet").open("rb") as file:
        feature_digest = file_digest(file, "sha256").digest()
    runtime = (ROOT / "app/model_runtime.py").read_bytes()
    return sha256(feature_digest + runtime + "\n".join(sources).encode() +
                  (cutoff + json.dumps(config)).encode()).hexdigest()


def trained_checkpoint(folder, signature, *, companions=False):
    models = ["transactions.cbm", "q10.txt", "q50.txt", "q90.txt", "q99.txt"]
    if companions:
        models.extend(["approved.cbm", "amount.cbm"])
    manifest = folder / "manifest.json"
    if not manifest.is_file() or not all((folder / name).is_file() for name in models):
        return False
    try:
        return json.loads(manifest.read_text(encoding="utf-8")).get("input_signature") == signature
    except json.JSONDecodeError:
        return False
