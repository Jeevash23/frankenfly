# Clock correction before scoring

Metadata and time vectors from files 01 and 03 showed 4 kHz voltage sampling, whereas the development recordings used 10 kHz. Before extracting events or opening yaw, preserve the 3 mV prominence, 3.5 ms minimum distance and ±7 ms prominence window in physical time. At 4 kHz these are 14 samples and 57 samples, at 10 kHz 35 and 141. Use native sampling, no voltage resampling. Keep the 100 Hz ball clock. All other rules remain as in [the original plan](UNSEEN-PLAN.md). No independent event labels are available for these electrodes.
