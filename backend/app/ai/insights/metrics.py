import hashlib
import json

import networkx as nx
from sqlalchemy.orm import Session

from app.models import AiNote, Edge, Node


def graph_hash(db: Session, workspace_id: str) -> str:
    nodes = [
        f"{row.id}:{hashlib.md5(((row.notes or '') + (row.tags_json or '') + (row.content_hash or '')).encode()).hexdigest()}"
        for row in db.query(Node.id, Node.notes, Node.tags_json, Node.content_hash)
        .filter(Node.workspace_id == workspace_id)
        .order_by(Node.id)
        .all()
    ]
    edges = [
        row.id
        for row in db.query(Edge.id)
        .filter(Edge.workspace_id == workspace_id, Edge.status == "active")
        .order_by(Edge.id)
        .all()
    ]
    notes = [
        f"{row.id}:{row.updated_at.isoformat() if row.updated_at else ''}"
        for row in db.query(AiNote).filter(AiNote.workspace_id == workspace_id).order_by(AiNote.id).all()
    ]
    raw = json.dumps({"nodes": nodes, "edges": edges, "notes": notes})
    return hashlib.sha256(raw.encode()).hexdigest()


def compute_metrics(node_ids: list[str], edges: list[tuple[str, str]]) -> dict:
    graph = nx.Graph()
    graph.add_nodes_from(node_ids)
    graph.add_edges_from(edges)
    count = graph.number_of_nodes()
    degree = {node: 0.0 for node in node_ids}
    between = {node: 0.0 for node in node_ids}
    if count > 1:
        degree = {node: float(value) for node, value in nx.degree_centrality(graph).items()}
        between = {node: float(value) for node, value in nx.betweenness_centrality(graph).items()}
    components = [sorted(component) for component in nx.connected_components(graph)]
    densities = []
    for component in components:
        if len(component) < 2:
            continue
        subgraph = graph.subgraph(component)
        densities.append({"nodes": component, "density": float(nx.density(subgraph))})
    hubs = [node for node, _score in sorted(degree.items(), key=lambda item: item[1], reverse=True) if degree[node] > 0][:3]
    return {
        "components": components,
        "degree_centrality": degree,
        "betweenness": between,
        "isolated": [node for node in node_ids if graph.degree(node) == 0],
        "bridge_nodes": sorted(nx.articulation_points(graph)),
        "component_density": densities,
        "hubs": hubs,
    }
