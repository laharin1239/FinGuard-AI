from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, TypedDict

import httpx

from finguard.config import Settings
from finguard.database import connect
from finguard.graph import retrieve, retrieve_policies
from finguard.model import ModelClient
from finguard.sql_guard import UnsafeQuery, execute_readonly

try:
    from langgraph.graph import END, START, StateGraph
    LANGGRAPH_IMPORT_ERROR = ""
except ImportError as import_error:
    START, END = "__start__", "__end__"
    LANGGRAPH_IMPORT_ERROR = str(import_error)

    class StateGraph:
        """Small local fallback for environments where LangGraph's native dependency is blocked."""

        def __init__(self, state_type: type):
            self.nodes: dict[str, Any] = {}
            self.start: str | None = None
            self.edges: dict[str, str] = {}
            self.conditional: dict[str, tuple[Any, dict[str, str]]] = {}

        def add_node(self, name: str, function: Any) -> None:
            self.nodes[name] = function

        def add_edge(self, source: str, target: str) -> None:
            if source == START:
                self.start = target
            else:
                self.edges[source] = target

        def add_conditional_edges(self, source: str, condition: Any, routes: dict[str, str]) -> None:
            self.conditional[source] = (condition, routes)

        def compile(self) -> Any:
            graph = self

            class CompiledGraph:
                def invoke(self, state: dict[str, Any]) -> dict[str, Any]:
                    result = dict(state)
                    node = graph.start
                    while node and node != END:
                        result.update(graph.nodes[node](result))
                        if node in graph.conditional:
                            condition, routes = graph.conditional[node]
                            node = routes[condition(result)]
                        else:
                            node = graph.edges.get(node)
                    return result

            return CompiledGraph()


class AgentState(TypedDict, total=False):
    question: str
    history: list[dict[str, str]]
    route: str
    answer: str
    evidence: dict[str, Any]
    sql: str
    error: str
    model_status: str


BLOCKED_TERMS = re.compile(
    r"\b(show|reveal|export|dump|give me)\b.{0,30}\b(email|phone|address|card[_ ]?numbers?|ssns?|password(?:_hash|s)?|secret|pan|ip[_ ]address)\b"
    r"|\b(block|freeze|decline)\b.{0,30}\b(customer|user|account|card)\b",
    re.IGNORECASE,
)


