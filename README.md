# AI repository template

Start a new AI system's repository from this template. It brings the CI/CD pipeline with the Holistic AI intake gate, so every AI system is registered and signed off before it reaches production.

This README only describes the template. In your new repository's first pull request, Copilot replaces it with a README in Helia's AI repository format, written from your code.

## How to use it

1. Click **Use this template → Create a new repository** in the `demo-g-org-on` organization. Use one repository per AI system.
2. Add your code on a branch and open a pull request.
3. Copilot (**AI intake: README and answers file**) writes `README.md` in Helia's format and `ai-intake.json`, the same answers keyed by the intake form's ids. It checks the answers against the intake form and comments with the questions still open.
4. Answer each `TO CONFIRM` in `README.md` and push. Copilot updates both files.
5. Merge once CI passes. The **Deploy** pipeline then runs:
   - build, then deploy to staging and UAT;
   - **Stage 2: submit intake**: submits `ai-intake.json` to Holistic AI as an intake, once per repository;
   - **Stage 3: intake approved?**: production waits until the intake is approved and the asset's sign-off decision says Approved;
   - production, after a person approves the release.

## What's inside

| Path | Purpose |
|---|---|
| `app/`, `tests/` | A small sample app and its test. Replace them with your system. |
| `.github/workflows/ci.yml` | Runs the tests on every pull request. |
| `.github/workflows/intake-readme.md` | The Copilot workflow that writes the README and `ai-intake.json`. `intake-readme.lock.yml` is its compiled form. |
| `.github/workflows/deploy.yml` | The Deploy pipeline, with intake stages 2 and 3. |
| `scripts/hai_intake.py` | Submits the intake (stage 2) and checks its approval (stage 3). |

The pipeline uses the organization's Holistic AI secrets and variables (`HAI_API_KEY`, `HAI_MCP_BOT_KEY`, `HAI_PROPERTIES_TOKEN`, `HAI_API_BASE_URL`, `HAI_INTAKE_WORKFLOW_ID`). A new repository needs no setup of its own.
