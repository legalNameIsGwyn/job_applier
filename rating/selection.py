"""Which jobs you are asked to rate: spread over the whole score range."""

import random


def pick_batch(jobs: list[dict], n: int, rng: random.Random, rerate: bool = False) -> list[dict]:
    """n jobs spread evenly across the model-score range (one per slice), shuffled.
    Normal rating picks randomly within a slice; re-rating picks the one rated longest ago."""
    if len(jobs) <= n:
        batch = list(jobs)
    else:
        jobs = sorted(jobs, key=lambda j: j["model_score"])
        batch = []
        for i in range(n):
            lo, hi = i * len(jobs) // n, (i + 1) * len(jobs) // n
            if rerate:
                batch.append(min(jobs[lo:hi], key=lambda j: j["last_rated_at"]))
            else:
                batch.append(jobs[rng.randrange(lo, hi)])
    rng.shuffle(batch)
    return batch
