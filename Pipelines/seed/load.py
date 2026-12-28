"""Load seed CSVs into the graph (verified nodes) and PostgreSQL (census figures).

Communes come from seed/communes.csv (built by seed.build_communes from the HCP 2024 census).
Graph: (:Commune {id, name, name_ar, kind, province, region, population,
census_year, verified: true}) with
(:Commune)-[:PART_OF]->(:Commune) from arrondissement to préfecture d'arrondissements to city, then
(:Commune)-[:PART_OF]->(:Province {id, name, verified})-[:PART_OF]->(:Region {id, name, verified}).
Province covers provinces and préfectures. A city is a :Commune.
Province and Region carry population too: the sum of the communes in them (parts of a city are already in the city's figure).
PostgreSQL: census_population, one row per HCP code and census year.

Idempotent: graph writes MERGE on id; census rows are inserted once per (code, year).
Usage: uv run python -m seed.load
"""

import csv
from collections import Counter
from pathlib import Path

from db import pg
from db.db import ensure_unique_constraints, get_graph

COMMUNES = Path(__file__).parent / "communes.csv"
SOURCE = "HCP RGPH 2024 population légale"
BATCH = 500


def read_communes() -> list[dict]:
    with COMMUNES.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def top_population(rows: list[dict], level: str) -> dict[str, int]:
    """Population by province_code or region_code. Rows with a parent are parts of a city and would count twice."""
    totals: Counter = Counter()
    for r in rows:
        if not r["parent_code"]:
            totals[r[level]] += int(r["population"])
    return dict(totals)


def load_graph(rows: list[dict]) -> None:
    graph = get_graph()
    ensure_unique_constraints(graph, [("Commune", "id"), ("Province", "id"), ("Region", "id")])
    for i in range(0, len(rows), BATCH):
        graph.query(
            """
            UNWIND $rows AS r
            MERGE (c:Commune {id: r.code})
            SET c.name = r.name, c.name_ar = r.name_ar, c.kind = r.kind,
                c.province_code = r.province_code, c.province = r.province,
                c.region_code = r.region_code, c.region = r.region,
                c.population = toInteger(r.population), c.census_year = toInteger(r.census_year),
                c.verified = true, c.source = $source
            """,
            {"rows": rows[i:i + BATCH], "source": SOURCE},
        )
    links = [r for r in rows if r["parent_code"]]
    graph.query(
        """
        UNWIND $rows AS r
        MATCH (c:Commune {id: r.code}), (p:Commune {id: r.parent_code})
        MERGE (c)-[:PART_OF]->(p)
        """,
        {"rows": links},
    )
    # Only the top of each commune's own chain is linked to the province, so there is one path up from any place.
    graph.query(
        """
        UNWIND $rows AS r
        MERGE (g:Region {id: r.region_code})
        SET g.name = r.region, g.verified = true, g.source = $source
        MERGE (p:Province {id: r.province_code})
        SET p.name = r.province, p.verified = true, p.source = $source
        MERGE (p)-[:PART_OF]->(g)
        """,
        {"rows": list({r["province_code"]: r for r in rows}.values()), "source": SOURCE},
    )
    for label, level in (("Province", "province_code"), ("Region", "region_code")):
        graph.query(
            f"""
            UNWIND $rows AS r
            MATCH (n:{label} {{id: r.id}})
            SET n.population = r.population, n.census_year = $year
            """,
            {"rows": [{"id": k, "population": v} for k, v in top_population(rows, level).items()],
             "year": int(rows[0]["census_year"])},
        )
    graph.query(
        """
        UNWIND $rows AS r
        MATCH (c:Commune {id: r.code}), (p:Province {id: r.province_code})
        MERGE (c)-[:PART_OF]->(p)
        """,
        {"rows": [r for r in rows if not r["parent_code"]]},
    )


def load_census(rows: list[dict]) -> int:
    with pg.connect() as conn:
        pg.ensure_schema(conn)
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO census_population
                    (code, census_year, name, population, moroccans, foreigners, households, source)
                VALUES (%(code)s, %(census_year)s, %(name)s, %(population)s, %(moroccans)s,
                        %(foreigners)s, %(households)s, %(source)s)
                ON CONFLICT DO NOTHING
                """,
                [{**r, "source": SOURCE} for r in rows],
            )
        conn.commit()
        return conn.execute("SELECT count(*) FROM census_population").fetchone()[0]


def main() -> None:
    rows = read_communes()
    total = load_census(rows)
    load_graph(rows)
    count = get_graph().query("MATCH (c:Commune {verified: true}) RETURN count(c)").result_set[0][0]
    parts = get_graph().query("MATCH (:Commune)-[r:PART_OF]->(:Commune) RETURN count(r)").result_set[0][0]
    above = get_graph().query("""MATCH (c:Commune)-[:PART_OF*1..4]->(g:Region) RETURN count(DISTINCT c), count(c)""").result_set[0]
    size = [get_graph().query(f"MATCH (n:{label}) RETURN count(n)").result_set[0][0] for label in ("Province", "Region")]
    print(f"{len(rows)} seed rows: {count} verified Commune nodes, {parts} PART_OF links between them, "
          f"{size[0]} provinces, {size[1]} regions, {above[0]} communes reach a region by {above[1]} paths, "
          f"{total} census_population rows.")


if __name__ == "__main__":
    main()
