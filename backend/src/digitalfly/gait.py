"""Offline gain replay on the three pinned NeuroMechFly walking examples."""
from pickletools import genops
import struct

import numpy as np

from digitalfly import steering, vnc
from digitalfly.neural import cord

MANIFEST = vnc.ROOT / "data/recordings/gait-downloads.json"
LEGS = ["LF", "LM", "LH", "RF", "RM", "RH"]


def numeric_lists(path, angles):
    """Read only literal numbers in the known assets. Never execute a pickle or resolve globals."""
    values, names = [], []
    with path.open("rb") as source:
        for op, arg, _ in genops(source):
            if "UNICODE" in op.name:
                names.append(arg)
            elif op.name == "EMPTY_LIST":
                if not values or values[-1]:
                    values.append([])
            elif angles and op.name == "SHORT_BINBYTES":
                values[-1].append(struct.unpack("<d", arg)[0])
            elif not angles and op.name == "BININT1":
                values[-1].append(arg)
    return names, np.asarray(values)


def inputs(angles, contacts):
    # The upstream walking replay starts at zero and advances interpolated angles
    # every 0.5 ms. Ground truth is a framewise 100 Hz annotation.
    names, values = numeric_lists(angles, True)
    order = ["RF", "RM", "RH", "LF", "LM", "LH"]
    if ([n[:-4] for n in names if n.endswith("_leg")] != order
            or names[1:10] != ["ThC_yaw", "f8", "<", "ThC_pitch", "ThC_roll",
                               "CTr_pitch", "FTi_pitch", "CTr_roll", "TiTa_pitch"]
            or values.shape[0] != 42 or not np.isfinite(values).all()):
        raise ValueError("Unexpected walking angle layout.")
    tibia = values[[7*order.index(k)+4 for k in LEGS], ::20].T
    labels, contact = numeric_lists(contacts, False)
    if (labels != LEGS or contact.ndim != 2 or contact.shape[0] != 6 or not np.isin(contact, [0, 1]).all()
            or not 590 <= contact.shape[1] <= min(600, len(tibia))):
        raise ValueError("Unexpected walking contact layout.")
    return tibia[:contact.shape[1]], contact.T.astype(bool)


def gains(model, angles, contacts, shift):
    """Replay observed motion. Evaluate all shifts on the same central frames."""
    if len(angles) != len(contacts) or len(angles) < 5 or shift not in (-1, 0, 1):
        raise ValueError("Expected aligned motion and contacts with at most one frame of shift.")
    model.reset()
    trajectory = []
    for t in range(1, len(angles)-1):
        model.sense_joints(angles[t], .01, contacts[t+shift])
        trajectory.append(model.gain.copy())
    g = np.array(trajectory[1:])
    stance = contacts[2:-1]
    if stance.all() or not stance.any():
        raise ValueError("Both contact states are required.")
    return dict(frames=len(g), mean_gain=float(g.mean()), min_gain=float(g.min()), max_gain=float(g.max()),
                swing_loss=float(np.maximum(1.-g[~stance], 0).mean()),
                stance_loss=float(np.maximum(1.-g[stance], 0).mean()),
                swing_gain=float(g[~stance].mean()), stance_gain=float(g[stance].mean()))


def replay(folder):
    paths = vnc.verified(folder, MANIFEST)
    graph = cord.load()
    rows, averages = [], {}
    for fly in range(1, 4):
        angles, contacts = inputs(paths[f"fly{fly}-joint_angles__210902_PR_Fly{fly}.pkl"],
                                  paths[f"fly{fly}-ground_truth_contact.pkl"])
        for mode in ("feedback", "stance"):
            model = cord.Cord(graph, feedback=True if mode == "feedback" else "stance")
            for shift in (-1, 0, 1):
                rows.append(dict(fly=fly, mode=mode, contact_shift=shift, **gains(model, angles, contacts, shift)))
    for mode in ("feedback", "stance"):
        group = [r for r in rows if r["mode"] == mode and r["contact_shift"] == 0]
        averages[mode] = {k: float(np.mean([r[k] for r in group]))
                          for k in ("swing_loss", "stance_loss", "mean_gain", "stance_gain", "swing_gain")}
    return dict(rows=rows, averages=averages, cohort="gait", protocol_sha256=steering.digest(MANIFEST),
                source="NeLy-EPFL NeuroMechFly walking, LF LM LH RF RM RH. Angles sampled at 10 ms from zero.",
                note="Open-loop gain replay. No simultaneous descending spikes or counterfactual behavior.")


def markdown(result):
    lines = ["# Walking signal replay", "", result["source"], result["note"], "",
             "Loss is the mean positive part of one minus gain in the indicated phase. Shifts change the "
             "contact input by one frame. Evaluation uses the original contact labels.", "",
             "| Fly | Rule | Shift | Frames | Mean gain | Swing loss | Stance loss |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for r in result["rows"]:
        lines.append('| {fly} | {mode} | {contact_shift} | {frames} | {mean_gain:.4f} | '
                     '{swing_loss:.4f} | {stance_loss:.4f} |'.format(**r))
    return "\n".join(lines)+"\n"
