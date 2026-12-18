#!/usr/bin/env python3
"""Holistic AI intake steps of the Deploy pipeline.

  submit  Stage 2: submit ai-intake.json as an intake, then store the intake id,
          asset id and link as the repository's custom properties.
  status  Stage 3: pass only if the intake's workflow run has completed and the
          asset's sign-off decision field says Approved.
  check   Dry-run ai-intake.json against the form. Submits nothing.

Environment: HAI_API_BASE_URL, HAI_API_KEY, HAI_INTAKE_WORKFLOW_ID, GITHUB_REPOSITORY,
GITHUB_TOKEN (reads the custom properties) and, for submit, HAI_PROPERTIES_TOKEN
(an org token that may write them). Prints no secrets.
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ANSWERS_FILE = "ai-intake.json"
PROP_INTAKE, PROP_ASSET, PROP_URL = "hai-intake-id", "hai-asset-id", "hai-intake-url"
# The workflow copies the sign-off decision (Approved or Rejected) into this asset field.
DECISION_FIELD = "poc-test-Sign-off Decision"


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        fail(f"{name} is not set.")
    return value


def fail(message):
    print(f"::error::{message}")
    summary(f"**Failed:** {message}")
    sys.exit(1)


def summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def request(method, url, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            raw = res.read()
            return res.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"detail": raw[:300].decode(errors="replace")}


def hai(method, path, body=None):
    base = env("HAI_API_BASE_URL").rstrip("/")
    return request(method, base + path, env("HAI_API_KEY"), body)


def problem(body):
    if not isinstance(body, dict):
        return str(body)
    parts = [str(body.get(k)) for k in ("code", "detail", "requestId") if body.get(k)]
    return " / ".join(parts) or json.dumps(body)[:300]


# ---- GitHub custom properties ----

def read_properties():
    repo = env("GITHUB_REPOSITORY")
    status, body = request("GET", f"https://api.github.com/repos/{repo}/properties/values", env("GITHUB_TOKEN"))
    if status != 200:
        fail(f"Could not read the repository's custom properties (HTTP {status}).")
    return {p["property_name"]: p.get("value") for p in body}


def write_properties(values):
    repo = env("GITHUB_REPOSITORY")
    org, name = repo.split("/", 1)
    body = {
        "repository_names": [name],
        "properties": [{"property_name": k, "value": v} for k, v in values.items()],
    }
    status, res = request("PATCH", f"https://api.github.com/orgs/{org}/properties/values",
                          env("HAI_PROPERTIES_TOKEN"), body)
    return status, res


# ---- ai-intake.json ----

def load_answers():
    if not os.path.exists(ANSWERS_FILE):
        fail(f"{ANSWERS_FILE} is missing. Copilot writes it on each pull request; open a PR so it runs.")
    with open(ANSWERS_FILE, encoding="utf-8") as f:
        data = json.load(f)
    workflow_id = env("HAI_INTAKE_WORKFLOW_ID")
    if data.get("workflowId") != workflow_id:
        fail(f"{ANSWERS_FILE} is for intake workflow {data.get('workflowId')}, not {workflow_id}.")
    with open("README.md", "rb") as f:
        readme_sha = hashlib.sha256(f.read()).hexdigest()
    if data.get("readmeSha256") != readme_sha:
        fail("README.md changed after Copilot last wrote ai-intake.json, so the answers may be out of date. "
             "Open a pull request (any change) so Copilot updates it, then merge.")
    answers = [{"questionId": a["questionId"], "value": a["value"]}
               for a in data.get("answers", []) if a.get("value") not in (None, "", [])]
    labels = {a["questionId"]: a.get("readmeField") or a.get("question") or a["questionId"]
              for a in data.get("answers", [])}
    return workflow_id, {"answers": answers, "uploads": []}, labels


def dry_run(workflow_id, body, labels):
    status, res = hai("POST", f"/intake-workflows/{workflow_id}/check", body)
    if status != 200:
        fail(f"The intake check failed (HTTP {status}): {problem(res)}")
    if not res.get("ready"):
        lines = [f"- {labels.get(q, q)}: required, no answer" for q in res.get("open", [])]
        lines += [f"- {labels.get(i['questionId'], i['questionId'])}: {i['reason']}" for i in res.get("issues", [])]
        print("Not ready to submit:\n" + "\n".join(lines))
        summary("**Intake not ready to submit**\n\n" + "\n".join(lines))
        fail(f"The intake is not ready: {len(res.get('open', []))} required questions open, "
             f"{len(res.get('issues', []))} invalid answers. Answer them in README.md in a pull request.")
    print(f"Dry run: ready ({len(body['answers'])} answers).")
    return res


# ---- commands ----

def cmd_check():
    workflow_id, body, labels = load_answers()
    dry_run(workflow_id, body, labels)
    summary("**Intake dry run:** ready to submit.")


def cmd_submit():
    props = read_properties()
    if props.get(PROP_INTAKE):
        print(f"An intake was already submitted for this repository: {props.get(PROP_URL)}")
        summary(f"**Intake already submitted.** Not submitting again. [Open it]({props.get(PROP_URL)})")
        return
    workflow_id, body, labels = load_answers()
    dry_run(workflow_id, body, labels)

    # A POST to /intakes is not retry-safe: never retry it.
    status, res = hai("POST", f"/intake-workflows/{workflow_id}/intakes", body)
    if status != 201:
        fail(f"Submitting the intake failed (HTTP {status}): {problem(res)}")
    intake_id, asset_id, url = res["intakeId"], res["assetId"], res["url"]
    print(f"Submitted intake {intake_id} (asset {asset_id}): {url}")

    status, wres = write_properties({PROP_INTAKE: intake_id, PROP_ASSET: asset_id, PROP_URL: url})
    if status not in (200, 204):
        summary(f"**Intake submitted, but the ids were not saved.** Set these custom properties on the "
                f"repository by hand before the next merge, or it submits a second intake:\n\n"
                f"- {PROP_INTAKE}: `{intake_id}`\n- {PROP_ASSET}: `{asset_id}`\n- {PROP_URL}: {url}")
        fail(f"Saving the custom properties failed (HTTP {status}): {problem(wres)}")
    summary(f"**Intake submitted** and waiting for review in Holistic AI.\n\n"
            f"- Intake: [{intake_id}]({url})\n- Asset: `{asset_id}`\n\n"
            f"Saved as the repository's custom properties.")


def read_decision(asset_id):
    status, asset = hai("GET", f"/assets/{asset_id}")
    if status != 200:
        fail(f"Could not read the asset (HTTP {status}): {problem(asset)}")
    for section in (asset.get("fields") or {}).values():
        for field in section or []:
            if field.get("label") == DECISION_FIELD:
                return field.get("fieldText") or field.get("value") or ""
    return ""


def cmd_status():
    props = read_properties()
    asset_id = props.get(PROP_ASSET)
    if not asset_id:
        fail("No intake was submitted for this repository (custom property hai-asset-id is empty).")
    url = props.get(PROP_URL) or ""
    workflow_id = env("HAI_INTAKE_WORKFLOW_ID")

    status, res = hai("GET", f"/assets/{asset_id}/workflow-runs?limit=100")
    if status != 200:
        fail(f"Could not read the intake's workflow run (HTTP {status}): {problem(res)}")
    runs = [r for r in res.get("data", []) if r.get("workflow", {}).get("id") == workflow_id]
    if not runs:
        fail(f"Asset {asset_id} has no run of the intake workflow {workflow_id}.")
    run = runs[0]  # newest first

    rows = "\n".join(f"| {t['name']} | {t['statusLabel']} |" for t in run.get("tasks", []))
    table = f"| Task | Status |\n|---|---|\n{rows}"
    print(f"Intake run {run['reference']}: {run['statusLabel']}")
    for t in run.get("tasks", []):
        print(f"  {t['name']}: {t['statusLabel']}")

    if run["status"] == "completed":
        # A rejected sign-off also completes the run, so read the decision on the asset.
        decision = read_decision(asset_id)
        print(f"{DECISION_FIELD}: {decision or '(empty)'}")
        if decision == "Approved":
            summary(f"**Intake approved and signed off.** [Open the intake]({url})\n\n"
                    f"{DECISION_FIELD}: Approved\n\n{table}")
            print("Intake approved: production may proceed.")
            return
        reason = ("The sign-off was rejected in Holistic AI." if decision == "Rejected" else
                  f"The intake run completed but the asset has no sign-off decision "
                  f"({DECISION_FIELD} is {decision or 'empty'}).")
        summary(f"**{reason}** [Open the intake]({url})\n\n{table}")
        fail(reason + " Production needs an approved sign-off.")

    # A rejected intake looks like one still in review on the run, so look for its event.
    rejected, cursor = False, ""
    for _ in range(50):  # events come oldest first, 100 a page
        s, ev = hai("GET", "/events?types=intakeRejected&limit=100" + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else ""))
        if s != 200:
            break
        if asset_id in json.dumps(ev.get("data", [])):
            rejected = True
            break
        cursor = ev.get("nextCursor")
        if not cursor:
            break
    waiting = [t["name"] for t in run.get("tasks", []) if t.get("statusLabel") != "Completed"]
    reason = ("The intake was rejected in Holistic AI." if rejected else
              "Not approved and signed off yet: waiting on "
              f"{', '.join(waiting) or 'the intake run'} (run status: {run['statusLabel']}).")
    summary(f"**{reason}** [Open the intake]({url})\n\n{table}\n\n"
            "Once it is approved and signed off, re-run this job: Re-run jobs → Re-run failed jobs.")
    fail(reason + " Production waits until the intake and its sign-offs are approved.")


if __name__ == "__main__":
    commands = {"check": cmd_check, "submit": cmd_submit, "status": cmd_status}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        print(f"Usage: {sys.argv[0]} {{{'|'.join(commands)}}}")
        sys.exit(2)
    commands[sys.argv[1]]()
