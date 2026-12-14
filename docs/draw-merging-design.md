# Draw merging (T4): design, 2026-12-13

Status: design only. Nothing is implemented. Each stage below needs a Switch measurement before the next.

## Why

Switch profile of a real run (logs/prof_report, slot 1 = graphics thread), with the frame counts from the log:

- Menus: 90 to 120 draws a frame, 60 fps.
- Heavy scenes: 1000 to 1700 draws a frame, 25 to 33 fps. GPU time 8 to 10 ms a frame, 14.7 ms at most.
- Graphics thread: about 70% busy in those scenes. vk_draw_raw self time 16.5%, pushbuffer reading 16%, the
  per-draw copies in raw_batch about 11%. Each draw is one vkCmdDrawIndexed plus its uniform and descriptor work.

Fewer, larger draws cut the per-draw CPU work and the driver calls. They do not change the GPU work per triangle.

## What exists today

`pend_append` (nv2a_vk.c, around line 3425) merges draws that are identical in geometry, state and indices and
differ only in their per-draw constants: they become one instanced draw (`s_st_inst`, RECOMP_VK_INSTANCE).
`pend_matches` compares the whole geometry key, including the index words. So the existing merge only covers
repeats of the same mesh. It does not merge two different meshes, which is what most heavy-scene draws are.

## What T4 would merge

Consecutive draws (no other command between them) that share:

1. the pipeline key (program, blend, colour mask, depth, topology);
2. the render target and zeta buffer, and the scissor;
3. the bound textures and samplers (tex_va, pal_va, the sampler keys);
4. the complete uniform block (VsBlock, FsBlock, VK_CONST_SIZE content), so one copy serves all of them;
5. the vertex format per attribute (type, size, stride) and the same attribute_direct mask;
6. the vertex_epoch (no semaphore or trap between them).

Only then can geometry be concatenated: vertex data appended to one ring region, index data rebased by the
running vertex offset, one vkCmdDrawIndexed for the group.

## Stages

**T4.0, measure (no change to output).** Behind RECOMP_DRAW_STATS=1, count per 10 s: draws, draws that are a
merge candidate with the previous draw under rules 1 to 6 (the full key, not just the existing pend key), the
length of the longest candidate run, and the vertex and index bytes the merge would copy. Log lines `[vk] merge`.
Gate: if fewer than 30% of heavy-scene draws are in candidate runs longer than one, stop here.

**T4.1, merge in the executor, default off.** RECOMP_DRAW_MERGE=1. Hold one pending group (like s_pend), extend it
while the rules hold, flush on any other command, on a new render pass, on flip, and when the ring region or the
index buffer would overflow. Index rebasing on the CPU costs a copy, so measure it against the saved draw calls.

**T4.2, default on, only if T4.1 gains.** Same gate as every step: rendered output must match the unmerged path
(RECOMP_DRAW_MERGE=0) on the same scene.

## Risks

- **Ordering and blending.** Merging only consecutive draws keeps the order. Blending and depth writes inside a
  group behave as before only if the pipeline key is identical for the whole group (rule 1).
- **Index overflow.** Rebased 32-bit indices must stay below the vertex count of the group. Check it per group.
- **Ring size.** A group that does not fit in the ring must be split. Reserve the space before the first draw, as
  vk_draw_raw already does per draw.
- **Vertex memory reuse.** The game may rewrite vertex buffers between draws. The epoch rule (6) covers semaphores
  and traps. Check the inline-array path separately (it is copied per draw today).
- **Surfaces read as textures.** A draw that samples a surface written earlier in the frame must end the group,
  as end_rendering already does for dirty textures (vk_draw_raw, around line 3547).
- **Output equality.** Each stage is only accepted with a pixel comparison against RECOMP_DRAW_MERGE=0 on the
  same scene (a Switch capture from the same spot).

## What this does not solve

The GPU time in heavy scenes (8 to 10 ms a frame) and the guest lock (one guest thread at a time) are separate
limits. Merging lowers the CPU cost of the graphics thread only.

## Open questions

- How many draws per frame are candidates in heavy scenes? T4.0 answers it, and nothing else should start before.
- The cost split inside NVK's vkCmdDrawIndexed is not visible in the profile (the driver symbols are not in the
  top list). T4.0 should also time the vkCmd calls with the existing counters.
