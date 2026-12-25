---
venue: ICRA
year: 2025
repo: UNC-Robotics__eos
url: https://github.com/UNC-Robotics/eos
commit: 1209636
paper: "The Experiment Orchestration System (EOS): Comprehensive Foundation for Laboratory Automation"
languages: Python, TypeScript (web UI)
ros: none
upstream_docker: docker-compose.yml for the services only (PostgreSQL, SeaweedFS, Filestash); no image of EOS itself; not used
replication_files: "docker/Dockerfile.demo, docker/demo/{run_demo.bash,services.bash,browser.sh,sim_page.py,validation.py,current_campaign.py,paper_validation.py,paper_campaigns.py}"
base_image: python:3.11-slim-trixie
gpu_required: optional
data: "none needed; the paper's color laboratory and fluid simulation come from UNC-Robotics/eos-examples (900 kB)"
demo: "default: configuration tests, 17 inserted mistakes, scheduler benchmark and a multiplication campaign on the current version; stage paper: the three concurrent color mixing campaigns of Table I (450 experiments) on EOS 0.7.2"
run_command: docker build -f docker/Dockerfile.demo -t eos-demo . && docker run --rm --cpus=2 --shm-size=2g eos-demo
result: partial
result_detail: "EOS 0.7.2 ran the paper's three concurrent color campaigns completely (450/450 experiments, 3600/3600 tasks, 0 overlaps, 2.81 h against 7.48 h of summed experiment durations; paper about 2 h against 6 h), but the lowest losses were 0.040, 0.109 and 0.244 against 0.04, 0.02 and 0.07 in Table I, so only target 1 is reproduced; an earlier full run lost one campaign to a browser GPU-process crash; 14/14 inserted mistakes found; authors' tests 194 passed (0.7.2) and 618 passed (0.31.0); multiplication example met its loss limit in 4 of 6 runs; CPU rendering at the lowest quality; no LLM part"
fixes: "no authors' file changed; MinIO release no longer downloadable, SeaweedFS used; WebGL on the CPU with Mesa llvmpipe, dye resolution 128 and a small window; simulation page changed at run time to reuse shader programs and buffers and not to draw to the window; Ray started first with 8 logical CPUs so that the third optimizer of 0.7.2 is accepted; CPU build of PyTorch"
image_size: 6.5 GB
build_minutes: 6
work_minutes: 300
date: "2026-12-25"
---

## Summary

EOS is a framework that runs laboratory protocols: a central orchestrator, devices as Ray actors, load-time validation, scheduling, and Bayesian optimization campaigns. The paper demonstrates it with a simulated color mixing laboratory: three campaigns run at the same time, 150 experiments each, and look for the recipe of a target color.

The orchestration part of that experiment was reproduced: 450 of 450 experiments and 3600 of 3600 tasks completed, no device or container was used twice at the same time, and the concurrent run took 38 % of the summed experiment durations (paper: about 33 %). The optimization result was reproduced for the first of the three target colors only. The pass criterion, written before the first campaign, needed all three, so the main experiment does **not** pass and the result is `partial`.

The simulation ran on the CPU at the lowest quality of the authors' page. The parts that need a paid language model were left out.

## Repository

- HEAD 1209636 is release 0.31.0 (2026-10), much newer than the paper. The paper's PDF is of March 2025, so release **0.7.2** (356a423, 12 Feb 2025) was used for the paper's experiment, with the `color_lab` package of `UNC-Robotics/eos-examples` at 1dfd04f (the version for EOS 0.7). That these are the exact versions behind the paper is an inference from the dates.
- The repository has a compose file for the services only (PostgreSQL, SeaweedFS, Filestash) and no image of EOS itself. It was not used.
- 23 issues and pull requests, all closed; none is about the paper's experiment.

## Steps

