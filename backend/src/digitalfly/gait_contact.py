"""Check the load proxy against pinned NeuroMechFly walking annotations."""
import numpy as np

from digitalfly import foothold, gait, steering, stride_study, vnc

PLAN = vnc.ROOT / "docs/SUPPORT-PLAN.md"
SUPPORT = "Support weight"
HEIGHT = "Low foot"
VELOCITY = "Rearward speed"
SHIFT = "Rotated support (noncausal)"
ORDER = [3, 4, 5, 0, 1, 2]


def joints(angles, labels):
    names, values = gait.numeric_lists(angles, True)
    legs, contact = gait.numeric_lists(labels, False)
    if (legs != gait.LEGS or contact.ndim != 2 or contact.shape[0] != 6
            or not np.isin(contact, [0, 1]).all() or not 590 <= contact.shape[1] <= 600
            or values.shape[0] != 42 or values.shape[1] <= 20*(contact.shape[1]-1)
            or [n[:-4] for n in names if n.endswith("_leg")] != [legs[i] for i in ORDER]
            or names[1:10] != ["ThC_yaw", "f8", "<", "ThC_pitch", "ThC_roll",
                               "CTr_pitch", "FTi_pitch", "CTr_roll", "TiTa_pitch"]
            or not np.isfinite(values).all()):
        raise ValueError("Unexpected walking file layout.")
    # Exchange side blocks. The archive also places FTi pitch before CTr roll.
    angles = values[:, ::20].T[:contact.shape[1]].reshape(-1, 6, 7)[:, ORDER, :]
    return angles[:, :, [0, 1, 2, 3, 5, 4, 6]], contact.T.astype(bool)


def features(angles):
    claw = foothold.feet(angles, legacy=False)
    velocity = 100*foothold.difference(claw)
    w = foothold.support_weight(claw, velocity, 100)
    w[abs(foothold.difference(angles[:, :, 5])) > 1.] = 0.
    return {SUPPORT: w, HEIGHT: -claw[:, :, 2], VELOCITY: -velocity[:, :, 0],
            SHIFT: np.roll(w, len(w)//2, axis=0)}


def compare(source, scores, contact):
    if (contact.ndim != 2 or contact.shape[1] != 6 or len(contact) <= 203 or contact.dtype.kind != "b"
            or any(x.shape != contact.shape or not np.isfinite(x).all() for x in scores.values())):
        raise ValueError("Require aligned contact scores and six binary leg labels.")
    i = np.arange(200, len(contact)-3)
    rows = []
    for method, x in scores.items():
        for lag in (range(-3, 4) if method == SUPPORT else (0,)):
            for j, leg in enumerate(gait.LEGS):
                label = contact[i+lag, j]
                score = x[i, j]
                auc = stride_study.binary_auc(score, label)
                rows.append(dict(source=source, predictor=method, offset_frames=lag, leg=leg, samples=len(label),
                                 contact=int(label.sum()), auc=auc,
                                 stance=float(score[label].mean()) if label.any() else None,
                                 swing=float(score[~label].mean()) if (~label).any() else None))
    return rows


def summarize(rows, method, offset=0):
    selected = [r for r in rows if r["predictor"] == method and r["offset_frames"] == offset]
    recordings = {}
    for k in dict.fromkeys(r["source"] for r in selected):
        values = [r["auc"] for r in selected if r["source"] == k and r["auc"] is not None]
        if values:
            recordings[k] = float(np.mean(values))
    return dict(auc=float(np.mean(list(recordings.values()))) if recordings else None,
                recordings=recordings, eligible=sum(r["auc"] is not None for r in selected),
                excluded=[r["source"]+" "+r["leg"] for r in selected if r["auc"] is None])


def replay(folder):
    paths = vnc.verified(folder, gait.MANIFEST)
    rows = []
    for j in range(1, 4):
        name = f"fly{j}"
        a, y = joints(paths[f"{name}-joint_angles__210902_PR_Fly{j}.pkl"], paths[name+"-ground_truth_contact.pkl"])
        rows.extend(compare(name, features(a), y))
    return dict(cohort="gait-contact", primary=SUPPORT, rows=rows, protocol_sha256=steering.digest(PLAN),
                averages={method: summarize(rows, method) for method in (SUPPORT, HEIGHT, VELOCITY, SHIFT)},
                offsets={str(k): summarize(rows, SUPPORT, k) for k in range(-3, 4)},
                source="NeuroMechFly walking examples, 6fdc6212, Apache-2.0. Three previously inspected recordings.",
                assumptions="Equal weight per recording. Require ten samples per state in each leg. "
                            "The inferred weight is an engineered proxy. This check does not measure yaw.")


def markdown(result):
    lines = ["# Does the inferred support identify contact?", "", result["source"], "", result["assumptions"], "",
             "| Method | Contact AUROC | Eligible legs |", "| --- | ---: | ---: |"]
    for label, v in result["averages"].items():
        lines.append(f'| {label} | {stride_study.fmt(v["auc"])} | {v["eligible"]} |')
    lines += ["", "## Same predictions, shifted contact labels", "",
              "| Label offset (ms) | AUROC | Eligible legs |", "| ---: | ---: | ---: |"]
    for k, v in result["offsets"].items():
        lines.append(f'| {int(k)*10} | {stride_study.fmt(v["auc"])} | {v["eligible"]} |')
    return "\n".join(lines)+"\n"
