import os

from dotenv import load_dotenv
from falkordb import FalkorDB, Graph
from redis.exceptions import ResponseError

load_dotenv()

HOST = os.getenv("FALKORDB_HOST", "localhost")
PORT = int(os.getenv("FALKORDB_PORT", "6379"))
PASSWORD = os.getenv("FALKORDB_PASSWORD")
GRAPH_NAME = os.getenv("FALKORDB_GRAPH", "knowledge_graph")
# Set FALKORDB_SSL=true for managed/cloud instances that require TLS.
SSL = os.getenv("FALKORDB_SSL", "false").lower() == "true"


def get_graph() -> Graph:
    """Return the knowledge graph handle (a connection is made lazily on first query)."""
    client = FalkorDB(host=HOST, port=PORT, password=PASSWORD, ssl=SSL)
    return client.select_graph(GRAPH_NAME)


def ensure_unique_constraints(graph: Graph, pairs: list[tuple[str, str]]) -> None:
    """Create a range index plus a unique constraint for each (label, property). Idempotent.

    FalkorDB requires the index before the constraint, and constraints finish building asynchronously.
    """
    for label, prop in pairs:
        for create in (graph.create_node_range_index, graph.create_node_unique_constraint):
            try:
                create(label, prop)
            except ResponseError as e:
                if "already" not in str(e).lower():
                    raise


def verify_connection() -> None:
    graph = get_graph()
    graph.query("RETURN 1")
    print(f"Connected to FalkorDB graph '{GRAPH_NAME}' at {HOST}:{PORT}.")


if __name__ == "__main__":
    verify_connection()
