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
    text = (await call("query_graph", cypher="""MATCH (n:Commune {id: "6141010"}) MATCH (t:Tender)-[:LOCATED_IN]->()-[:PART_OF*0..4]->(n)
                                                RETURN count(t)"""))[0]
    check("the query form that loses rows gets a warning", "WARNING" in text, text)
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
