"""Create a cross-circuit study using two shipped fly circuits in a running Connectarium app.

    backend/.venv/bin/python examples/notebook.py --url http://127.0.0.1:8000

Two short background jobs and a new notebook. No changes to the running animal.
"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/src"))
from digitalfly.client import Client  # noqa: E402


def example(client):
    measurements = []
    for circuit in ("fafb783-dna02", "fafb783-dna02-balanced"):
        request = dict(circuit=circuit, drive=[dict(cell_type="LC10a", value=.5)], measure=["DNa02"],
                       events=[dict(at_ms=200, action="silence", cell_type="AOTU025"),
                               dict(at_ms=350, action="release", cell_type="AOTU025")],
                       record_every_ms=1)
        preview = client.plan_trace(request)
        if preview["neuron_steps"] > 5_000_000 or preview["warnings"]:
            raise ValueError(f"Review the proposed experiment: {preview}")
        job = client.open_loop_trace(**request)
        done = client.wait_for_job(job["job"]["id"], timeout=120)
        if done["status"] != "done":
            raise RuntimeError(done["error"] or done["status"])
        measurements.append(dict(report_id=job["report"], cell_type="DNa02", start_ms=200, end_ms=350))
    mapping = ("DNa02 by the same FlyWire annotation, pooling both sides. These are two selections "
               "from the same specimen. They are not independent animals.")
    answer = client.compare_traces(measurements, mapping)
    lines = [f"{r['circuit']}: mean change {r['change']:+.6g} ({r['units']})." for r in answer["rows"]]
    saved = client.save_notebook(dict(
        question="Does silencing AOTU025 affect DNa02 in both fly circuit selections?",
        hypothesis="The direction of the response is insensitive to side balancing.",
        prediction="Mean DNa02 activity falls during silencing in both models.",
        controls="Same engineered LC10a input and seed, each circuit compared to its own unsilenced baseline.",
        reports=[m["report_id"] for m in measurements], comparison=dict(measurements=measurements, mapping=mapping),
        evidence=" ".join(lines), conclusion="Direction of the simulated effects: " + answer["direction"] + ".",
        unresolved="Does the effect depend on transmitter signs, gain or the selected time window?"))
    print(*lines, sep="\n")
    print("Notebook", saved["book"]["id"], "revision", saved["book"]["revision"])
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    example(Client(parser.parse_args().url))
