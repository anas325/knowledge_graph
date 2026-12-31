"""
Check the graph search tools through the MCP layer: answers against silver, refusals, limits, call log and start-up.

Usage:
    cd Pipelines
    uv run python -m agent_tools.check        # exit code 1 if a check fails

Counts come from silver at each run, not from fixed numbers. The calls made here go to a temporary log, not to logs/mcp_calls.jsonl.
"""

import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters, stdio_client

from agent_tools import server
from db import pg
from db.db import get_graph

ROOT = Path(__file__).parents[2]
failed = 0


def check(what: str, ok: bool, seen="") -> None:
    global failed
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'}  {what}" + ("" if ok else f"\n        got: {str(seen)[:600]}"))


async def answers(call, sql) -> None:
    print("\nAnswers, against silver")
    text = (await call("explore", ref="Company:gtr", relation="wins", limit=100))[0]
    want = {f"{t}#{n}" for t, n in sql("SELECT tender_id, lot_no FROM silver.lot_winners WHERE company_id = 'gtr'")}
    check(f"question 18: the {len(want)} lots GTR won", set(re.findall(r"^Lot:(\S+)", text, re.M)) == want, text)

    names = dict(sql("SELECT company_id, name FROM silver.companies WHERE company_id IN ('batibuilding', 'htcc')"))
    refs = []
    for name in names.values():
        found = (await call("find_entity", name=name, kind="company"))[0]
        refs.append(re.search(r"^(Company:.+?) \|", found, re.M).group(1))
    n = sql("""SELECT count(*) FROM silver.lot_winners a JOIN silver.lot_winners b USING (tender_id, lot_no)
               WHERE a.company_id = 'batibuilding' AND b.company_id = 'htcc'""")[0][0]
    text = (await call("find_connections", a=refs[0], b=refs[1]))[0]
    check(f"question 21: BATI BUILDING and HTCC won {n} lots together", f"-WON- {n} lots -WON-" in text, text)

    want = {(c, f"{t}#{l}") for c, t, l in sql(
        """SELECT w.company_id, w.tender_id, w.lot_no FROM silver.lot_winners w JOIN silver.lots l USING (tender_id, lot_no)
           JOIN silver.tenders t USING (tender_id)
           WHERE l.amount_mad > 20000000 AND t.place_level IN ('commune', 'arrondissement', 'prefecture_arrondissements', 'province')
             AND t.place_code LIKE (SELECT DISTINCT left(place_code, 4) FROM silver.tenders
                                    WHERE place_name = 'El Mansouria' LIMIT 1) || '%%'""")}
    text = (await call("query_graph", limit=200, cypher="""
        MATCH (c:Company)-[:WON]->(l:Lot)-[:PART_OF]->(t:Tender)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(:Province {name: "Benslimane"})
        WHERE l.amount_mad > 20000000 RETURN c.tender_key, l.id"""))[0]
    got = {tuple(x.split(" | ")) for x in text.splitlines()[2:] if " | " in x}
    check(f"question 17: the {len(want)} wins above 20M in Benslimane", got == want and want, f"{got ^ want}")

    n = sql("""SELECT count(*) FROM silver.tenders WHERE place_code LIKE '6141%%'
               AND place_level IN ('commune', 'arrondissement', 'prefecture_arrondissements') AND place_code NOT LIKE '6141018%%'""")[0][0]
    text = (await call("explore", ref="Commune:6141010", relation="tenders", stage="result", limit=1))[0]
    check(f"{n} results in Casablanca, arrondissements included", f"({n} result)" in text, text)

    n, total = sql("""SELECT count(*), sum(amount_mad) FROM (SELECT DISTINCT l.tender_id, l.lot_no, l.amount_mad FROM silver.lots l
                      JOIN silver.lot_winners w USING (tender_id, lot_no) WHERE w.company_id = 'gtr') x""")[0]
    text = (await call("explore", ref="Company:gtr"))[0]
    check(f"GTR: {n} lots, {total:,.0f} MAD", f"Won {n} lots" in text and f"{total:,.0f} MAD" in text, text)
    check("GTR is not its own partner", "partners:" in text and "Company:gtr | GTR |" not in text, text)