1. One image was made with PostgreSQL, an S3 server, headless Chromium and both EOS versions, so that no compose file or Docker socket is needed. The MinIO release pinned by 0.7.2 can no longer be downloaded (HTTP 410); SeaweedFS, which current EOS uses, takes its place.
2. The fluid simulation is a WebGL page. Chromium's own software renderer gave 1.6 frames/s; Mesa llvmpipe is about five times faster. The dye resolution was set to 128, the "very low" choice of the page's menu (default 1024), in a 500x260 window. One mixture stepped by hand gave RGB (182,121,217) at 128 and (196,108,230) at 1024.
3. First starts: EOS 0.7.2 refused the third campaign (`Optimizer actor initialization timed out`). More time did not help. In a container limited to two CPUs Ray offers two, and each optimizer reserves one; with Ray started first with 8 logical CPUs all three were accepted. These starts were stopped and are not counted.
4. **First full run: failed.** After 17 experiments campaign 3 ended as FAILED with `Unresolved input parameter reference 'analyze_color.red'`. Chromium's GPU process had crashed (exit code 139), the page had lost its WebGL context, and it returned null colors. This is a fault of the software rendering used here, not of EOS. The run was stopped with the other two campaigns at 22 of 150.
5. The page was then changed at run time (no file of the authors is edited): the shader programs and the scratch texture that it creates again in every frame are reused, and nothing is drawn to the window, which nobody sees. The cause of the crash was not proven, but it did not come back in 450 experiments. The first test mixture gave (190,123,219) and (181,114,212) with the original page and (181,114,212) with the changed one.
6. **Second full run**, with the criterion unchanged: completed, see below.
7. Tests, inserted mistakes and the example campaigns of 0.31.0 were run.

## Result

Main experiment (EOS 0.7.2, one complete run):

| | Paper | Here |
|---|---|---|
| Experiments / tasks completed | 450 / 3600 | 450 / 3600 |
| Concurrent run | about 2 h | 2.81 h |
| Sum of the experiment durations | about 6 h | 7.48 h |
| Tasks overlapping on a device or container | - | 0 |
| Target (53,29,64): best RGB, lowest loss | (57,28,53), 0.04 | (60,38,62), 0.040 |
| Target (11,25,82): best RGB, lowest loss | (11,26,82), 0.02 | (45,45,50), 0.109 |
| Target (14,107,20): best RGB, lowest loss | (38,99,27), 0.07 | (115,154,63), 0.244 |
| Mean loss, 50 Sobol samples -> last 50 samples | about 0.55 -> 0.05-0.1 (read from Fig. 7) | 0.525 -> 0.144; 0.552 -> 0.135; 0.551 -> 0.297 |

Criterion, written before the first campaign:

- A, everything completes: met.
- B, lowest loss at most 0.03 above Table I: **not met** (target 1 only).
- C, at most 45 % of the summed experiment durations and no overlaps: met (38 %). The experiment durations include waiting for shared devices. Against the summed task durations (6.31 h) the concurrent run takes 45 %.
- D, optimization beats Sobol sampling and halves the mean loss: **not met**. All three campaigns improve on their best Sobol sample, but the last 50 of campaign 3 average 54 % of its Sobol mean.

What the two misses may come from:

- Target 3: the rendering alone does not explain it. A recipe chosen by hand, on the same page at the same low quality but with the full number of fluid steps, gave (71,97,54), loss 0.146. The campaign therefore had not reached the best recipe within 150 experiments. For the default quality, see the additional test below.
- Target 2: with the authors' pigment model (mixbox) on ideal, perfectly even mixtures, a numerical search found no color closer to (11,25,82) than a distance of 28, while the paper reports a distance of 1. The search did not converge fully, so this does not prove that the color cannot be reached. The difference is unexplained.
- Each campaign was run once, and both the sampling and the simulation are random.

Secondary checks:

- Authors' tests: 194 passed (0.7.2), 618 passed (0.31.0).
- Validation (section III-A): 14 of 14 inserted mistakes found, 9 at load time and 5 at run time. For one of them (unknown container) 0.7.2 stops with an unclear `AttributeError`; 0.31.0 gives a clear message.
- Multiplication example of 0.31.0, 40 runs, limit 10: best losses 4, 4, 11, 0, 4 and 16, so 4 of the first 6 runs meet it. Random recipes would meet it in about 19 % of the runs.
- `color_mixing_sim` of 0.31.0 without the language model, all completed (its loss has no volume term, so it is not comparable with Table I): target 1, 60 runs, best 0.051 and 0.043; target 2, 150 runs, best 0.115 with (45,45,50); target 3, 150 runs, best 0.141 with (64,86,51).

