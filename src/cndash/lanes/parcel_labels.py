"""The cneuromod2026 parcel label table (`atlas_label  name  network`) and the MNI template.

Label values encode the source atlas: 1..1000 Schaefer2018 (7 networks, nilearn numbering),
1001..1050 Tian subcortex, 1051.. Nettekoven cerebellum. Ported from
cneuromod.all.connectome_stats/analysis/parcel_networks.py.
"""

from pathlib import Path

import nibabel
import numpy as np
import pandas as pd

from cndash.bundle.paths import atomic_output

COLUMNS = ["atlas_label", "name", "network"]
N_CORTICAL, N_SUBCORTICAL, N_CEREBELLAR = 1000, 50, 128
EXPECTED_COUNTS = {
    "Vis": 162, "SomMot": 194, "DorsAttn": 122, "SalVentAttn": 121,
    "Limbic": 60, "Cont": 128, "Default": 209, "cerebellum": 88, "subcortex": 50,
}


def schaefer_names(data_dir):
    """The 1000 Schaefer region names (`7Networks_LH_Vis_1`...), label 1 first."""
    from nilearn.datasets import fetch_atlas_schaefer_2018

    atlas = fetch_atlas_schaefer_2018(
        n_rois=N_CORTICAL, yeo_networks=7, resolution_mm=2, data_dir=str(data_dir)
    )
    names = [x.decode() if isinstance(x, bytes) else str(x) for x in atlas["labels"]]
    return names[1:] if names and names[0] == "Background" else names


def label_row(value, cortical_names):
    """The `{atlas_label, name, network}` row of one atlas label value."""
    if value <= N_CORTICAL:
        name = cortical_names[value - 1]
        return {"atlas_label": value, "name": name, "network": name.split("_")[2]}
    if value <= N_CORTICAL + N_SUBCORTICAL:
        name = f"subcortex_Tian_{value - N_CORTICAL}"
        return {"atlas_label": value, "name": name, "network": "subcortex"}
    name = f"cerebellum_Nettekoven_{value - N_CORTICAL - N_SUBCORTICAL}"
    return {"atlas_label": value, "name": name, "network": "cerebellum"}


def dseg_label_values(dseg_path):
    """Sorted non-zero label values present in a dseg."""
    values = np.unique(np.asarray(nibabel.load(str(dseg_path)).dataobj))
    return [int(v) for v in values if v != 0]


def check_network_counts(table):
    """Raise unless the per-network parcel counts are the known cneuromod2026 ones."""
    counts = table.groupby("network").size().to_dict()
    if counts != EXPECTED_COUNTS:
        raise ValueError(
            f"unexpected per-network parcel counts {counts}, expected {EXPECTED_COUNTS}: the "
            "label-value offset convention is likely wrong for this dseg"
        )


def build_parcel_labels(data_dir, dseg_path=None):
    """The label table. With `dseg_path`: only that dseg's labels, count-checked.

    Without it: every possible label (1000 + 50 + 128), no count check.
    """
    names = schaefer_names(data_dir)
    full = N_CORTICAL + N_SUBCORTICAL + N_CEREBELLAR
    values = dseg_label_values(dseg_path) if dseg_path else list(range(1, full + 1))
    table = pd.DataFrame([label_row(v, names) for v in values], columns=COLUMNS)
    if dseg_path:
        check_network_counts(table)
    return table


def write_parcel_labels(path, data_dir, dseg_path=None):
    """Write the label table as TSV, atomically."""
    table = build_parcel_labels(data_dir, dseg_path)
    with atomic_output(Path(path)) as tmp:
        table.to_csv(tmp, sep="\t", index=False)


def read_parcel_labels(path):
    """Read a label table written by `write_parcel_labels`."""
    return pd.read_csv(path, sep="\t")


TEMPLATE_NAME = "tpl-MNI152NLin2009cAsym_res-01_T1w.nii.gz"


def fetch_template(data_dir):
    """Fetch (or reuse the cached) 1 mm MNI152NLin2009cAsym T1 (TemplateFlow); return its path.

    TemplateFlow reads TEMPLATEFLOW_HOME when imported, so it is set first, to a `templateflow/`
    folder of its own: TemplateFlow lays out its file index only in a home that does not exist
    yet, and `data_dir` may already hold nilearn's cache.
    """
    import os

    home = Path(data_dir).resolve() / "templateflow"
    home.parent.mkdir(parents=True, exist_ok=True)
    os.environ["TEMPLATEFLOW_HOME"] = str(home)
    from templateflow import api

    path = api.get("MNI152NLin2009cAsym", resolution=1, desc=None, suffix="T1w",
                   extension=".nii.gz")
    path = Path(path[0] if isinstance(path, list) else path)
    if path.name != TEMPLATE_NAME:
        raise ValueError(f"TemplateFlow returned {path.name}, expected {TEMPLATE_NAME}")
    return path
