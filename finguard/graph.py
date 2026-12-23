from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import networkx as nx

ENTITY_PATTERN = re.compile(r"\b(M\d{3}|C\d{4}|T\d{6}|D\d{3})\b", re.IGNORECASE)


def build_graph(connection: sqlite3.Connection) -> nx.Graph:
    graph = nx.Graph()
    for row in connection.execute("SELECT merchant_id FROM merchants"):
        graph.add_node(row["merchant_id"], kind="merchant")
    for row in connection.execute("SELECT customer_id FROM customers"):
        graph.add_node(row["customer_id"], kind="customer")
    for row in connection.execute("SELECT device_id FROM devices"):
        graph.add_node(row["device_id"], kind="device")
    for row in connection.execute(
        "SELECT transaction_id, merchant_id, customer_id, device_id FROM payments"
    ):
        tx = row["transaction_id"]
        graph.add_node(tx, kind="transaction")
        for entity, relation in (
            (row["merchant_id"], "accepted"),
            (row["customer_id"], "paid"),
            (row["device_id"], "used"),
        ):
            graph.add_edge(tx, entity, relation=relation)
    return graph


def retrieve_policies(question: str, policy_path: str | Path) -> list[dict[str, str]]:
    documents = json.loads(Path(policy_path).read_text(encoding="utf-8"))
    terms = {word.lower() for word in re.findall(r"[a-z]{4,}", question)}
    scored = []
    for policy in documents:
        policy_terms = set(re.findall(r"[a-z]{4,}", (policy["title"] + " " + policy["text"]).lower()))
        score = len(terms & policy_terms)
        if score:
            scored.append((score, policy))
    return [
        {"id": policy["id"], "title": policy["title"], "text": policy["text"]}
        for _, policy in sorted(scored, key=lambda item: (-item[0], item[1]["id"]))[:2]
    ]


def retrieve(question: str, connection: sqlite3.Connection, policy_path: str | Path) -> dict[str, Any]:
    graph = build_graph(connection)
    mentions = [match.upper() for match in ENTITY_PATTERN.findall(question)]
    paths: list[dict[str, Any]] = []
    for left_index, left in enumerate(mentions):
        if left not in graph:
            continue
        for right in mentions[left_index + 1:]:
            if right not in graph or not nx.has_path(graph, left, right):
                continue
            nodes = nx.shortest_path(graph, left, right)
            paths.append(
                {
                    "nodes": nodes,
                    "relations": [
                        graph.edges[a, b]["relation"] for a, b in zip(nodes, nodes[1:])
                    ],
                }
            )
    if not paths and len(mentions) == 1 and mentions[0] in graph:
        entity = mentions[0]
        neighbors = sorted(graph.neighbors(entity))[:12]
        paths = [
            {
                "nodes": [entity, neighbor],
                "relations": [graph.edges[entity, neighbor]["relation"]],
            }
            for neighbor in neighbors
        ]
    return {
        "paths": paths,
        "policies": retrieve_policies(question, policy_path),
        "entities": mentions,
    }

