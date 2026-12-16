"""One test cell: one profile, one model, one posting. Run by runner.py as a subprocess, not by hand.

A profile is fixed when the config loads, and the model is fixed when scoring.model_score is imported, so each
(profile, model) pair needs a fresh Python process. This worker calls the program's own create_application()
and only watches it (wrapping its model call and its steps to record what came back); it changes no behavior.
Writes result.json next to the documents.
"""

import argparse
import json
import time
import traceback
from pathlib import Path


def _run(args, out: Path, result: dict) -> None:
    from documents import create
    from documents.bridges import BRIDGE_SCHEMA
    from documents.cover_letter import LETTER_SCHEMA
    from documents.modes import choose_mode
    from documents.tailor_resume import TAILOR_SCHEMA
    from llm import ollama_client
    from config.settings import ACTIVE_PROFILE
    from scoring.resume_loader import load_resume
    from llm.ollama_client import MODEL

    result["model_used"], result["profile_used"] = MODEL, ACTIVE_PROFILE
    if ACTIVE_PROFILE != args.profile:
        raise RuntimeError(f"asked for profile '{args.profile}' but '{ACTIVE_PROFILE}' was loaded")

    job = json.loads(Path(args.job_file).read_text(encoding="utf-8"))
    resume = load_resume()
    if args.compat == "own" and args.mode in ("bridge", "auto") and not (job.get("gaps") or job.get("compat_missing")):
        from devtools.model_test import prep   # this model works out its own gaps and compatibility first
        result["prep"] = prep.compute(job)
        job.update({k: result["prep"][k] for k in prep.KEYS})
    mode, why = choose_mode(job, args.mode)
    result.update(mode=mode, mode_why=why)

    calls = result["ask_calls"] = []
    kinds = {id(TAILOR_SCHEMA): "tailor", id(LETTER_SCHEMA): "letter", id(BRIDGE_SCHEMA): "bridge"}
    real_ask = ollama_client.ask_json

    def watched_ask(prompt, schema, *more):
        record = {"kind": kinds.get(id(schema), "other"), "prompt_chars": len(prompt)}
        calls.append(record)
        started = time.time()
        try:
            record["response"] = real_ask(prompt, schema, *more)
            return record["response"]
        except Exception as e:
            record["error"] = f"{type(e).__name__}: {e}"
            raise
        finally:
            record["seconds"] = round(time.time() - started, 2)

    captured = {}

    def watch(name):
        real = getattr(create, name)

        def wrapper(*a, **k):
            captured[name] = real(*a, **k)
            return captured[name]
        setattr(create, name, wrapper)

    ollama_client.ask_json = watched_ask
    for name in ("suggest_bridges", "tailor_resume", "write_cover_letter"):
        watch(name)

    folder = create.create_application(job, out_root=out / "docs", force=True, mode=args.mode, review=False)

    tailored = captured.get("tailor_resume") or {}
    paragraphs, warnings = captured.get("write_cover_letter") or ([], [])
    result.update(
        folder=str(folder.relative_to(out)) if folder else None,
        files=sorted(f.name for f in folder.iterdir()) if folder else [],
        bridges=captured.get("suggest_bridges") or [],
        tailored=tailored,
        # the program silently keeps your original summary when the model's is rejected; show that here
        summary_fallback=bool(tailored) and mode != "boilerplate" and tailored.get("summary") == resume.get("summary", ""),
        paragraphs=paragraphs,
        letter_words=len(" ".join(paragraphs).split()),
        warnings=warnings,
    )


def main() -> None:
    p = argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument("--profile", required=True)   # read by the config loader from the command line
    p.add_argument("--job-file", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--mode", default="standard")
    p.add_argument("--compat", choices=("frozen", "own"), default="frozen")
    args = p.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    result = {"profile": args.profile, "mode_requested": args.mode, "compat": args.compat, "ok": False, "error": None}
    started = time.time()
    try:
        _run(args, out, result)
        result["ok"] = True
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        result["traceback"] = traceback.format_exc()
    finally:
        result["seconds"] = round(time.time() - started, 1)
        (out / "result.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
