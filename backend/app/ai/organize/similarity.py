import numpy as np


def top_neighbor_pairs(
    vectors: dict[str, list[float]],
    *,
    k: int = 3,
    threshold: float = 0.55,
) -> list[tuple[str, str, float]]:
    ids = list(vectors)
    if len(ids) < 2:
        return []
    matrix = np.asarray([vectors[node_id] for node_id in ids], dtype=float)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    matrix = matrix / norms
    scores = matrix @ matrix.T
    best: dict[tuple[str, str], float] = {}
    for index, source in enumerate(ids):
        order = np.argsort(-scores[index])
        taken = 0
        for other in order:
            if other == index:
                continue
            score = float(scores[index, other])
            if score < threshold:
                break
            pair = tuple(sorted((source, ids[other])))
            best[pair] = max(score, best.get(pair, 0.0))
            taken += 1
            if taken >= k:
                break
    return [(left, right, score) for (left, right), score in best.items()]