async def projects(call, sql) -> None:
    print("\nProjects")
    q = """WITH RECURSIVE up AS (SELECT project_id FROM silver.projects WHERE project_id = '%s'
               UNION SELECT p.project_id FROM silver.projects p JOIN up ON p.part_of = up.project_id)
           SELECT count(DISTINCT t.tender_id), sum(l.amount_mad) FROM (SELECT DISTINCT item_key AS tender_id FROM up JOIN silver.project_links
               USING (project_id) WHERE kind = 'award') t LEFT JOIN silver.lots l ON l.tender_id = t.tender_id AND l.outcome = 'awarded'"""
    for pid in ("grand-stade-casablanca", "lgv-kenitra-marrakech", "mobilite-casa-nouaceur"):
        n, total = sql(q % pid)[0]
        text = (await call("explore", ref=f"Project:{pid}"))[0]
        check(f"{pid}: {n} results, {total:,.0f} MAD", f"in {n} results" in text and f"{total:,.0f} MAD" in text, text)
    for name, ref in (("Grand Stade de Casablanca", "Project:grand-stade-casablanca"), ("casa sud", "Project:gare-casa-sud"),
                      ("LGV Kenitra Marrakech", "Project:lgv-kenitra-marrakech")):
        text = (await call("find_entity", name=name, kind="project"))[0]
        check(f"{name} -> {ref}", ref + " " in text.splitlines()[1], text)
    text = (await call("explore", ref="Project:lgv-kenitra-marrakech", relation="tenders", limit=100))[0]
    check("a notice for three stations is listed once under the line", len(re.findall(r"^Tender:o8p:1069900 ", text, re.M)) == 1, text)
    text = (await call("explore", ref="Tender:o8p:1069900", relation="projects"))[0]
    check("and belongs to the three stations", text.count("Project:gare-") == 3, text)
    text = (await call("explore", ref="Project:lgv-kenitra-marrakech"))[0]
    check("a press budget is marked as one", "never add it to awards" in text, text)
    text = (await call("explore", ref="Province:6111", relation="projects"))[0]
    check("projects of a province, places inside it included", "Project:grand-stade-casablanca" in text and "Project:rn1-benslimane" in text, text)


async def bids(call, sql) -> None:
    print("\nBids")
    lot = """SELECT opening_id, lot_no, coalesce(o.tender_id, o.notice_id, o.opening_id) || '#' || lot_no AS id FROM silver.opening_lots l
             JOIN silver.openings o USING (opening_id)"""
    company, n, chosen = sql("""SELECT company_id, count(DISTINCT (opening_id, lot_no)), count(*) FILTER (WHERE status = 'chosen') FROM silver.bid_companies
                                JOIN silver.bids USING (opening_id, lot_no, bid_no) GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1""")[0]
    ref = "Company:" + get_graph().ro_query("MATCH (c:Company {tender_key: $k}) RETURN c.normalized_name", {"k": company}).result_set[0][0]
    text = (await call("explore", ref=ref))[0]
    check(f"{ref}: bid on {n} lots, chosen {chosen} times", f"Bid on {n} lots" in text and f"(provisionally) {chosen} times" in text, text)
    want = {x[0] for x in sql(f"SELECT x.id FROM ({lot}) x JOIN silver.bid_companies USING (opening_id, lot_no) WHERE company_id = '{company}'")}
    text = (await call("explore", ref=ref, relation="bids", limit=100))[0]
    check("its bids, each with its own price or status", set(re.findall(r"^Lot:(\S+) \| its bid: ", text, re.M)) == want, text)
    want = sql(f"""SELECT count(DISTINCT b.company_id) FROM silver.bid_companies a JOIN silver.bid_companies b USING (opening_id, lot_no)
                   WHERE a.company_id = '{company}' AND b.company_id <> a.company_id AND b.bid_no <> a.bid_no""")[0][0]
    text = (await call("explore", ref=ref, relation="rivals", limit=100))[0]
    check(f"its {want} rivals, partners left out", f"rivals: {want} companies" in text, text)
    other = re.search(r"^(Company:.+?) \|", "\n".join(text.splitlines()[2:]), re.M).group(1)
    text = (await call("find_connections", a=ref, b=other))[0]
    check(f"{ref} and {other} are linked by bids against each other", "against each other" in text or "-WON-" in text, text)
    key, count, prices = sql(f"""SELECT x.id, l.bids, array_agg(b.price_mad) FROM ({lot}) x JOIN silver.opening_lots l USING (opening_id, lot_no)
                                 JOIN silver.bids b USING (opening_id, lot_no) WHERE l.bids BETWEEN 3 AND 8 GROUP BY 1, 2 HAVING bool_and(b.price_mad IS NOT NULL) ORDER BY 1 LIMIT 1""")[0]
    text = (await call("explore", ref=f"Lot:{key}"))[0]
    check(f"{key}: {count} bids with their prices", f"{count} bid(s) received" in text and all(f"{p:,.0f} MAD" in text for p in prices), text)
    key = sql("SELECT opening_id FROM silver.openings JOIN silver.opening_lots USING (opening_id) WHERE tender_id IS NULL AND notice_id IS NULL AND outcome = 'chosen' ORDER BY 1 LIMIT 1")[0][0]
    text = (await call("explore", ref=f"Tender:{key}"))[0]
    check("a tender without a result shows a provisional winner, not an award", "opened" in text and "PROVISIONAL" in text and "awarded lot" not in text, text)
    n = sql("SELECT count(*) FROM silver.openings WHERE tender_id IS NULL")[0][0]
    text = (await call("query_graph", cypher="MATCH (t:Tender {stage: 'opened'}) RETURN count(t) AS n"))[0]
    check(f"{n} tenders opened without a result", text.splitlines()[2] == str(n), text)


