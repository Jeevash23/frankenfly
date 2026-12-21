# Which legs respond to stimulation of different descending lines?

**Design inventory · 21 December 2026.** Question 10 in the [ledger](EXPLORATION-LOG.md) uses a different archive and a different outcome from the stopped [Pugliese design](PUGLIESE-DESIGN.md). The test concerns sustained movement at one landmark per right leg. The archive does not support a timing or six-leg joint recruitment claim.

## What is already known

[Braun et al.](https://doi.org/10.1038/s41586-024-07523-9) compared intact and headless preparations, with and without support. They related descending network organization to the loss or persistence of behavior, tested walking and grooming, and documented characteristic movements including abdomen motion for DNg14. Their [analysis](https://github.com/NeLy-EPFL/dn_networks) uses measures including front-leg speed. Here the question is whether the relative movement **across leg pairs** matches the pattern expected from cord wiring beyond simple controls.

[BANC](https://doi.org/10.1038/s41586-026-10735-w) provides measured connections. [The Brain-to-Body Switchboard](https://github.com/shreyansatvik/fly-brain-to-body-drosophila-descending-neurons) already presents normalized paths up to three edges, motor pools and simulated reach. [Bains](https://doi.org/10.5281/zenodo.23881805) describes a large virtual descending-neuron screen and constrained rewiring experiments. [Guan et al.](https://arxiv.org/abs/2609.38665) address leg coordination in simulations. We searched the literature, GitHub and Zenodo. None of the work checked gives us an independent result for these five stimulus groups, real landmark changes and the joint set of controls. This is no claim of priority.

## What the records support

We used the two original CSV indexes in the [CC0 Dataverse archive](https://doi.org/10.7910/DVN/6IL0X3), verified against the file checksums. The Harvard-generated tab files differ from the deposited CSVs. We selected the headless condition using the support metadata, site `t1` and the common nominal archive power label `10`. No conversion to physical power is assumed. No selection used the reported behavioral response or manual score. Archive selection and physical coverage remain possible sources of bias.

| Line label | BANC type | Cells stimulated in model | Development flies | Reserved files |
| --- | --- | ---: | ---: | ---: |
| DNa01 | DNa01 | 2 | 1 | 5 |
| DNa02 | DNa02 | 2 | 1 | 5 |
| DNb02 | DNb02 | 4 | 0 | 7 |
| DNg14 | DNg14 | 2 | 2 | 7 |
| aDN1 | DNg62 | 2 | 0 | 5 |

The paper identifies aDN1 as FAFB `720575940616185531` and `720575940624319124`. The reviewed [crosswalk](https://dataverse.harvard.edu/api/access/datafile/13994485) has four valid rows for these two IDs, all DNg62, including two current BANC IDs. The file is plain CSV despite its `.gz` name. Stimulating every member of a type bilaterally is an assumption. Actual driver expression may differ.

The reserved set is fixed by [archive list](../data/recordings/leg-selection.json). These 29 flies have metadata for both support states after head removal. There are 31 supported sessions at the shared power. Two flies contributed duplicate sessions and a different-power session is omitted. We keep both same-power sessions, averaging them before aggregating across flies. The development files are Dataverse 7351934, 7351943, 7351922 and 7351925. The latter three have a supported recording without a paired unsupported one in the index and were never in the candidate set.

**Design change before outcome access.** The development DNa01 fly’s unsupported table has nine fields, including clock and stimulus, and no joint coordinates. The intact unsupported session named in the index was also absent from the pilot’s behavior tables. The original pairing question stops here. We keep the reserved file list fixed and use only the headless supported sessions. The held-out scores may not be used to change the analysis.

## Timing and measurements

The [tracking code](https://github.com/NeLy-EPFL/twoppp/blob/main/twoppp/behaviour/sleap.py) fills missing positions, then uses a centered 9-sample median followed by Gaussian smoothing with a five-sample standard deviation. The standard finite Gaussian kernel extends 20 samples each way, so together the filters can reach 24 samples (about 240 ms at 100 Hz). This is an audit of the documented pipeline. Raw video and raw keypoints were unavailable for a sample-by-sample reconstruction.

The two initial development sessions had 16,000 and 26,000 frames with ten pulses each. The rising and falling edges of the digital stimulus agreed exactly with the saved markers. The pulses lasted about five seconds. We use a 50-frame guard on both sides of onset. We will not estimate millisecond latency, the order of response, or an online movement forecast. The reader loads only timing, stimulus fields, three right tibia–tarsus landmarks and an anterior thoracic reference. It does not use yaw, calcium, supplied behavior classes or a supplied movement label.

## Wiring challenge

Each input activates a descending type. Right front, middle and hind motor pools have 70, 63 and 63 annotated motor cells respectively, grouped by peripheral effector. Soma neuromere and the leg innervated are not interchangeable. The signed model assumes acetylcholine excites and GABA and glutamate inhibit. Unsigned reach on the same graph is a mandatory comparator. Pool assignment, driver recruitment, sign conventions and the mapping to visible movement are modeling choices.

We first checked 199 structural draws per family in a graph retaining relays on candidate pathways. The signed and unsigned spatial profiles were highly similar (correlation 0.9904 after removing line and leg means). The median sign-shuffled correlation with the measured model was 0.9962. This is an identifiability warning. The final graph retains all 12,749 eligible intrinsic relays and 391 leg motor cells. Restricting the graph to measured routes before generating nulls could make rewiring artificially weak. Its 262,720 eligible edges are between intrinsic cells or from them to motor cells, in addition to the source inputs.

## What happened in development

The four pilot recordings gave 40 valid pulses across three distinct lines. Their signed similarity was 0.340, compared with 0.398 for direct drive, 0.412 for movement before stimulation, and 0.297 for unsigned reach. The signed model matched the most positive change for one of three lines. With these three lines the best possible exact assignment rank is 1/6. The result motivates caution. The five-line comparison is worth testing because the additional two pathways include a grooming line with a simple, strong functional prediction. There is no expectation of a positive result.
