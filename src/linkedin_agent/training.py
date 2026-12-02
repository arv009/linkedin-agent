"""Train each person's engagement model on their own LinkedIn data and keep the results in their folder."""
import json
from datetime import datetime, timezone

import joblib
import pandas as pd

from . import dataset, db
from . import model as m
from .features import TARGET, build_features


def _paths(uid: int) -> dict:
    d = db.user_dir(uid) / "model"
    d.mkdir(exist_ok=True)
    return {"model": d / "engagement_model.joblib", "meta": d / "training_meta.json",
            "comparison": d / "model_comparison.csv", "importance": d / "feature_importance.csv",
            "insights": d / "insights.txt"}


def insights_note(mode: str, real: int) -> str:
    if mode == "real":
        return f"Based on {real} of this person's real LinkedIn posts."
    return (f"NOTE: based mostly on SAMPLE (example) data, not this account's real results ({real} real posts so "
            f"far; {dataset.MIN_REAL} needed). Treat it as general guidance only.")


def features_frame(uid: int) -> tuple[pd.DataFrame, str]:
    df, mode = dataset.training_frame(uid)
    return (build_features(df) if not df.empty else df), mode


def retrain(uid: int) -> dict:
    """Compare models on a time-based split, keep the best, save insights and feature importance."""
    feats, mode = features_frame(uid)
    if len(feats) < 20:
        raise ValueError(f"Only {len(feats)} posts with impressions; at least 20 are needed to train.")
    train, test = m.time_split(feats)
    table, fitted = m.compare_models(train, test)
    best = table.drop(m.BASELINE).index[0]
    importance = m.feature_importance(fitted[best], test, n_repeats=8)
    final = m.candidate_models()[best].fit(feats[m.FEATURES], feats[TARGET])
    p = _paths(uid)
    joblib.dump(final, p["model"])
    table.to_csv(p["comparison"])
    importance.rename("importance").to_csv(p["importance"])
    real = dataset.counts(uid)["real"]
    p["insights"].write_text(m.insights_to_prompt(m.generate_insights(feats), note=insights_note(mode, real)))
    meta = {"trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": mode,
            "rows_used": int(len(feats)), "real_posts": real, "best_model": best,
            "metrics": {k: round(float(v), 4) for k, v in table.loc[best].items()},
            "baseline": {k: round(float(v), 4) for k, v in table.loc[m.BASELINE].items()}}
    p["meta"].write_text(json.dumps(meta, indent=2))
    return meta


def status(uid: int) -> dict | None:
    try:
        return json.loads(_paths(uid)["meta"].read_text())
    except (FileNotFoundError, ValueError):
        return None


def comparison(uid: int) -> pd.DataFrame | None:
    p = _paths(uid)["comparison"]
    return pd.read_csv(p, index_col=0) if p.exists() else None


def importance(uid: int) -> pd.Series | None:
    p = _paths(uid)["importance"]
    return pd.read_csv(p, index_col=0)["importance"] if p.exists() else None


def load_model(uid: int):
    """This person's model; trains one on first use (sample data until they upload their own)."""
    p = _paths(uid)["model"]
    if not p.exists():
        retrain(uid)
    return joblib.load(p)


def insights(uid: int) -> str:
    p = _paths(uid)["insights"]
    if not p.exists():
        try:
            retrain(uid)
        except ValueError:
            return "No performance data yet."
    text = p.read_text()
    who = dataset.audience_summary(uid)
    return text + (f"\n\nWho the audience is (from LinkedIn analytics): {who}" if who else "")


def score(uid: int, drafts: list[dict]) -> pd.DataFrame:
    """Predicted engagement rate for draft posts ({text, media_type, posted_at?})."""
    from .features import drafts_to_frame
    from .timeutil import now_local

    rows = [{"platform": "linkedin", "media_type": d.get("media_type") or "none", "text": d.get("text", ""),
             "posted_at": d.get("posted_at") or now_local().replace(tzinfo=None).isoformat()} for d in drafts]
    return m.rank_drafts(load_model(uid), drafts_to_frame(rows))


def best_times(uid: int, text: str, media_type: str = "none", top_n: int = 5) -> pd.DataFrame:
    from .features import drafts_to_frame

    row = drafts_to_frame([{"platform": "linkedin", "media_type": media_type, "text": text,
                            "posted_at": "2026-01-05T09:00"}]).iloc[0]
    return m.best_time_slots(load_model(uid), row, top_n=top_n)
