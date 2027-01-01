# TSK-20: server setup and deployment (paused)

**Status:** paused by the owner on 2026-12-31. This is a change of priority, not a cancellation. The core pipeline comes first.

| | |
|---|---|
| Where the work is | Branch `feature/TSK-20-server-scripts`, one commit marked as work in progress. It is not part of `main` and not needed to run the pipeline |
| What exists there | Setup scripts for Ubuntu, users, SSH, firewall and Docker, a systemd service, backup and restore, deployment with a smoke test and rollback, and the workflows `release.yml` and `deploy.yml` |
| What was tested | 119 tests with stand-ins for the system commands passed. **Nothing has run on a server** |
| What is missing | The server guide, `compose.prod.yaml` with the limits of the server, a run on a real virtual machine, and TC-39, TC-44 and TC-45, which the owner runs |
| Before it goes on | The core pipeline is merged, CI is green, and the owner gives the start signal. Then compare the branch with `main`, because commands and folders may have changed. The owner also decides how to deploy: the repository is public since 2027-01-01, and the self-hosted runner of ADR-11 must not serve a public repository ([decision log](decision-log.md), S7) |

The full list of files and open points is in the same file on that branch.
