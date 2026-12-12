# AGENTS.md

Instructions for AI agents working in this repository.

## Project

Light control using person/car detection. A security camera feeds frames to an object detector; when a **person** or **car** is detected (and it is night), lights are switched on. Goal: no false triggers from cats, birds and hedgehogs.

## Target environment

- Hardware: NVIDIA Jetson Nano dev kit (4 GB) (first generation)
- JetPack / L4T: r32.6.1 (JetPack 4.6).
- Base image: `nvcr.io/nvidia/l4t-tensorflow:r32.6.1-tf2.5-py3`.
- OS: Ubuntu 18.04 base; Python 3.6 from the L4T image (`PYTHONPATH` references `python3.6`).
- Deployment: docker-compose with the `nvidia` runtime, run on the Jetson.

## Languages and versions

- Backend: Python 3.6. `numpy==1.19.2` is pinned; all new dependencies must support Python 3.6.
- UI: none yet.
- Redis 6.0.9 (`redis:6.0.9-alpine`) is used as the frame/message store.

## Repository layout

- `src/core/`: shared code (video stream, Redis client, night-time detection, labels).
- `src/objectdetector/`: person/car detection service.
- `src/lightcontrol/`: light switching service.
- `src/visualizer/`: visualization module (purpose to be documented).
- `deploy/`: docker-compose and Dockerfiles.

## Task workflow

1. **GitHub issue first.** Every assignment is recorded as a GitHub issue with a target state: a description of what the system must do when the task is done. Acceptance criteria are not required.
2. **Branch per task, in a worktree.** Branch: `<type>/<issue-id>-<short-name>` (`feature` or `bug`), e.g. `feature/12-night-only-lights`. Worktree: `<repo>.worktrees/<branch>` beside the repo.
3. **Plan.** Think through the task, split it into logical steps, and write an implementation plan.
4. **Implement step by step.** Each step is committed separately with a descriptive message.
5. **Code review.** After implementation, a separate review agent that has not seen the work runs a code review.
6. **Validate review claims.** Check which review findings are relevant; implement those, ignore the unnecessary ones and say why.
7. **Test, lint, fix.** Run the tests and linters; commit the necessary fixes.
   - Tests: `pytest` (free, works on Python 3.6 with a pinned version, `pytest<7`).
   - Lint: `flake8` (free, works on Python 3.6 with a pinned version).
8. **Push and open PR.** Push the branch and create a pull request linked to the issue.
9. **Never complete the PR without the user's explicit approval.** The user validates each PR.

## Security

- `deploy/docker-compose.yml` contains a plaintext camera URL with credentials. Do not copy such credentials into new files or commits. Move them to environment variables or an untracked `.env` file as a separate task.
