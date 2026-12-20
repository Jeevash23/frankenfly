# Direction, amplitude and ordinary smoothing

20 December 2026. Secondary checks added while the FlyMABe usertrain ranges were still being retrieved. We have not constructed forecasts or targets on that split. The [original plan](SCENE-PLAN.md), primary point models, criteria and comparisons stay fixed. The following comparisons address mechanism only.

In the 33 [development videos](CONSISTENCY.md), the static and dynamic leg forecasts had mean absolute sizes of 3.004 and 2.402°/s respectively. A smaller command alone might explain their differences. Consider four leg commands, always adding exactly the same boundary term after constructing the leg contribution.

- Static direction and static size, the original matched static control S.
- Static direction with dynamic size, sign(S) |D|.
- Dynamic direction with static size, sign(D) |S|.
- Dynamic direction and dynamic size, the original primary D.

Keep zero if the sign donor is zero. Count any cutoff where exactly one donor is zero. For each loss average the changes from switching direction first and last. Similarly average the changes from switching size first and last. The two contributions must sum to primary minus matched static, for both per-video RMSE and per-video MAE. This descriptive attribution depends on those specific combinations, and a change in direction or size could reflect noise suppression rather than neural structure.

Use two simpler competitors. Multiply S by 0.8, the approximate ratio in development, or replace its latest 20 ms rotation with the already locked mean of the latest two 20 ms rotations. The latter uses the same speed taper, consistency factor and decay. Do not tune either competitor. Compare both with the primary on all cutoffs. Report the fraction of the static-to-dynamic improvement accounted for by the 0.8 multiplier only if the primary improves and the denominator is nonzero. Also compare the two original filter controls to assess how precisely the signed graph dynamics matter.

Record whole-video and equal-day mean changes, percentile intervals and counts with negative signs. The evidence package should reconstruct these terms using only the already locked arrays. A positive result against static cannot establish biological necessity while similarly simple filters match or outperform the primary.
