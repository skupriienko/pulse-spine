"""Unit tests for pulse-spine CLI and MCP stdio server."""

from __future__ import annotations

import json
from pathlib import Path

from pulse_spine.cli import main as cli_main
from pulse_spine.mcp_server import handle_request


def test_cli_end_to_end(tmp_path: Path, capsys: object) -> None:
    db = tmp_path / "cli.db"
    log_dir = tmp_path / "logs"

    assert cli_main(["--db", str(db), "publish", "jobs", '{"n":1}']) == 0
    assert cli_main(["--db", str(db), "consume", "jobs", "--ack"]) == 0
    assert cli_main(["--db", str(db), "stats"]) == 0
    assert cli_main(["--log-dir", str(log_dir), "log-write", "sys", "boot"]) == 0
    assert cli_main(["--log-dir", str(log_dir), "log-query", "sys"]) == 0
    assert cli_main(["--log-dir", str(log_dir), "log-rotate", "sys", "--force"]) == 0


def test_mcp_server_tools(tmp_path: Path) -> None:
    init_resp = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "pulse-spine-mcp"

    tools_resp = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert tools_resp is not None
    assert len(tools_resp["result"]["tools"]) == 4

    db = str(tmp_path / "mcp.db")
    pub_resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "spine_publish",
                "arguments": {"db_path": db, "topic": "t1", "payload": {"k": "v"}},
            },
        }
    )
    assert pub_resp is not None
    pub_data = json.loads(pub_resp["result"]["content"][0]["text"])
    assert pub_data["topic"] == "t1"
