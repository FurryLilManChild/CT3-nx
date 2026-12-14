# Plan: frame synchronisation and GPU headroom (from commit 5f30b4e)

Status: plan only. Each stage is measured before the next, and every behaviour change sits behind a switch that is
off by default. Base: branch perf/from-5f30b4e.

## Where we are (measured, same binary, heavy scene)

| Condition | Mean fps (heavy windows) | Hitches per session |
|---|---|---|
| 1020 MHz, no measurement flags | 29.1 to 29.3 (two sessions) | 226 to 250 |
| 1785 MHz (NFSU2_CPU_MHZ, env file) | 36.6 | 56 |

- The CPU clock is the main lever today. The boost stays an option in ct3_env.txt.
- The 56 hitches left have 2 to 5 draws and no shader compile: they are waits, not rendering work.
- The frame-sync object 0x00104B18 is signalled by the vblank thread (tid 1007) at 60 Hz. Its waiters are the
  main thread (tid 1006, about 29 times a second, about 2 ms average wait), and two worker threads (tids 1011 and
  1013, at every vblank, about 2.3 ms average). Identity of the workers is not yet confirmed.
- Flips are presented about 3 to 4 frames ahead of their retirement (average retire latency 100 to 125 ms, peaks
  over 300 ms). The graphics thread rarely blocks on this now (one timed-out wait per window in the last runs).
- GPU time in heavy scenes is 8 to 10 ms a frame, 14.7 ms at most, against a 16.7 ms budget.

## Stage 1: identify the two vblank workers (read-only, no code change)

- Map tids 1011 and 1013 to the code that creates them (PsCreateSystemThreadEx spawn order in the log, the thread
  entry points, the priorities the log sets). Use the existing [sync] waiter lines and the log's thread creation
  lines.
- Exit: each worker has a role (sound, file, other) with evidence, or the list of what is still unknown.

## Stage 2: shorten the presentation queue (behind a switch, default off)

- Limit how many flips may be in flight ahead of the display (the renderer's swapchain image count and present
  mode). Goal: retire latency near one frame instead of three to four, without skipping any frame.
- Measure with RECOMP_FLIP_STATS=1: retire latency, retire count per window, hitch count, fps.
- Risk: less queued work can make the frame rate more sensitive to single slow frames. Check hitches, not only fps.
- Exit: lower retire latency and no rise in hitches or dropped frames, on the same scene, three sessions each.

## Stage 3: remove the waits the workers cause (only if Stage 1 says they are not needed)

- If a worker waits on the frame-sync event for work it does not need that frame, it can be left to wait longer
  without changing what the title sees. This is a change to kernel wait semantics, so it needs a written argument
  per object and a switch.
- Exit: the main-thread hitches fall, and the title's behaviour (sound, loading, input) is unchanged in a full
  shift.

## Stage 4: GPU headroom in heavy scenes (no code: existing knob)

- Test the render resolution scale that the Vulkan renderer already reads (RECOMP_GL_SCALE, nv2a_vk.c around line
  2530), at 1.0 and 0.75, in the same scene, with boost on.
- Measure GPU time (the [vk] GPU time line) and fps. Judge the picture on screen.
- Exit: a scale that keeps GPU time under about 12 ms in heavy scenes, if the picture quality is acceptable to the
  owner.

## Stage 5: CPU per frame after the boost (profile, then decide)

- Take one profile with boost on (RECOMP_NX_PROFILE=1) in the heavy scene, and compare the main thread's busy part
  with the last profile (out/prof_report2.txt, from before the boost).
- Decide, from the profile only, whether the next CPU work is the D3D entry points still lifted (docs/d3d-path.md,
  Strategy 2) or the graphics thread's draw path.

## Decisions for the owner (not taken here)

1. Boost on by default: no, stays an option (power and heat not yet measured).
2. Render scale lower by default: only if Stage 4 is accepted on screen.
3. Frame generation or any synthetic frame: not planned, because it conflicts with the rule that every drawn frame
   is shown evenly (see the project notes) and adds latency.

## Acceptance for the whole plan

Sustained 60 fps on the display in heavy scenes is the target. A realistic intermediate goal is a mean of 45 fps
or more with fewer than 60 hitches per session, measured on the same scene over three sessions.
