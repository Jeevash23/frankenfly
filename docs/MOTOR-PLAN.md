# Timing, DNa01 and stance feedback

19 December 2026. Fixed before scoring any new DNa01 recordings or comparing the new simulated walks. No fitting to any new animal or seed. Earlier DNa02 scores are known.

## Recorded yaw

Use all seven previous single DNa02 recordings and the eleven Collie recordings as separate diagnostic cohorts. Compare thresholded static at 160 ms with recurrent at 120 ms, recurrent with aligned timing, recurrence removed, a pure delay matching the old response centroid, and a time-smoothed static control. For a causal, unit-sum DNa02 kernel use its signed first moment, about 12 ms at 100 Hz. This gives 150 ms aligned transport, rounded to 10 ms. Include a second ordering with the same 10 Hz threshold applied to inputs before propagation. No tuning on the scores.

Use six previously unused single left and two bilateral DNa01 recordings from Rayshubskiy, including every available a1_s and a1_d file. These are different flies from a familiar study, with a different descending cell type. Use the earlier DNa01 normalized 5.75 prominence, minimum height 2.5 and 10-second window at the native clock. Use the earlier 100 Hz rate conversion, stimulus masks, 0.5 s recovery and 0.5 s warm-up for each stretch. Treat an absent right channel as zero change and use left minus right against negative scaled raw yaw. Separate electrodes at acquisition resets. No joint imputation.

Primary transfer rule for DNa01 uses the same 150 ms transport as the DNa02 alignment intervention, the original DNa02 normalization and a 10 Hz soft threshold on input contrast before the cord. Use the original 25 Hz saturation after the cord. DNa01 has a signed biphasic kernel, so a centroid is unsuitable for setting a physical delay there. Include the original 120 ms downstream threshold and an aligned downstream threshold, a fixed static contrast at 160 ms with the same DNa01 steady gain, a unit gain static reference, and a half-segment shift control. Freeze prediction hashes before reading any new yaw. Summarize both error metrics equally across flies with 5,000 paired whole-fly bootstrap draws and seed 42. Report the two electrode arrangements separately as well as pooled.

## Simulated walks

FlyGym, seeds 5 through 12, 10 seconds each, relative target jumps every two seconds, jump seed 11. Compare original dynamic, original speed inhibition and stance feedback. Hold transport at 120 ms throughout, with identical settings otherwise. Measure mean target distance (primary) and absolute bearing and speed over all 1,001 samples per walk. Include all seeds. Treat previous 30-second results separately. New rule uses just-completed contact and tibia motion. Center the six bounded speed penalties on their mean, preserving average leg gain, and smooth over 30 ms. Only contacting legs contribute to the penalty. This is an engineered hypothesis. No claim that the fly recordings test proprioception.