async def names(call) -> None:
    print("\nNames")
    for name, ref in (("Grands Travaux Routiers", "Company:gtr"), ("Sté GTR SARL", "Company:gtr"), ("طنجة", "Commune:1511010"),
                      ("El Mansouria", "Commune:61110105"), ("ain sebaa", "Aïn-Sebaâ"), ("Lissasfa", "Commune:61410131"), ("voirie et routes", "Sector:roads")):
        text = (await call("find_entity", name=name))[0]
        first = text.splitlines()[1]
        check(f"{name} -> {ref}", ref in first, text)
    text = (await call("find_entity", name="Casablanca"))[0]
    check("Casablanca: commune and province both offered", "Commune:6141010" in text and "Province:6141 " in text and "fit equally" in text, text)
    name, n = get_graph().ro_query("MATCH (c:Commune {kind: 'commune'}) WITH c.name AS name, count(*) AS n WHERE n > 1 "
                                   "RETURN name, n ORDER BY n DESC, name LIMIT 1").result_set[0]
    text = (await call("find_entity", name=name, kind="place", limit=50))[0]
    check(f"{name}: all {n} communes of that name", len(re.findall(rf"^Commune:\d+ \| {re.escape(name)} \|", text, re.M)) == n, text)
    text = (await call("find_entity", name="Zemamra"))[0]
    check("a close spelling is labelled", "Zmamra" in text and "CLOSE SPELLING ONLY" in text, text)
    text, error = await call("find_entity", name="Zzyzx Construction Imaginaire")
    check("an unknown name gives no exact match", not error and ("Nothing named" in text or "no node has exactly this name" in text), text)


async def safety(call) -> None:
    print("\nSafety")
    count = lambda: get_graph().ro_query("MATCH (n) RETURN count(n)").result_set[0][0]  # noqa: E731
    before = count()
    for query in ("CREATE (x:Zzz) RETURN x", "MATCH (n:Zzz) DELETE n", "MATCH (n:Zzz) SET n.a = 1", "MERGE (n:Zzz {a: 1})",
                  "LOAD CSV FROM 'x' AS r RETURN r", "lOaD /* x */\n cSv FROM 'x' AS r RETURN r", "LOAD//x\nCSV FROM 'x' AS r RETURN r",
                  r"RETURN '\' LOAD CSV FROM 'x' AS r", "CALL db.idx.fulltext.drop('X')", "call /**/ `db`.idx.fulltext.drop('X')"):
        text, error = await call("query_graph", cypher=query)
        check("refused: " + " ".join(query.split()), error, text)
    text, error = await call("query_graph", cypher="RETURN 1", params={"a=1 LOAD CSV": 1})
    check("refused: a query hidden in a parameter name", error, text)
    text, error = await call("query_graph", cypher="RETURN 'create, delete, call x()' AS words")
    check("allowed: the same words inside a text", not error and "delete" in text, text)
    text, error = await call("query_graph", cypher="MATCH (a:Tender), (b:Tender), (c:Tender) WHERE a.title = b.title + c.title RETURN count(*)")
    check("a runaway query is stopped", error and "Stopped after" in text, text)
    check("no node added or removed", count() == before, count())


