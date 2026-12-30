# AGENTS.md

Instructions for AI agents working in this repository.

## Project

Light control using person/car detection. A security camera feeds frames to an object detector; when a **person** or **car** is detected (and it is night), lights are switched on. Goal: no false triggers from cats, birds and hedgehogs.

## Target environment

- Hardware: NVIDIA Jetson Nano dev kit, first generation, 4 GB.
- JetPack / L4T: r32.6.1 (JetPack 4.6).
- Base image (objectdetector): `dustynv/jetson-inference:r32.6.1`. Inference runs on TensorRT through jetson-inference `detectNet` (`ssd-mobilenet-v2`, FP16); the camera stream is decoded in hardware by jetson-utils `videoSource`. TensorFlow is not used. On JetPack 4.6 the Python modules are `jetson.inference` / `jetson.utils`.
- TensorRT engine: built on the first start of objectdetector (several minutes, no detections meanwhile) and cached in the compose volume `jetson-networks` (`/jetson-inference/data/networks`). After changing the model baked into the image, remove that volume (an existing volume hides the new image content). A TensorRT/JetPack upgrade rebuilds the engine automatically; the engine file name contains the TensorRT version.
- OS: Ubuntu 18.04 base; Python 3.6 from the L4T image (`PYTHONPATH` references `python3.6`).
- Deployment: docker-compose with the `nvidia` runtime, run on the Jetson. `deploy/docker-compose.yml` runs `objectdetector`, `lightcontrol` and `redis`. `lightcontrol` drives GPIO from a non-privileged container (Jetson.GPIO 2.0.21 via sysfs, `JETSON_MODEL_NAME=JETSON_NANO`, `/sys/class/gpio` and `/sys/devices/6000d000.gpio` mounted, AppArmor unconfined; on exit the pin is left LOW, not unexported). `visualizer` has no compose service; it is a debug alternative to lightcontrol.

## Languages and versions

- Backend: Python 3.6. `numpy==1.19.2` is pinned for development; the objectdetector image uses the numpy and OpenCV shipped with its base image. All new dependencies must support Python 3.6.
- UI: none yet.
- Redis 6.0.9 (`redis:6.0.9-alpine`) is used as the frame/message store.

## Repository layout

- `src/core/`: shared code (video stream, Redis client, night-time detection, labels).
- `src/objectdetector/`: person/car detection service. Its `Dockerfile` is the one used by docker-compose (build context `src/`). `detections.py` holds the logic that does not need jetson-inference (detection conversion, source URI), so it is tested off-device; jetson modules are imported only at runtime.
- `src/lightcontrol/`: light switching service.
- `src/visualizer/`: debug viewer (OpenCV window) showing the latest frame from Redis, with detections drawn unless `--raw` is passed.
- `deploy/`: `docker-compose.yml` and `.example.env` (copy to `.env`). The detection model is baked into the objectdetector image; `deploy/networks/` is no longer used. `Dockerfile-base` and `Dockerfile-dev` are legacy and unused; they do not reflect the target environment.

Code imports modules as `src.core...`, so run Python from the repository root (or set `PYTHONPATH` accordingly).

Note: the env var `THREASHOLD` is misspelled but used consistently in `src/objectdetector/Dockerfile` and `deploy/docker-compose.yml` (passed to the code as `-t`). Do not rename it in only one place.

## Task workflow

1. **GitHub issue first.** Every assignment is recorded as a GitHub issue with a target state: a description of what the system must do when the task is done. Acceptance criteria are not required.
2. **Branch per task, in a worktree.** Branch: `<type>/<issue-id>-<short-name>` (`feature` or `bug`), e.g. `feature/12-night-only-lights`. Worktree: `<repo>.worktrees/<branch>` beside the repo.
3. **Plan.** Think through the task, split it into logical steps, and write an implementation plan.
4. **Implement step by step.** Each step is committed separately with a descriptive message.
5. **Code review.** After implementation, a separate review agent that has not seen the work runs a code review.
6. **Validate review claims.** Check which review findings are relevant; implement those, ignore the unnecessary ones and say why.
7. **Test, lint, fix.** Run the tests and linters from the repository root on Python 3.6; commit the necessary fixes.
   - Tests: `pytest` pinned to `pytest<7` (last line supporting Python 3.6). Run: `python -m pytest`.
   - Lint: `flake8` pinned to `flake8<6` (last line supporting Python 3.6). Run: `python -m flake8 src`.
8. **Push and open PR.** Push the branch and create a pull request linked to the issue (`Closes #<issue-id>` in the PR body).
9. **Never merge the PR without the user's explicit approval.** The user validates each PR.
10. **Clean up after merge.** Once the PR is merged to `main`, remove the task's worktree (`git worktree remove <path>`) and delete its branch locally and on the remote, without asking. If the worktree has uncommitted changes, ask first. Then fast-forward the local `main` checkout (`git pull --ff-only`).

## Security

- Never commit credentials. Secrets (e.g. the camera URL in `CAMERA_SOURCE`) belong in the untracked `deploy/.env`; document new variables with placeholder values in `deploy/.example.env`.
- Never log credentials. Pass anything that may contain a URL (arguments, source URI, exception texts) through `src.core.credentials.maskCredentials` / `maskArgs` before printing. jetson-utils logs the source URI itself: objectdetector passes `--log-level` (`JETSON_LOG_LEVEL`, default `warning`) to videoSource to hide its success/info-level messages with the URI, but its error messages may still contain the URL.
- Until PR #2 is merged, `deploy/docker-compose.yml` on `main` still contains a plaintext camera URL with credentials. Do not copy it into new files or commits.
