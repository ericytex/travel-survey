"""
Convert Stata do-files into a single Python script with 3 explicit stages.

Stages map to:
- Stage 1: `IMMRSEUG/do-file/1 - dofile comes together with dta file, 2 files for initial download`
- Stage 2: `IMMRSEUG/do-file/2-Labeling and Cleaning New tool do-file.do`
- Stage 3: `IMMRSEUG/do-file/3 -New do-file for appending data.do`

Notes
- This is designed to be used as an "orchestrator" script, so you can run stages
  independently and control input/output paths.
- Stage 2 logic is implemented by reusing `pipeline/stages.py`'s Stage2_Cleaning,
  because the existing code already mirrors most of the Stata transformation steps.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Tuple, Optional

import numpy as np
import pandas as pd
import pyreadstat


logger = logging.getLogger("do_files_to_single_python_script")


def _read_dta(path: Path) -> Tuple[pd.DataFrame, Optional[object]]:
    df, meta = pyreadstat.read_dta(str(path))
    return df, meta


def _write_dta(df: pd.DataFrame, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Do not attach labels here; Stata labels are optional for downstream modeling.
    pyreadstat.write_dta(df, str(path))


def _align_and_concat(df_left: pd.DataFrame, df_right: pd.DataFrame) -> pd.DataFrame:
    """
    Stata `append ..., force` behavior approximation:
    - union columns
    - add missing columns as NaN
    - concatenate row-wise
    """
    all_cols = sorted(set(df_left.columns) | set(df_right.columns))
    left = df_left.copy()
    right = df_right.copy()
    for c in all_cols:
        if c not in left.columns:
            left[c] = np.nan
        if c not in right.columns:
            right[c] = np.nan
    left = left[all_cols]
    right = right[all_cols]
    return pd.concat([left, right], ignore_index=True)


def stage1_initial_merge(
    medicalhistory_path: Path,
    nightstay_path: Path,
    close_path: Path,
    previous_cumulative_path: Path,
    output_path: Path,
) -> pd.DataFrame:
    """
    Implements the core of Stata do-file stage 1:
    - merge medicalhistory + nightstay + close (left-joins to match `_merge==2` drop)
    - filter/deduplicate
    - append to previous cumulative dataset
    - apply record-specific recodes
    - drop debug columns and save output
    """
    mh, _ = _read_dta(Path(medicalhistory_path))
    ns, _ = _read_dta(Path(nightstay_path))
    close, _ = _read_dta(Path(close_path))
    prev, _ = _read_dta(Path(previous_cumulative_path))

    if "record_id" not in mh.columns:
        raise ValueError("Stage 1 requires `record_id` in medicalhistory.dta")

    # merge 1:1 record_id ... master is `medicalhistory`
    # Stata: merge ... force then drop if _merge==2 keeps master records.
    merged = mh.merge(ns, on="record_id", how="left", suffixes=("", "_using"))
    merged = merged.merge(close, on="record_id", how="left", suffixes=("", "_close"))

    # drop if record_id <513; drop if intid==.
    if "record_id" in merged.columns:
        merged = merged.loc[merged["record_id"] >= 513].copy()
    if "intid" in merged.columns:
        merged = merged.loc[~merged["intid"].isna()].copy()

    # duplicates drop starttime - barcode2,force
    if {"starttime", "barcode2"}.issubset(merged.columns):
        merged = merged.drop_duplicates(subset=["starttime", "barcode2"], keep="first")

    # append using merged_temp.dta into previous cumulative
    combined = _align_and_concat(prev, merged)

    def _set_where(mask: pd.Series, col: str, value) -> None:
        if col in combined.columns:
            combined.loc[mask, col] = value

    # record-specific fixes seen in do-file
    _set_where(combined["record_id"].eq(379), "overnighttrips", 1)

    _set_where(combined["record_id"].eq(315), "barcode", "IM-23-120-CINZ")
    _set_where(combined["record_id"].eq(315), "barcode2", "IM-23-120-CINZ")

    _set_where(combined["record_id"].eq(318), "barcode2", "IM-23-120-JCSB")
    _set_where(combined["record_id"].eq(355), "barcode2", "IM-23-120-QXLD")
    _set_where(combined["record_id"].eq(209), "barcode2", "IM-23-122-GXDT")

    _set_where(combined["record_id"].eq(26), "malariatestdonetype", 2)

    if {"travelreason1", "overnighttrips"}.issubset(combined.columns):
        mask = combined["travelreason1"].isna() & (combined["overnighttrips"] > 0)
        _set_where(mask, "travelreason1", -9)
    if {"travelreason2", "overnighttrips"}.issubset(combined.columns):
        mask = combined["travelreason2"].isna() & (combined["overnighttrips"] > 0)
        _set_where(mask, "travelreason2", -9)

    if {"record_id", "barcode", "barcode2"}.issubset(combined.columns):
        mask = combined["record_id"].eq(414) & combined["barcode"].eq("IM-23-121-DZUX")
        _set_where(mask, "barcode2", "IM-23-121-DZUX")

        mask = combined["record_id"].eq(355) & combined["barcode"].eq("IM-23-120-QXLD")
        _set_where(mask, "barcode2", "IM-23-120-QXLD")

    if {"record_id", "barcode"}.issubset(combined.columns):
        mask = combined["record_id"].eq(442) & combined["barcode"].eq("IM-23-122-GUJH")
        _set_where(mask, "overnighttrips", 0)

    _set_where(combined["record_id"].eq(452), "barcode", "IM-23-120-SSJF")
    _set_where(combined["record_id"].eq(452), "barcode2", "IM-23-120-SSJF")
    _set_where(combined["record_id"].eq(458), "barcode", "IM-23-120-OKBU")

    if {"record_id", "shortbarcode", "barcode"}.issubset(combined.columns):
        mask = combined["record_id"].eq(508) & combined["shortbarcode"].eq("IBNC")
        _set_where(mask, "barcode", "IM-23-120-IBNC")

    _set_where(combined["record_id"].eq(450), "malariatestdonetype", 2)
    if {"record_id", "shortbarcode"}.issubset(combined.columns):
        mask = combined["record_id"].eq(450) & combined["shortbarcode"].eq("RIZA")
        _set_where(mask, "barcode", "IM-23-120-RIZA")
        _set_where(mask, "barcode2", "IM-23-120-RIZA")

    # Debug column (created and immediately dropped in do-file)
    if "barcode" in combined.columns:
        combined["barcode_4xter"] = combined["barcode"].astype(str).str.slice(-4)
    else:
        combined["barcode_4xter"] = ""

    drop_cols = [
        "redcap_repeat_instrument",
        "redcap_repeat_instance",
        "medicalhistory_complete",
        "smallbarcode",
        "close_complete",
        "barcode_4xter",
    ]
    for c in drop_cols:
        if c in combined.columns:
            combined = combined.drop(columns=[c])

    if "record_id" in combined.columns:
        combined = combined.loc[~combined["record_id"].eq(515)].copy()

    # Second set of record-specific recodes (the ones before the `save` call)
    if "record_id" in combined.columns:
        mask = combined["record_id"].isin([517, 524, 543, 544])
        _set_where(mask, "fpsample", 1)

        _set_where(combined["record_id"].eq(517), "barcode", "IM-23-122-AGLG")
        _set_where(combined["record_id"].eq(543), "barcode", "IM-23-122-ISHU")
        _set_where(combined["record_id"].eq(544), "barcode", "IM-23-122-KKNJ")

        _set_where(combined["record_id"].eq(517), "barcode2", "IM-23-122-AGLG")
        _set_where(combined["record_id"].eq(543), "barcode2", "IM-23-122-ISHU")
        _set_where(combined["record_id"].eq(544), "barcode2", "IM-23-122-KKNJ")

        combined = combined.loc[~combined["record_id"].isin([524, 396])].copy()

        # record_id == 525
        _set_where(combined["record_id"].eq(525), "subcountyresidence", 13911)
        _set_where(combined["record_id"].eq(525), "parishresidence", 1391104)
        _set_where(combined["record_id"].eq(525), "villageresidence", 139110409)
        _set_where(combined["record_id"].eq(525), "shortbarcode", "KNUF")
        # record_id == 526
        _set_where(combined["record_id"].eq(526), "shortbarcode", "RZAU")

    _write_dta(combined, Path(output_path))
    logger.info(f"Stage 1 wrote: {output_path} ({len(combined)} rows)")
    return combined


def stage2_labeling_and_cleaning(
    stage2_input_path: Path,
    stage2_output_path: Path,
) -> pd.DataFrame:
    """
    Implements do-file stage 2 via existing Python logic:
    - `pipeline/stages.py::Stage2_Cleaning`
    - with config adjusted to match do-file semantics:
      - `keep if record_id > 374` is applied unconditionally
      - disable internal stage output writes; we write once at the end
    """
    from pipeline.stages import Stage2_Cleaning

    df, _ = _read_dta(Path(stage2_input_path))

    stage2 = Stage2_Cleaning(
        "Stage 2: Cleaning",
        {
            "save_output_after_stage2": False,
            "filter_record_id_gt_374": True,
        },
    )
    cleaned, _metadata = stage2.execute(df, metadata={})

    _write_dta(cleaned, Path(stage2_output_path))
    logger.info(f"Stage 2 wrote: {stage2_output_path} ({len(cleaned)} rows)")
    return cleaned


def stage3_append_and_save(
    base_dta_path: Path,
    stage2_cleaned_dta_path: Path,
    stage3_output_path: Path,
) -> pd.DataFrame:
    """
    Implements do-file stage 3:
    - load base cumulative dataset
    - append the stage 2 cleaned dataset
    - tag duplicates by `barcode` (diagnostic only)
    - save final dataset
    """
    base, _ = _read_dta(Path(base_dta_path))
    stage2_df, _ = _read_dta(Path(stage2_cleaned_dta_path))

    combined = _align_and_concat(base, stage2_df)

    if "barcode" in combined.columns:
        dup_counts = combined.groupby("barcode")["barcode"].transform("count")
        combined["dup"] = dup_counts
        # do-file: `br if dup > 0 & dup != .` and then `drop dup`
        # We keep behavior: diagnostic only, no dropping.
        combined = combined.drop(columns=["dup"])

    _write_dta(combined, Path(stage3_output_path))
    logger.info(f"Stage 3 wrote: {stage3_output_path} ({len(combined)} rows)")
    return combined


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def main() -> None:
    _configure_logging()

    parser = argparse.ArgumentParser(description="Convert Stata travel survey do-files to Python stages.")
    parser.add_argument("--run", choices=["stage1", "stage2", "stage3", "all"], default="all")

    # Stage 1 args
    parser.add_argument("--medicalhistory", type=Path, default=None)
    parser.add_argument("--nightstay", type=Path, default=None)
    parser.add_argument("--close", type=Path, default=None)
    parser.add_argument("--previous-cumulative", type=Path, default=None)
    parser.add_argument("--stage1-out", type=Path, default=None)

    # Stage 2 args
    parser.add_argument("--stage2-in", type=Path, default=None)
    parser.add_argument("--stage2-out", type=Path, default=None)

    # Stage 3 args
    parser.add_argument("--base-dta", type=Path, default=None)
    parser.add_argument("--stage2-cleaned-in", type=Path, default=None)
    parser.add_argument("--stage3-out", type=Path, default=None)

    args = parser.parse_args()

    if args.run in ("stage1", "all"):
        if args.medicalhistory is None or args.nightstay is None or args.close is None or args.previous_cumulative is None or args.stage1_out is None:
            raise SystemExit("Stage 1 requires: --medicalhistory --nightstay --close --previous-cumulative --stage1-out")
        stage1_initial_merge(
            medicalhistory_path=args.medicalhistory,
            nightstay_path=args.nightstay,
            close_path=args.close,
            previous_cumulative_path=args.previous_cumulative,
            output_path=args.stage1_out,
        )

    if args.run in ("stage2", "all"):
        # Common convenience: use stage 1 output as stage 2 input by default.
        if args.stage2_in is None and args.stage1_out is not None:
            args.stage2_in = args.stage1_out
        if args.stage2_in is None or args.stage2_out is None:
            raise SystemExit("Stage 2 requires: --stage2-in --stage2-out")
        stage2_labeling_and_cleaning(
            stage2_input_path=args.stage2_in,
            stage2_output_path=args.stage2_out,
        )

    if args.run in ("stage3", "all"):
        # Common convenience: use stage 2 output as stage 3 input by default.
        if args.stage2_cleaned_in is None and args.stage2_out is not None:
            args.stage2_cleaned_in = args.stage2_out
        if args.base_dta is None or args.stage2_cleaned_in is None or args.stage3_out is None:
            raise SystemExit("Stage 3 requires: --base-dta --stage2-cleaned-in --stage3-out")
        stage3_append_and_save(
            base_dta_path=args.base_dta,
            stage2_cleaned_dta_path=args.stage2_cleaned_in,
            stage3_output_path=args.stage3_out,
        )


if __name__ == "__main__":
    main()

