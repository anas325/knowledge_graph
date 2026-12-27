"""
The graph server for Claude subagents in an eval: the same tools, a log of its own (EVAL_LOG) and a fixed date (EVAL_TODAY), so real use is
not mixed in and every agent works with the date of the fact lists. Started from an agent definition, not by hand.
"""

import os
import re
from pathlib import Path

from agent_tools import server

server.LOG = Path(os.environ["EVAL_LOG"])
real = server._do


def fixed_date(search, *args) -> str:
    return re.sub(r"today is \d{4}-\d\d-\d\d", f"today is {os.environ['EVAL_TODAY']}", real(search, *args))


server._do = fixed_date

if __name__ == "__main__":
    server.mcp.run()