```
[result] experiments completed 450/450, tasks completed 3600/3600
[result] tasks that overlapped on one device or container: 0
[check] A all campaigns, experiments and tasks completed: ok
[check] B lowest loss within 0.03 of Table I: NOT MET
[check] C concurrent run takes at most 45% of the sequential time, without conflicts: ok
[check] D optimization improves on Sobol sampling as in Fig. 7: NOT MET
[demo] RESULT: FAIL
```

## Additional test on a GPU (after the verdict)

Question: do targets 2 and 3 fail because of the CPU rendering? The criterion and the verdict of the main run do not change. The page of the paper's version ran in headless Chromium on an RTX 3090 (ANGLE with EGL) at its default quality (dye 1024). The fluid steps were made by hand, one after the other with 1/60 s each, as on a 60 Hz screen that never misses a frame. This is faster than real time, and it does not depend on the load of the GPU. Shader programs were reused as in step 5.

- **Complete real-time run (stage `paper` with `SIM_GPU=1`, pages as shipped): not finished.** All three pages ran at 60 frames/s. 125 experiments were completed in 40 min (all of them Sobol samples, so there is no result for the optimization). Then the memory of the shared computer ran out (our container used only about 1.5 GB), Ray killed 17 workers ("memory pressure"), and the three campaigns stayed RUNNING without progress for 30 min, until we stopped the container. It was not repeated. A memory limit for the container (`--memory=16g`) should avoid this, because Ray then watches that limit; this was not tested. Whether 0.31.0 recovers from killed workers was not checked.
- **Quality matters for dark colors.** 25 units of black, 6 to 20 s of mixing: about (45,45,45) at quality 128, about (8,7,7) at 1024. The best recipe of target 2 in the main run was exactly this black, so its loss of 0.109 is partly an effect of our low quality.
- **The authors' optimizer** (`color_mixing_N/optimizer.py` of 0.7.2, 50 Sobol and 100 Bayesian samples, without the orchestrator), canvas 500x260, two runs:

| Target | Lowest loss, Table I | Main run (CPU, quality 128) | Default quality, run 1 | Default quality, run 2 |
|---|---|---|---|---|
| 1 | 0.04 | 0.040 | 0.050 | 0.062 |
| 2 | 0.02 | 0.109 | 0.435 | 0.113 |
| 3 | 0.07 | 0.244 | 0.376 | 0.162 |

- **Direct search** for the best loss (differential evolution, 200 to 300 recipes per case, up to 20 s of mixing):
  - Target 3: 0.094 with (47,92,33), when the search starts near a recipe chosen by hand. This is within the limit of criterion B (0.10) and near the color of Table I. Started at random, the search ended at a dark gray in four of five cases (0.145 to 0.147) and at 0.098 in the fifth. So the color of Table I is about reachable, and it is easy to get stuck.
  - Target 2: 0.079 to 0.088 for four window shapes (500x260, 640x970, 1920x970, 1900x480); best color (21,49,72), distance 28. Table I has distance 1 and loss 0.02. Not reached, and still unexplained. The best recipes stir for only 1 to 2 s, so the average is taken over a canvas that is not mixed; the search in the pigment model with perfect mixing (above) does not cover this case.
- **Another job used the GPU** during about three minutes of the searches with the window 640x970. The steps took up to about a third longer then, but their number and length are fixed. Both searches were repeated without other jobs (target 2: 0.079 and 0.085; target 3: 0.145 and 0.098, the random starts differ).
- **The result depends on the refresh rate of the screen.** The page makes one step per frame, and `applyVortexForce(config.VORTEX_STRENGTH * dt * 300)` is mixed into the velocity with a fixed share of 0.1 per frame. So the stirring speed grows with the frame time. Same recipes, same mixing time (6 s), quality 1024, RGB of the average:

