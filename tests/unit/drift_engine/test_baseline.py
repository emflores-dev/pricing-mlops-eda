from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.drift_engine.baseline import generate_baseline, load_baseline, save_baseline


@pytest.fixture()
def sample_df() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "rslpriceusd": rng.uniform(1, 1000, 500).astype("float32"),
            "quantity": rng.uniform(0, 100, 500).astype("float32"),
            "current_cost_orders": rng.uniform(0, 800, 500).astype("float32"),
            "distysegment": (["DISTA"] * 450 + ["DISTB"] * 50),
            "P20_Was_Adjusted": ([False] * 498 + [True, True]),
        }
    )


def test_generate_baseline_has_required_keys(sample_df: pd.DataFrame) -> None:
    baseline = generate_baseline(sample_df, schema_version="v1")
    assert "baseline_id" in baseline
    assert "bin_edges" in baseline
    assert "proportion_rate" in baseline
    assert "proportion_n" in baseline
    assert "created_at" in baseline


def test_generate_baseline_bin_edges_populated(sample_df: pd.DataFrame) -> None:
    baseline = generate_baseline(sample_df, schema_version="v1")
    # rslpriceusd and quantity are in thresholds.yml with method=psi
    assert "rslpriceusd" in baseline["bin_edges"]
    edges = baseline["bin_edges"]["rslpriceusd"]
    assert len(edges) >= 2
    assert all(edges[i] <= edges[i + 1] for i in range(len(edges) - 1))


def test_generate_baseline_proportion_rate(sample_df: pd.DataFrame) -> None:
    baseline = generate_baseline(sample_df, schema_version="v1")
    # 2 True out of 500 = 0.4%
    assert abs(baseline["proportion_rate"] - 2 / 500) < 1e-6
    assert baseline["proportion_n"] == 500


def test_generate_baseline_unique_id_each_call(sample_df: pd.DataFrame) -> None:
    b1 = generate_baseline(sample_df, schema_version="v1")
    b2 = generate_baseline(sample_df, schema_version="v1")
    assert b1["baseline_id"] != b2["baseline_id"]


def test_save_and_load_baseline_roundtrip(tmp_path: Path, sample_df: pd.DataFrame) -> None:
    baseline = generate_baseline(sample_df, schema_version="v1")
    saved_path = save_baseline(baseline, output_dir=tmp_path)
    assert saved_path.exists()

    loaded = load_baseline(baseline["baseline_id"], baselines_dir=tmp_path)
    assert loaded["baseline_id"] == baseline["baseline_id"]
    assert loaded["bin_edges"] == baseline["bin_edges"]


def test_load_baseline_raises_on_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_baseline("nonexistent-id", baselines_dir=tmp_path)


def test_save_baseline_directory_named_by_id(tmp_path: Path, sample_df: pd.DataFrame) -> None:
    baseline = generate_baseline(sample_df, schema_version="v1")
    save_baseline(baseline, output_dir=tmp_path)
    expected_dir = tmp_path / baseline["baseline_id"]
    assert expected_dir.is_dir()
    assert (expected_dir / "baseline.json").exists()
