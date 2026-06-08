"""Project/label attribution from API key annotations.

Key annotations (set in Settings) often encode project names, e.g.
  sk-ant-api03-abcd -> "Alice — prod-claims-ocr"
  sk-ant-api03-efgh -> "Bob — staging-llm-eval"

extract_project_label() parses the annotation text to extract a project token
(the part after a dash or slash at the end), falling back to the raw annotation.
build_by_project() groups usage_df by extracted project label.
"""
from __future__ import annotations

import re
import pandas as pd


def extract_project_label(annotation: str) -> str:
    """Derive a project label from an annotation string.

    Heuristic: take the last dash/slash-delimited segment if the annotation
    contains one, otherwise use the whole annotation.

    Examples:
        "Alice — prod-claims-ocr"  ->  "prod-claims-ocr"
        "Bob / staging-llm-eval"   ->  "staging-llm-eval"
        "DataTeam"                 ->  "DataTeam"
    """
    if not annotation:
        return ""
    parts = re.split(r"\s*[—–/]\s*", annotation.strip())
    return parts[-1].strip() if len(parts) > 1 else annotation.strip()


def build_by_project(
    usage_df: pd.DataFrame,
    annotations: dict[str, str],
) -> pd.DataFrame:
    """Group usage by project label derived from key annotations.

    Returns columns: [project, total_tokens, input_tokens, output_tokens, key_count]
    Keys with no annotation are grouped under "(untagged)".
    """
    if usage_df.empty or "api_key_id" not in usage_df.columns:
        return pd.DataFrame()

    df = usage_df.copy()

    def _project_for_key(key_id: str) -> str:
        for prefix, ann in annotations.items():
            if str(key_id).startswith(str(prefix)):
                label = extract_project_label(ann)
                return label if label else ann
        return "(untagged)"

    df["project"] = df["api_key_id"].map(_project_for_key)

    token_cols = ["input_tokens", "output_tokens", "total_tokens"]
    present = [c for c in token_cols if c in df.columns]
    grp = df.groupby("project")[present].sum().reset_index()

    key_counts = df.groupby("project")["api_key_id"].nunique().reset_index()
    key_counts.columns = ["project", "key_count"]
    grp = grp.merge(key_counts, on="project", how="left")

    return grp.sort_values("total_tokens", ascending=False).reset_index(drop=True)
