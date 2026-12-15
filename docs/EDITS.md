# Edited brains

An edited brain is a changed copy of a circuit. You cut a connection, scale one, remove a cell type, change a sign or add a connection, and the copy is saved as a new circuit that every experiment can run. It is always marked as edited. It is a what-if, never measured wiring.

The code is `backend/src/digitalfly/edits.py`. The app's page is **Edit a brain**, under Connectome. The command line is `scripts/toolkit.py edit`, and the API and the MCP server have the same operations.

## The operations

An edit is an ordered list of operations. Each one is checked against the brain as the operations before it left it, so order matters. Removing a cell type and then cutting its connections is refused, and the refusal names the operation that removed it. An operation that changes nothing is refused too, with a sentence that says why.

| Operation | What it does | Refused when |
| --- | --- | --- |
| `cut` | Removes every connection from the `pre` parts onto the `post` parts | no such connection exists |
| `scale` | Multiplies those connections by `factor` | the factor is 0, 1, negative, not a number or above 1,000, or rounding changes nothing |
| `remove` | Removes the neurons of the parts, or of one side of them, with every connection to or from them | it would remove every neuron, or leave no connection |
| `sign` | Sets the sign of the parts' neurons to `excitatory`, `inhibitory` or `unknown` | every chosen neuron already has that sign |
| `add` | Adds a connection of `amount` synapses (or weight) from every `pre` neuron onto every `post` neuron where none exists | every such pair is connected, the amount is not a whole number of synapses, or it would add more than 100,000 connections |

A part list is `{"types": [...], "side": "both" | "left" | "right"}`, or `{"set": "<id>"}` for a set saved on the Parts page. A set's parts are written into the file, so the edit stays readable after the set changes. `cut`, `scale` and `add` also take `pairs`. `all` is every pair, `same-side` only left onto left and right onto right, and `crossing` only left onto right and right onto left. Neurons on neither side are in neither of the last two.

**Rounding.** Synapse counts stay whole. A scaled count becomes `max(1, floor(count × factor + 0.5))`, so every kept connection keeps at least one synapse. The report says how many were held at 1 and the factor actually achieved. It also says how many scaled or added connections fall below 5 synapses, the model's default threshold, which leaves them out of the dynamics unless `synapse_threshold` is lowered. Relative weights (format 4) are multiplied exactly, and every weight an edit does not touch keeps its exact bits.

**Signs.** A sign sits on a neuron's transmitter, so an edited neuron gets a transmitter name of its own, such as `gaba (set excitatory by an edit)`, and the copy's sign rule gives that name its sign. Every model, the explorer, the Parts page and the null families read it as they read any sign rule, and nothing else had to change. `unknown` gives no sign, so the neuron then follows `other_transmitters` like any unsigned one. Setting a sign back to the one the rule gives its transmitter restores the transmitter's own name. A circuit of format 1 or 2 has no sign rule in its file, so its copy is written as format 3 with the fly's transmitter rule written out (acetylcholine +1, GABA and glutamate −1, the rest no sign). That gives exactly the same signs. Per-neuron columns the parent carries, such as `shiu_sign` and `transmitter_score`, are its own and do not follow a sign edit.

**Adding.** Added connections are invented wiring. They are appended after the parent's connections, sorted by sending and receiving neuron. Self-connections are never added and existing connections are never doubled. Use `scale` to strengthen those. Every label of a copy with added connections says it includes invented connections.

**Self-connections.** A cut or scale between a part and itself includes a neuron's connection onto itself, and the report counts them.

## The body

A copy of a circuit with the fly body keeps the body only while every readout cell type still has neurons on both sides and the default input still has neurons on both sides. Otherwise the copy has no body. It is written as format 3 with `body: "none"`, runs open loop and in the explorer, and is refused by name in the Workbench and wherever a turn command is needed. This is a rule, not a choice made per edit, and the report says which part of it applied.

## The file

The copy is written in its parent's format (JSON or NumPy) to `data/circuits/local/edit-NAME`. Its header is the parent's, every field kept, unknown ones too, except for these.

- The title begins `EDITED, not measured wiring` (or `EDITED, with invented connections, not measured wiring`) and names the parent and the operations.
- The kind begins `Edited copy (digitalfly.edits), a what-if and not measured wiring` and lists what is no longer data-derived: connections removed, strengths scaled, parts removed, signs set, connections invented. The parent's kind follows.
- `provenance.counts` are the copy's own. The parent's are kept in the edit block.
- `provenance.edit` holds the generator and the editor's version, the parent's name, title, format version and SHA-256, the whole chain of circuits back to measured wiring (each with its operations), every operation in order with the parts it named, what each one changed in numbers and in words, the totals, whether the body was kept and why, and the question the edit was made for, if given.
- A removed cell type leaves the cell-type lookup. Neurons and connections keep their parent's order.

The same parent and the same operations always give the same bytes. NumPy copies are written with fixed zip times for this, and nothing in the file depends on the clock. An edit of an edit records the whole chain. Saving an edit under the name of its own parent or of any ancestor is refused.

