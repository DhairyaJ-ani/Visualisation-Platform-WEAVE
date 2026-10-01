import numpy as np
from sklearn.cluster import AgglomerativeClustering


def cluster_vectors(vectors: dict[str, list[float]], distance_threshold: float) -> list[list[str]]:
    ids = list(vectors)
    if len(ids) < 2:
        return []
    matrix = np.asarray([vectors[node_id] for node_id in ids], dtype=float)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    matrix = matrix / norms
    model = AgglomerativeClustering(
        n_clusters=None,
        metric="cosine",
        linkage="average",
        distance_threshold=distance_threshold,
    )
    labels = model.fit_predict(matrix)
    grouped: dict[int, list[str]] = {}
    for node_id, label in zip(ids, labels):
        grouped.setdefault(int(label), []).append(node_id)
    return [members for members in grouped.values() if len(members) >= 2]
