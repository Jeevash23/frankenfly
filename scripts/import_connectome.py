"""Import any wiring table as a Connectarium circuit (format 3), from a recipe or from flags.

    backend/.venv/bin/python scripts/import_connectome.py fetch larva-winding2023     # download its sources
    backend/.venv/bin/python scripts/import_connectome.py build larva-winding2023     # write data/circuits/local/
    backend/.venv/bin/python scripts/import_connectome.py build larva-winding2023 --fetch
    backend/.venv/bin/python scripts/import_connectome.py build path/to/recipe.json
    backend/.venv/bin/python scripts/import_connectome.py table --name worm --neurons neurons.csv --edges edges.csv \\
        --id-column id --cell-type-column type --side-column side --pre-column pre --post-column post \\
        --weight-column synapses --species "Caenorhabditis elegans" --license "CC BY 4.0" --citation "..." \\
        [--write-recipe worm.json]
    backend/.venv/bin/python scripts/import_connectome.py recipes                     # list the committed recipes

Recipes live in data/connectomes/recipes/; their downloads are recorded with size and SHA-256 in
data/connectomes/downloads.json and land in the ignored .cache/connectomes/. Circuits are written to the ignored
data/circuits/local/. Every check and what it did is printed and kept in the circuit's provenance. The recipe format,
the checks and the larva walk-through are in docs/CONNECTOMES.md. Imported circuits run open loop (scripts/toolkit.py
open-loop) and in the explorer; results describe the simulation, not the animal.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly.data import importer  # noqa: E402
from digitalfly.data.downloads import DownloadError  # noqa: E402


def fetch_sources(recipe: dict):
    names = recipe.get("sources") or []
    if not names:
        sys.exit(f"The {recipe['name']} recipe lists no downloads; its files must already be in {importer.CACHE}.")
    for name in names:
        importer.fetch(name)


def fetch(args):
    known = importer.downloads()
    if args.name in known:
        importer.fetch(args.name)
    else:
        fetch_sources(importer.load_recipe(args.name))


def build(args):
    recipe = importer.load_recipe(args.recipe)
    if args.fetch:
        fetch_sources(recipe)
    # The command as recorded in the circuit: names only, so a shared circuit carries no local paths.
    summary = importer.build(recipe, out_dir=args.out_dir, fmt=args.format, name=args.name,
                             command=["build", Path(args.recipe).name])
    print(importer.describe(summary))
    print("Run it open loop: backend/.venv/bin/python scripts/toolkit.py open-loop --set circuit="
          f"{summary['name']} --measure <cell type> ...")
    if args.json:  # background jobs read the last line as the result: names and counts, no local path
        keys = ("name", "neurons", "connections", "total_weight" if "weights" in summary else "synapses", "cell_types",
                "sign_rule", "body", "sha256", "replaced")  # relative weights (format 4) have a total weight instead
        print(json.dumps({k: summary[k] for k in keys}), flush=True)


def table(args):
    recipe = importer.recipe_from_flags(args)
    if args.write_recipe:
        Path(args.write_recipe).write_text(json.dumps(recipe, indent=2) + "\n")
        print(f"Wrote the recipe {args.write_recipe}.")
    summary = importer.build(recipe, out_dir=args.out_dir, fmt=args.format, command=["table", "--name", args.name])
    print(importer.describe(summary))


def recipes(args):
    for path in sorted(importer.RECIPES.glob("*.json")):
        recipe = json.loads(path.read_text())
        print(f"{path.stem}: {recipe.get('title')} · {recipe.get('species')} · {recipe.get('license')}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    f = commands.add_parser("fetch", help="Download a recipe's sources (or one download record) with size and hash checks")
    f.add_argument("name", help="A recipe name (its sources) or a download record name")
    f.set_defaults(handler=fetch)
    b = commands.add_parser("build", help="Import a recipe as a circuit in data/circuits/local/")
    b.add_argument("recipe", help="A recipe name in data/connectomes/recipes/ or a path to a recipe JSON")
    b.add_argument("--fetch", action="store_true", help="Download the recipe's sources first (when not verified yet)")
    b.add_argument("--name", help="Circuit name to write instead of the recipe's")
    b.add_argument("--json", action="store_true", help="End with the summary as one JSON line (for the app)")
    b.set_defaults(handler=build)
    t = commands.add_parser("table", help="Import a neuron table and an edge table described by flags")
    t.add_argument("--name", required=True, help="Circuit name (lowercase letters, digits, '.', '_' and '-')")
    t.add_argument("--title")
    t.add_argument("--neurons", required=True, help="Neuron table: CSV, TSV, or Parquet with pyarrow installed")
    t.add_argument("--edges", required=True, help="Edge table (a list) or a dense matrix (--edge-layout matrix)")
    t.add_argument("--edge-layout", choices=["list", "matrix"], default="list")
    t.add_argument("--id-column", required=True)
    t.add_argument("--cell-type-column", required=True, help="Column, or columns joined with + (a+b)")
    t.add_argument("--side-column")
    t.add_argument("--super-class-column")
    t.add_argument("--cell-class-column")
    t.add_argument("--transmitter-column")
    t.add_argument("--sign-column", help="A sign class per neuron given by the source (with --signs)")
    t.add_argument("--signs", help='Sign rule JSON or a file: {"basis": ..., "text": ..., "table": {name: 1|-1|0|null}}')
    t.add_argument("--pre-column", help="Edge list: presynaptic neuron ID")
    t.add_argument("--post-column", help="Edge list: postsynaptic neuron ID")
    t.add_argument("--weight-column", help="Edge list: synapse count (default: each row is one synapse)")
    t.add_argument("--species", required=True)
    t.add_argument("--specimen", default="not stated")
    t.add_argument("--dataset", required=True)
    t.add_argument("--release", required=True)
    t.add_argument("--coverage", required=True)
    t.add_argument("--license", required=True, help="The data's licence, as the source states it")
    t.add_argument("--citation", action="append", required=True, help="A citation (repeatable)")
    t.add_argument("--input-super-class", help="Default input population for open-loop runs")
    t.add_argument("--unlisted-neurons", choices=["error", "drop", "keep"], default="error")
    t.add_argument("--duplicates", choices=["sum", "error"], default="sum")
    t.add_argument("--self-loops", choices=["keep", "drop"], default="keep")
    t.add_argument("--missing-cell-type", help="Cell type for neurons without one (else they are an error)")
    t.add_argument("--missing-side", help="Side for neurons without one, such as unknown (else they are an error)")
    t.add_argument("--number-ids", action="store_true", help="Number neurons 1..n when IDs are not whole numbers")
    t.add_argument("--relative", metavar="QUANTITY",
                   help="Relative weights (circuit format 4), such as a region-level connectome: say what each weight "
                        "is, for example \"streamline count\". Never rounded or read as synapse counts")
    t.add_argument("--undirected", action="store_true", help="With --relative: each pair becomes two directed "
                                                             "connections (a matrix must be symmetric)")
    t.add_argument("--matrix-labels", choices=["ids", "order"], default="ids",
                   help="A matrix with an ID row and column (ids), or without them, in the neuron table's order (order)")
    t.add_argument("--write-recipe", help="Also save the recipe these flags make")
    t.set_defaults(handler=table)
    for sub in (b, t):
        sub.add_argument("--format", choices=["auto", "json", "npz"], default="auto")
        sub.add_argument("--out-dir", type=Path, help="Folder for the circuit (default data/circuits/local/)")
    r = commands.add_parser("recipes", help="List the committed recipes")
    r.set_defaults(handler=recipes)
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (importer.RecipeError, FileNotFoundError, DownloadError, ValueError) as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