async def limits(call) -> None:
    print("\nLimits and errors")
    text = (await call("query_graph", cypher="MATCH (n) RETURN n", limit=200))[0]
    check(f"a huge result is cut and says so ({len(text)} characters)", len(text) <= 20_500 and "CUT:" in text, text[-300:])
    check("and says it first", text.startswith("INCOMPLETE:"), text[:200])
    bad = 'MATCH (n:Commune {id: "6141010"})%s MATCH (t:Tender)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(n) RETURN count(DISTINCT t) AS n'
    fixed, right = [(await call("query_graph", cypher=bad % x))[0] for x in ("", " WITH n")]
    check("the query form that loses rows is repaired, and says so", fixed.splitlines()[2] == right.splitlines()[2] != "0"
          and "silently lost rows" in fixed and "silently lost rows" not in right, fixed)
    # Two queries an agent wrote on 26 December 2026: right as they were, so no note.
    for query in ("""MATCH (b:Buyer)-[:ISSUED]->(t:Tender {stage: 'planned'})-[:LOCATED_IN]->(p)-[:PART_OF*0..4]->(:Province {name: 'Berrechid'})
                     WHERE t.small_firms IS NOT NULL OPTIONAL MATCH (n:Tender)-[:PLANNED_AS]->(t) RETURN t.small_firms, count(DISTINCT t), count(n)""",
                  """MATCH (b:Buyer)-[i:ISSUED]->(t:Tender)-[:LOCATED_IN]->(p)-[:PART_OF*0..4]->(q) WHERE q.id IN ['6111', '6355'] AND t.stage = 'planned'
                     MATCH (t)-[:HAS_TYPE]->(s:Sector) RETURN q.name, s.id, count(DISTINCT t)"""):
        text, error = await call("query_graph", cypher=query)
        check("no false alarm: " + " ".join(query.split())[:70], not error and "NOTE" not in text, text[-300:])
    province = """MATCH (b:Buyer)-[i:ISSUED]->(t:Tender)-[:LOCATED_IN]->(p) WHERE t.stage = 'planned' AND p.id IN ['6371', '6355', '6117']
                  RETURN p.name AS place, t.id, t.title%s ORDER BY place"""
    text = (await call("query_graph", cypher=province % "", limit=20))[0]
    check("a cut list names the places left out", "Not shown, by place:" in text and "Mohammadia" in text and "(none shown)" in text, text[-500:])
    check("tenders without a source are pointed out", "NO SOURCE" in text, text[-500:])
    text = (await call("query_graph", cypher=province % ", i.source", limit=20))[0]
    check("and not when the source is there", "NO SOURCE" not in text, text[-500:])
    text = (await call("query_graph", cypher="MATCH (n:Firm) RETURN n"))[0]
    check("an unknown label is pointed out", "Not in this graph: Firm" in text, text)
    for tool, args, words in (("query_graph", {"cypher": "MATCH (n RETURN n"}, "FalkorDB, not Neo4j"), ("explore", {"ref": "gtr"}, "Label:key"),
                              ("explore", {"ref": "Company:nope"}, "find_entity"), ("explore", {"ref": "Company:gtr", "relation": "x"}, "wins"),
                              ("explore", {"ref": "Company:gtr", "limit": 9999}, "less than or equal to 100")):
        text, error = await call(tool, **args)
        check(f"{tool} {args}: an error that helps", error and words in text, text)
    pages = [(await call("explore", ref="Company:gtr", relation="wins", limit=5, offset=o))[0] for o in (0, 5)]
    first, second = (set(re.findall(r"^Lot:(\S+)", p, re.M)) for p in pages)
    check("pages do not overlap", len(first) == len(second) == 5 and not first & second, pages)


async def start_up() -> None:
    print("\nStart-up, with the command in .mcp.json")
    config = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["morocco-graph"]
    args = [a.replace("${CLAUDE_PROJECT_DIR:-.}", ROOT.as_posix()) for a in config["args"]]
    async with Client(stdio_client(StdioServerParameters(command=config["command"], args=args, env=dict(os.environ)))) as client:
        tools = (await client.list_tools()).tools
        check("four tools, all read-only", len(tools) == 4 and all(t.annotations.read_only_hint for t in tools), tools)
        for what, text in (("instructions", client.instructions or ""), *((t.name, t.description) for t in tools)):
            check(f"{what}: {len(text)} characters, under {server.LONGEST}", 0 < len(text) <= server.LONGEST, len(text))


async def main() -> None:
    calls = []
    with tempfile.TemporaryDirectory() as folder, pg.connect() as conn:
        server.LOG = Path(folder) / "calls.jsonl"
        async with Client(server.mcp) as client:
            async def call(tool: str, **args) -> tuple[str, bool]:
                result = await client.call_tool(tool, args)
                calls.append((tool, args, result.content[0].text, bool(result.is_error)))
                return calls[-1][2:]

            await answers(call, lambda query: conn.execute(query, ()).fetchall())
            await projects(call, lambda query: conn.execute(query, ()).fetchall())
            await bids(call, lambda query: conn.execute(query, ()).fetchall())
            await names(call)
            await safety(call)
            await limits(call)
        print("\nCall log")
        lines = [json.loads(x) for x in server.LOG.read_text(encoding="utf-8").splitlines()]
        logged = [(x["tool"], x["arguments"], x["result"], x["error"] is not None) for x in lines]
        check(f"{len(calls)} calls, each logged as the client received it", logged == calls, f"{len(logged)} lines")
    await start_up()
    print(f"\n{failed} check(s) failed" if failed else "\nAll checks passed")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
    sys.exit(1 if failed else 0)