| Screen | black 25 | black 20, cyan 5 | black 15, magenta 5, cyan 7 |
|---|---|---|---|
| 60 Hz | (6,5,5) | (39,67,82) | (121,106,141) |
| 75 Hz | (35,31,31) | (82,82,88) | (173,173,184) |
| 100 Hz | (135,134,142) | (217,221,223) | (255,255,255) |
| 120 Hz | (235,238,239) | (255,255,255) | (255,255,255) |

  The refresh rates were simulated with the step length; no such screen was used. This part of the page is the same in the current `color_lab_sim`.

## Checks added for the pull request (EOS 0.31.0)

- The validation check was written again for `color_lab_sim` of the current version: 12 static and 5 runtime mistakes, 15 of 17 found. Accepted without a message: two resources with the same name in `lab.yml` (YAML keeps the last one, so one beaker disappears; EOS 0.7.2 found this mistake) and a resource whose type is not listed under `resource_types` (this may be intended).
- A YAML loader that refuses repeated keys, used in `eos/configuration/packages.py`, finds the first one; all 618 tests pass with it. It is not part of this branch.
- `eos pkg install color_lab_sim`, as in the documentation, fails with 0.31.0, because the package asks for `eos>=0.30,<0.31`. With `>=0.31,<0.32` it works.
- The optimizer refusal of step 3 does not happen in 0.31.0: four campaigns were accepted together in a container limited to two CPUs.
- The multiplication example met its loss limit in 6 of 9 runs in total. The limit is unchanged; the exit code of the demo no longer depends on it.
- The scripts were formatted and checked with the repository's Ruff settings after the main run. The evaluation and its limits are the same. The three campaigns were then run again only as a short check (2 experiments each).

## How to reproduce

```bash
# from the root of this branch
docker build -f docker/Dockerfile.demo -t eos-demo .
docker run --rm --cpus=2 --shm-size=2g eos-demo                 # quick demo, about 2 min
docker run --rm --cpus=2 --shm-size=2g eos-demo tests           # test suite, about 4 min
docker run --rm --cpus=2 --shm-size=2g eos-demo color 60        # color campaign without a language model, about 12 min

# the experiment of the paper, on EOS 0.7.2; <out> must be writable by uid 1000
docker build -f docker/Dockerfile.demo --target paper -t eos-demo:paper .
docker run --rm --cpus=2 --shm-size=2g -v <out>:/out eos-demo:paper paper   # about 3 h on a CPU

# modes color and paper on an NVIDIA GPU, at the default quality of the page
docker run --rm --cpus=3 --shm-size=2g --gpus all -e NVIDIA_DRIVER_CAPABILITIES=all -e SIM_GPU=1 eos-demo color 60
```

On a host whose default Docker runtime is nvidia, add `-e NVIDIA_VISIBLE_DEVICES=void`. Every criterion is printed with the limits above. The exit code covers the parts that worked: tests, inserted mistakes (except the two of "Checks added for the pull request"), completed campaigns, and A and C of the main experiment. `-e STRICT=1` covers everything.

## Limitations / notes

- The fluid advanced at roughly 0.3 to 0.5 of clock time, so each mixture was stirred less than in the paper for the same mixing time. See the additional test for a GPU and the default quality.
- Not run: Beacon's language model part (paid key), web UI, Zitadel login, SiLA 2 devices, several computers, and real laboratory hardware.
- The passwords in the image are dummies for services that exist only inside the container; no port is published.

## Reviewer note (2026-12-25)

- Counted again from the database dump and `campaigns.csv` with separate scripts: 450 experiments and 3600 tasks completed, 0 overlaps on 8 devices and 3 beakers, 2.81 h against 7.48 h (experiments) and 6.31 h (tasks); lowest losses 0.0402, 0.1087 and 0.2439; last 50 against the Sobol mean 27 %, 24 % and 54 %.
- Table I was read in the paper. The criterion was written before the first campaign and not changed.
- `partial`: the orchestration part of the experiment is reproduced, the color results for one target of three. The fluid simulation ran on the CPU at the lowest quality, so the misses cannot be assigned to EOS or to the paper.
