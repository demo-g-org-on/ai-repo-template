#!/usr/bin/env bash
# Checks that this runner can reach the Holistic AI REST API and MCP with the
# organization's settings. Prints only names, status codes and tool names:
# the repo is public, so its Actions logs are too. Never print keys or bodies.
#
# Needs: HAI_API_BASE_URL, HAI_MCP_URL, HAI_INTAKE_WORKFLOW_ID, HAI_API_KEY, HAI_MCP_BOT_KEY

set -uo pipefail
fail=0

echo "== Settings"
for v in HAI_API_BASE_URL HAI_MCP_URL HAI_INTAKE_WORKFLOW_ID HAI_API_KEY HAI_MCP_BOT_KEY; do
  if [ -z "${!v:-}" ]; then echo "::error::$v is not set"; fail=1; else echo "$v: set"; fi
done
[ "$fail" -eq 0 ] || exit 1

echo "== REST API: read the intake form"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 \
  -H "Authorization: Bearer $HAI_API_KEY" \
  "$HAI_API_BASE_URL/intake-workflows/$HAI_INTAKE_WORKFLOW_ID/form")
echo "GET /intake-workflows/{id}/form: HTTP $code"
[ "$code" = "200" ] || { echo "::error::REST API check failed (HTTP $code)"; fail=1; }

echo "== MCP: initialize, then list tools"
hdrs=$(mktemp); body=$(mktemp)
mcp() {  # $1 = JSON-RPC body; uses $sid when set
  curl -s --max-time 30 -D "$hdrs" -o "$body" -w '%{http_code}' -X POST "$HAI_MCP_URL" \
    -H "Authorization: Bearer $HAI_MCP_BOT_KEY" \
    -H "Content-Type: application/json" \
    -H "Accept: application/json, text/event-stream" \
    ${sid:+-H "Mcp-Session-Id: $sid"} \
    -d "$1"
}
sid=""
code=$(mcp '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"check-hai","version":"1.0"}}}')
echo "initialize: HTTP $code"
if [ "$code" = "200" ]; then
  sid=$(grep -i '^mcp-session-id:' "$hdrs" | head -1 | cut -d' ' -f2 | tr -d '\r')
  mcp '{"jsonrpc":"2.0","method":"notifications/initialized"}' >/dev/null
  code=$(mcp '{"jsonrpc":"2.0","id":2,"method":"tools/list"}')
  echo "tools/list: HTTP $code"
  # The reply is JSON or a server-sent event ("data: {...}"); take the JSON either way.
  tools=$(sed -n 's/^data: //p; /^{/p' "$body" | jq -r '.result.tools[]?.name' 2>/dev/null)
  if [ "$code" = "200" ] && [ -n "$tools" ]; then
    echo "Tools: $(echo "$tools" | paste -sd, -)"
  else
    echo "::error::MCP tools/list failed (HTTP $code)"; fail=1
  fi
else
  echo "::error::MCP initialize failed (HTTP $code)"; fail=1
fi
rm -f "$hdrs" "$body"

[ "$fail" -eq 0 ] && echo "All checks passed."
exit "$fail"