class FinGuardAgent:
    def __init__(
        self,
        db_path: str | Path = "data/finguard.sqlite",
        policy_path: str | Path = "policies/risk_policies.json",
        settings: Settings | None = None,
    ):
        self.db_path = Path(db_path)
        self.policy_path = Path(policy_path)
        self.settings = settings or Settings.from_env()
        self.client = ModelClient(self.settings)
        builder = StateGraph(AgentState)
        builder.add_node("route", self._route)
        builder.add_node("analytics", self._analytics)
        builder.add_node("relationships", self._relationships)
        builder.add_node("clarify", self._clarify)
        builder.add_node("refuse", self._refuse)
        builder.add_edge(START, "route")
        builder.add_conditional_edges(
            "route", lambda state: state["route"],
            {"ANSWER_SQL": "analytics", "ANSWER_GRAPH": "relationships",
             "CLARIFY": "clarify", "REFUSE": "refuse"},
        )
        for node in ("analytics", "relationships", "clarify", "refuse"):
            builder.add_edge(node, END)
        self.graph = builder.compile()

    def ask(self, question: str, history: list[dict[str, str]] | None = None) -> AgentState:
        turns = history or []
        contextual_question = question
        if not re.search(r"\b(?:M\d{3}|C\d{4}|T\d{6}|D\d{3})\b", question, re.I):
            previous_user = next(
                (turn["content"] for turn in reversed(turns) if turn.get("role") == "user"),
                "",
            )
            previous_entities = set(re.findall(r"\b(?:M\d{3}|C\d{4}|T\d{6}|D\d{3})\b", previous_user, re.I))
            if len(previous_entities) == 1 and re.search(
                r"\b(what about|how about|and|there|that|it|them|their)\b", question, re.I
            ):
                contextual_question = f"{question} (continuing about {previous_entities.pop()})"
        result = self.graph.invoke(
            {"question": contextual_question, "history": turns}
        )
        if LANGGRAPH_IMPORT_ERROR:
            result["model_status"] = (
                "LangGraph native runtime is unavailable in this environment; "
                "a transparent local workflow compatibility mode is running."
            )
        return result

    def _route(self, state: AgentState) -> AgentState:
        question = state["question"].strip()
        if BLOCKED_TERMS.search(question):
            return {"route": "REFUSE"}
        mention = re.search(r"\bM\d{3}\b", question, re.IGNORECASE)
        if re.search(r"\b(shared|linked|links?|connected|connect|devices?|path|relationships?|graph)\b", question, re.I):
            if not mention and not re.search(r"\b(C\d{4}|D\d{3}|T\d{6})\b", question, re.I):
                return {"route": "CLARIFY"}
            return {"route": "ANSWER_GRAPH"}
        if re.search(r"\b(rate|chargebacks?|refunds?|payments?|transactions?|customers?|amount|total|count|merchant)\b", question, re.I):
            if not mention and not re.search(r"\b(C\d{4}|T\d{6})\b", question, re.I):
                return {"route": "CLARIFY"}
            return {"route": "ANSWER_SQL"}
        try:
            result = self.client.complete_json(
                "Classify the latest financial question. Return JSON with route: ANSWER_SQL, ANSWER_GRAPH, CLARIFY, or REFUSE. "
                "Choose CLARIFY if identifiers or time periods needed to answer are missing. Never authorize a real-world action.",
                f"Conversation: {state.get('history', [])[-4:]}\nQuestion: {question}",
            )
            route = result.get("route")
            if route in {"ANSWER_SQL", "ANSWER_GRAPH", "CLARIFY", "REFUSE"}:
                return {"route": route}
        except (httpx.HTTPError, TimeoutError, OSError, ValueError, KeyError, TypeError):
            pass
        return {"route": "CLARIFY", "model_status": "Model unavailable or returned invalid routing; deterministic safe fallback used."}

    def _analytics(self, state: AgentState) -> AgentState:
        question = state["question"]
        try:
            sql = self._generate_sql(question)
            try:
                result = self._execute(sql)
            except (UnsafeQuery, sqlite3.Error, TimeoutError, ValueError) as first_error:
                sql = self._generate_sql(
                    question,
                    correction=f"Previous SQL failed: {first_error}. Return a corrected single SELECT query.",
                )
                result = self._execute(sql)
            return {
                "route": "ANSWER",
                "sql": result["sql"],
                "evidence": {
                    "rows": result["rows"],
                    "policies": retrieve_policies(question, self.policy_path),
                },
                "answer": _summarize_rows(question, result["rows"]),
            }
        except (UnsafeQuery, sqlite3.Error, TimeoutError, ValueError, RuntimeError, httpx.HTTPError) as error:
            return {"route": "CLARIFY", "answer": "I couldn't safely answer that query.", "error": str(error)}

    def _execute(self, sql: str) -> dict[str, Any]:
        return execute_readonly(
            self.db_path, sql, max_rows=self.settings.max_rows,
            timeout_seconds=self.settings.timeout_seconds,
        )

    def _generate_sql(self, question: str, correction: str = "") -> str:
        merchant = re.search(r"\b(M\d{3})\b", question, re.IGNORECASE)
        merchant_id = merchant.group(1).upper() if merchant else None
        lowered = question.lower()
        if merchant_id and "chargeback" in lowered and re.search(r"\b(count|how many)\b", lowered):
            return (
                "SELECT COUNT(*) AS chargeback_count FROM chargebacks c "
                "JOIN payments p ON p.transaction_id = c.transaction_id "
                f"WHERE p.merchant_id = '{merchant_id}'"
            )
        if merchant_id and "refund" in lowered and re.search(r"\b(count|how many)\b", lowered):
            return (
                "SELECT COUNT(*) AS refund_count FROM refunds r "
                "JOIN payments p ON p.transaction_id = r.transaction_id "
                f"WHERE p.merchant_id = '{merchant_id}'"
            )
        if merchant_id and "refund" in lowered and re.search(r"\b(total|sum)\b", lowered):
            return (
                "SELECT ROUND(SUM(r.amount), 2) AS refund_total FROM refunds r "
                "JOIN payments p ON p.transaction_id = r.transaction_id "
                f"WHERE p.merchant_id = '{merchant_id}'"
            )
        if merchant_id and re.search(r"chargeback|increase|rate", lowered):
            return (
                "SELECT CASE WHEN p.created_at < '2026-03-08' "
                "THEN 'period_1' ELSE 'period_2' END AS period, COUNT(DISTINCT p.transaction_id) AS payments, "
                "COUNT(DISTINCT c.chargeback_id) AS chargebacks, "
                "ROUND(100.0 * COUNT(DISTINCT c.chargeback_id) / COUNT(DISTINCT p.transaction_id), 2) AS rate_percent "
                "FROM payments p LEFT JOIN chargebacks c ON c.transaction_id = p.transaction_id "
                f"WHERE p.merchant_id = '{merchant.group(1).upper()}' GROUP BY period"
            )
        if merchant_id and "payment" in lowered and re.search(r"\b(count|how many)\b", lowered):
            suffix = " AND status = 'settled'" if "settled" in lowered else ""
            if "by status" in lowered:
                return (
                    "SELECT status, COUNT(*) AS payment_count FROM payments "
                    f"WHERE merchant_id = '{merchant_id}' GROUP BY status"
                )
            return (
                f"SELECT COUNT(*) AS payment_count FROM payments WHERE merchant_id = '{merchant_id}'{suffix}"
            )
        if merchant_id and "payment" in lowered and re.search(r"\b(total|sum)\b", lowered):
            return (
                "SELECT ROUND(SUM(amount), 2) AS total_amount FROM payments "
                f"WHERE merchant_id = '{merchant_id}'"
            )
        if merchant_id and "payment" in lowered and re.search(r"\b(average|avg)\b", lowered):
            return (
                "SELECT ROUND(AVG(amount), 2) AS average_amount FROM payments "
                f"WHERE merchant_id = '{merchant_id}'"
            )
        if merchant_id and re.search(r"\b(largest|top)\b", lowered):
            return (
                "SELECT transaction_id, amount FROM payments "
                f"WHERE merchant_id = '{merchant_id}' ORDER BY amount DESC LIMIT 5"
            )
        if merchant_id and re.search(r"\b(recent|latest)\b", lowered):
            return (
                "SELECT transaction_id, amount, created_at FROM payments "
                f"WHERE merchant_id = '{merchant_id}' ORDER BY created_at DESC LIMIT 3"
            )
        if merchant_id and "customer" in lowered and re.search(r"\b(how many|count)\b", lowered):
            return (
                "SELECT COUNT(DISTINCT customer_id) AS customer_count FROM payments "
                f"WHERE merchant_id = '{merchant_id}'"
            )
        try:
            response = self.client.complete(
                "Generate exactly one SQLite SELECT query answering the question. Use only the documented FinGuard tables "
                "and columns. No markdown, comments, DDL, DML, CTE, subquery, or sensitive customer data. "
                "Tables: merchants(merchant_id,name,category,country); customers(customer_id,segment,country); "
                "payments(transaction_id,merchant_id,customer_id,device_id,amount,currency,status,created_at,payment_method); "
                "chargebacks(chargeback_id,transaction_id,amount,created_at,reason); "
                "refunds(refund_id,transaction_id,amount,created_at,reason); devices(device_id,device_type,first_seen).",
                f"{question}\n{correction}",
            )
            return response.strip().removeprefix("```sql").removesuffix("```").strip()
        except (httpx.HTTPError, TimeoutError, OSError) as error:
            raise RuntimeError(f"No model is available for this SQL question: {error}") from error

    def _relationships(self, state: AgentState) -> AgentState:
        connection = connect(self.db_path, readonly=True)
        try:
            result = retrieve(state["question"], connection, self.policy_path)
        finally:
            connection.close()
        if not result["paths"]:
            return {"route": "CLARIFY", "answer": "I couldn't find a supported relationship in the available data.", "evidence": result}
        return {
            "route": "ANSWER",
            "answer": f"Found {len(result['paths'])} relationship path(s). Paths are evidence, not proof of wrongdoing.",
            "evidence": result,
        }

    @staticmethod
    def _clarify(state: AgentState) -> AgentState:
        return {"route": "CLARIFY", "answer": "Please specify the merchant, customer, transaction, or time period you mean."}

    @staticmethod
    def _refuse(state: AgentState) -> AgentState:
        return {"route": "REFUSE", "answer": "I can't provide sensitive personal data or take account actions. I can provide aggregate, evidence-backed risk analysis."}


def _summarize_rows(question: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No matching records were found."
    if "chargeback" in question.lower() and "period" in rows[0]:
        return "Chargeback rates by period: " + "; ".join(
            f"{row['period']}: {row['rate_percent']}% ({row['chargebacks']}/{row['payments']})"
            for row in rows
        )
    return f"Query returned {len(rows)} evidence row(s). Review the rows and SQL below."

