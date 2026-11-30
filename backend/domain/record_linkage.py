"""Fellegi–Sunter agreement weights with finite Laplace-smoothed odds."""
from hashlib import sha256
import json
import math

from core.errors import DomainError
from domain.comparison_fields import FEATURES, encoding


def estimate_weights(history):
    match = [row for row in history if row["same_person"]]
    nonmatch = [row for row in history if not row["same_person"]]
    if min(len(match), len(nonmatch)) < 10:
        raise DomainError(409, "Linkage history needs ten confirmed and ten rejected examples")
    ratios = []
    for name in FEATURES:
        m = (1 + sum(row[name] for row in match)) / (2 + len(match))
        u = (1 + sum(row[name] for row in nonmatch)) / (2 + len(nonmatch))
        ratios.append((math.log((1 - m) / (1 - u)), math.log(m / u)))
    return ratios


def select(evidence, people, history):
    weights = estimate_weights(history)
    ranked = []
    for entry in people:
        agreement = encoding(evidence, entry)
        score = sum(parts[int(same)] for parts, same in zip(weights, agreement, strict=True))
        if score >= 0.0:
            ranked.append({"code": entry["code"], "log_likelihood_ratio": round(score, 6),
                           "needs_attestation": score < 3.5 or not all(agreement)})
    ranked.sort(key=lambda person: (-person["log_likelihood_ratio"], person["code"]))
    fingerprint = sha256(json.dumps(history, sort_keys=True).encode()).hexdigest()
    return ranked[:8], fingerprint