**Names.** A name is `edit-` and up to 58 lower-case letters, digits, `-` and `_`. Without one, the copy is named after its parent and a short hash of its operations. No import and no build may use a name that starts with `edit-`, and null draws start with `null-`, so an edited brain can never be mistaken for measured wiring or a draw by its name. A name already taken by a committed circuit or by a file the editor did not write is refused. An earlier edit of the same name is replaced only when asked, and never while a run or an experiment uses it. Two saves of one name at the same moment leave one file and one refusal.

**Deleting.** The editor deletes only files it wrote, in `data/circuits/local/`, whose names start with `edit-` and whose provenance has its block. Measured circuits, imports, builds and null draws are refused by name. Deleting an edit never touches its parent, and its saved sets stay listed with the circuit marked missing.

## The report

Before and after saving, an edit reports neurons, connections and synapses (or weight) before and after, what each operation removed, added, scaled or re-signed, the cell types that lost every input or every output, the sign classes before and after (neurons and synapses sent by excitatory, inhibitory and unsigned neurons, with unsigned transmitters left out), whether the copy keeps a body, why its format changed, and warnings about rounding and thresholds. The preview also gives the cells of the type matrix the edit touches and one part close up, before and after, which the page draws.

## Downstream

- The circuit list marks an edited copy with an `edited` block (its parent, the measured circuit it descends from and its operations in words), and a null draw with a `null_draw` block. Other circuits list exactly as before.
- The front page never takes an edited copy or a null draw as an animal's plate and never counts either as another wiring diagram.
- Wiring, sign and weight labels say `edited:` with what was changed, in open-loop and scan reports, shuffled-wiring reports, the Parts page, the explorer, the model description of a run and the toolkit's provenance. The methods paragraph of a run on an edited copy says it was a what-if, never that its connectivity was data-derived.
- Open-loop experiments, scans, shuffled wiring, the explorer and the Parts page run on an edited copy by its name. The Workbench runs it while it keeps a body. A null draw of an edit keeps the edit's record.
- An edited copy has no FlyVis bridge, so FlyVis eyes cannot drive it.

## From the command line

```sh
backend/.venv/bin/python scripts/toolkit.py edit fafb783-dna02 --cut "PS049>DNa02" --sign DNa02=inhibitory --dry-run
backend/.venv/bin/python scripts/toolkit.py edit fafb783-dna02 --remove "PS049@left" --scale "VES051,VES052>DNa02=0.5;same-side" \
  --name no-ps049-left --note "Does DNa02 still follow LC10a without the left PS049?"
backend/.venv/bin/python scripts/toolkit.py edit fafb783-dna02 --cut "set:Steering inputs>DNa02" --dry-run   # a set saved on the Parts page
backend/.venv/bin/python scripts/toolkit.py edit --list
backend/.venv/bin/python scripts/toolkit.py edit --delete edit-no-ps049-left
```

A part is `TYPE`, `TYPE@left` or `TYPE@right`, or `set:NAME` for a saved set. `--cut`, `--scale` and `--add` take `PRE>POST`, with `=VALUE` for the factor or amount and `;same-side` or `;crossing` for the pairs. `--op JSON` takes one operation as the API does and `--ops-file` a JSON list. The flags keep the order they are given in. `--dry-run` prints the report and writes no circuit. Every run saves its report under `runs/toolkit/`.

## Through the API and agents

| Request | What it does |
| --- | --- |
| `POST /api/edits/preview` | The report of `{parent, operations, name?, note?, focus?}`. Writes nothing |
| `POST /api/edits` | Saves it (`replace` to replace an earlier edit of that name). Answers 201 with the name, hash and report |
| `GET /api/edits` | The edited brains on this computer, with parents, operations in words and whether the parent changed since |
| `DELETE /api/edits/{name}` | Deletes an edited brain the editor wrote. Anything else is refused |

They take the app's Host and Origin checks and JSON-only bodies like every other command. Even a whole-brain edit (134,180 neurons) takes about four seconds and half a gigabyte, so they run in the request and not as jobs. The Python client has `preview_edit`, `save_edit`, `edits` and `delete_edit`. The MCP server has `preview_edit` and `list_edits` (read-only), `save_edit` and `delete_edit`. They take names, never paths.

## What an edited brain can and cannot tell you

It can tell you what this model does with a changed wiring diagram. Comparing the same experiment on the brain and on its edit, with everything else held fixed, says how much a result of the model leans on the connections you changed. That is a sharper question than silencing a cell type, because an edit can remove one pathway and leave the cell type's other outputs in place, or change a sign the data only assumes.

It cannot tell you what the animal would do. Cutting connections is not a lesion. Real neurons adapt, and a cell type's connections in the data are themselves a sample at one threshold. A sign set by an edit is an assumption about a transmitter, and an added connection is wiring no data gives. Results on an edited brain describe this simulation of a changed brain, and the labels say so wherever they go.
