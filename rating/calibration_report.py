"""Tuning the scores on your ratings, and showing how well they agree with you."""

from config.settings import DB_PATH, FULL_TRUST_RATINGS, MIN_RATINGS
from db import ratings as R
from db.active_profile import active_profile_name
from db.calibrations import calibration_history, load_calibration, save_calibration
from scoring.calibration import apply_calibration_to_db, fit_calibration
from scoring.keyword_score import keyword_score


def _strength(rho) -> str:
    if rho is None:
        return "n/a"
    return "strong" if rho >= 0.6 else "moderate" if rho >= 0.3 else "weak" if rho > 0 else "none"


def _fit_rows(db_path: str, batch: int | None = None) -> list[dict]:
    rows = R.fit_rows(batch, db_path)
    for r in rows:
        if r["kw"] is None:
            r["kw"] = keyword_score(r["title"], r["description"])
    return rows


def recalibrate(batch: int | None = None, db_path: str = DB_PATH, show=print) -> dict | None:
    """Fit a new calibration to the saved ratings, add it to the history, rescore the database.

    batch=None uses every rating so far; a batch number uses only that batch.
    """
    rows = _fit_rows(db_path, batch)
    if len(rows) < MIN_RATINGS:
        show(f"\nYou have {len(rows)} usable rating(s); at least {MIN_RATINGS} are needed to tune the "
             "scores. Your ratings are saved. Run again to rate more.")
        return None

    cal = fit_calibration([(r["model"], r["kw"], r["rating"]) for r in rows], latest_batch_only=batch is not None)
    if cal is None:
        show("\nNone of the scores track your ratings well enough to tune them, so the calibration was "
             "left unchanged. This is usually a sign the model's prompt needs work, or that more "
             "ratings are needed. Your ratings are saved.")
        return None

    previous = load_calibration(db_path)
    save_calibration(cal, db_path)  # appended to the history; earlier fits are kept
    updated = apply_calibration_to_db(db_path, cal)
    _print_report(cal, rows, previous, calibration_history(db_path), updated, show)
    return cal


def _print_report(cal: dict, rows: list[dict], previous: dict, history: list[dict], updated: int, show) -> None:
    show("\n" + "=" * 72)
    show(f"CALIBRATION RESULT  ({cal['n']} ratings"
         f"{', latest batch only' if cal['latest_batch_only'] else ''}), profile '{active_profile_name()}'")
    show("How well each score ranks jobs like you did (1.0 = identical, 0 = unrelated):")
    show(f"  model alone     : {cal['spearman_model']}  ({_strength(cal['spearman_model'])})")
    show(f"  keywords alone  : {cal['spearman_keyword']}  ({_strength(cal['spearman_keyword'])})")
    show(f"  final (blended) : {cal['spearman_final']}  ({_strength(cal['spearman_final'])})   <- now used")
    show(f"Average distance from your ratings: model {cal['mae_model']} points -> final {cal['mae_final']} points")
    show(f"Blend: {round(cal['w_model'] * 100)}% model / {round((1 - cal['w_model']) * 100)}% keywords")
    if cal.get("trust", 1) < 1:
        show(f"With {cal['n']} ratings only {round(cal['trust'] * 100)}% of the fitted adjustment is used; the rest "
             f"stays at the defaults until you reach {FULL_TRUST_RATINGS} ratings.")
    if previous.get("fitted"):
        show(f"(Added as fit #{len(history)}. The previous fit, from {previous['fitted_at']} on "
             f"{previous['n']} ratings, stays in the history.)")
    else:
        show("(First fit. It takes over from the default blend.)")
    trend = [h["spearman_final"] for h in history if h.get("spearman_final") is not None]
    if len(trend) > 1:
        show("Agreement with you, fit by fit: " + " -> ".join(f"{t:g}" for t in trend[-8:]))
    show(f"Rescored {updated} jobs in the database with it.")

    worst = sorted(rows, key=lambda r: abs(r["model"] - r["rating"]), reverse=True)[:5]
    show("\nWhere the model disagreed with you most:")
    for r in worst:
        show(f"  model {r['model']:>4g}  vs  you {r['rating']:>4g}   {r['title'][:40]} - {r['company'][:22]}")
    if cal["n"] < 30:
        show(f"\nNote: {cal['n']} ratings is a rough guide. The result firms up as you rate more "
             "(around 50+ is much steadier).")
    show("=" * 72)


def show_calibration(show=print) -> None:
    """Print the calibration currently in use."""
    cal = load_calibration(DB_PATH)

    if not cal.get("fitted"):
        show(f"No calibration fitted yet (using the default 70% model / 30% keywords). "
             f"Rate at least {MIN_RATINGS} jobs with:  python -m tools.rating")
        return
    show(f"Calibration from {cal['fitted_at']} ({cal['n']} ratings"
         f"{', latest batch only' if cal['latest_batch_only'] else ''}), profile '{active_profile_name()}'")
    show(f"  Blend: {round(cal['w_model'] * 100)}% model / {round((1 - cal['w_model']) * 100)}% keywords, "
        f"then x{cal['a']} + {cal['b']}"
        + (f"  (pulled toward the defaults: {round(cal['trust'] * 100)}% of the fit used, "
            f"full at {FULL_TRUST_RATINGS} ratings)" if cal.get("trust", 1) < 1 else ""))
    show(f"  Agreement with your ratings: model {cal['spearman_model']} ({_strength(cal['spearman_model'])}), "
        f"keywords {cal['spearman_keyword']} ({_strength(cal['spearman_keyword'])}), "
        f"final {cal['spearman_final']} ({_strength(cal['spearman_final'])})")
    show(f"  Average distance from your ratings: model {cal['mae_model']} -> final {cal['mae_final']} points")

    history = calibration_history(DB_PATH)
    trend = [h["spearman_final"] for h in history if h.get("spearman_final") is not None]
    if len(trend) > 1:
        show(f"  {len(history)} fits so far; agreement with you, fit by fit: " + " -> ".join(f"{t:g}" for t in trend[-8:]))
