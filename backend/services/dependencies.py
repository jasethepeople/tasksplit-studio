from __future__ import annotations

from collections import defaultdict, deque
from typing import Iterable


def analyze_graph(components: list[dict], edges: list[dict]) -> dict:
    ids = {component["id"] for component in components}
    by_id = {component["id"]: component for component in components}
    dependencies: dict[str, set[str]] = {item: set() for item in ids}
    dependents: dict[str, set[str]] = {item: set() for item in ids}
    valid_edges = []
    for edge in edges:
        node, dependency = edge["component_id"], edge["dependency_component_id"]
        if node not in ids or dependency not in ids:
            continue
        dependencies[node].add(dependency)
        dependents[dependency].add(node)
        valid_edges.append(edge)

    indegree = {node: len(values) for node, values in dependencies.items()}
    queue = deque(sorted(node for node, degree in indegree.items() if degree == 0))
    order = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for dependent in sorted(dependents[node]):
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                queue.append(dependent)
    cycle_nodes = sorted(node for node, degree in indegree.items() if degree > 0)
    orphaned = sorted(node for node, values in dependencies.items() if not values and not dependents[node])

    ready = [
        component for component in components
        if component.get("status") not in {"completed", "rejected"}
        and all(by_id[dep].get("status") == "completed" for dep in dependencies[component["id"]])
    ]
    levels: dict[str, int] = {}
    if not cycle_nodes:
        for node in order:
            levels[node] = max((levels.get(dep, 0) + 1 for dep in dependencies[node]), default=0)
    critical_path = []
    if levels:
        end = max(levels, key=lambda node: levels[node])
        critical_path.append(end)
        while dependencies[end]:
            candidates = [dep for dep in dependencies[end] if levels.get(dep, 0) == levels[end] - 1]
            if not candidates:
                break
            end = sorted(candidates)[0]
            critical_path.append(end)
        critical_path.reverse()

    return {
        "nodes": components,
        "edges": valid_edges,
        "recommended_order": order if not cycle_nodes else [],
        "cycle_nodes": cycle_nodes,
        "orphaned": orphaned,
        "ready": [component["id"] for component in ready],
        "critical_path": critical_path,
        "unapproved_edges": [edge["id"] for edge in valid_edges if not edge.get("approved")],
    }


def ensure_no_cycle(components: list[dict], edges: list[dict], component_id: str, dependency_id: str) -> None:
    if component_id == dependency_id:
        raise ValueError("A component cannot depend on itself")
    graph = defaultdict(set)
    for edge in edges:
        graph[edge["component_id"]].add(edge["dependency_component_id"])
    graph[component_id].add(dependency_id)
    stack = [dependency_id]
    visited = set()
    while stack:
        node = stack.pop()
        if node == component_id:
            raise ValueError("This dependency would create a circular dependency")
        if node in visited:
            continue
        visited.add(node)
        stack.extend(graph[node])


def topological_layers(components: list[dict], edges: list[dict]) -> list[list[str]]:
    graph = analyze_graph(components, edges)
    if graph["cycle_nodes"]:
        raise ValueError("Cannot order components while the graph contains a cycle")
    dependencies = {component["id"]: set() for component in components}
    for edge in edges:
        dependencies[edge["component_id"]].add(edge["dependency_component_id"])
    remaining = set(dependencies)
    layers: list[list[str]] = []
    completed: set[str] = set()
    while remaining:
        layer = sorted(node for node in remaining if dependencies[node] <= completed)
        if not layer:
            raise ValueError("Cannot order components while the graph contains a cycle")
        layers.append(layer)
        completed.update(layer)
        remaining.difference_update(layer)
    return layers
