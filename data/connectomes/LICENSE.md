# Data license for `data/connectomes/`

This folder holds only metadata and recipes. `downloads.json` records where each connectome's source files come from, with their sizes, SHA-256 hashes, release and licence. `recipes/` holds the recipes that turn those files into circuits. No connectome data is committed. `scripts/import_connectome.py fetch` downloads the files into the ignored `.cache/connectomes/` and keeps them only if their hashes match, and `build` writes circuits into the ignored `data/circuits/local/`.

| Files | Source | License |
| --- | --- | --- |
| `Supplementary_Data_S1.zip` and `Supplementary_Data_S2.csv` (not in the repository), and the `larva-winding2023` circuit you build from them | Winding et al. 2023, *Science* 379:eadd9330, supplementary Data S1 and S2 of the author manuscript, from Europe PMC ([PMC7614541](https://europepmc.org/article/PMC/PMC7614541)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `downloads.json`, `recipes/*.json`, `LICENSE.md` | Project metadata | Apache-2.0, with the rest of the project |

A circuit built from a recipe keeps the licence of its source data and states it in its own header (`provenance.license`, `attribution`, `citations` and `sources`). CC BY 4.0 allows redistribution and commercial use with credit. If you publish work that uses the larval circuit, cite

- Winding M., Pedigo B.D., Barnes C.L., Patsolic H.G., Park Y., Kazimiers T., Fushiki A., Andrade I.V., Khandelwal A., Valdes-Aleman J., Li F., Randel N., Barsotti E., Correia A., Fetter R.D., Hartenstein V., Priebe C.E., Vogelstein J.T., Cardona A., Zlatic M. (2023) The connectome of an insect brain. *Science* 379:eadd9330. [doi:10.1126/science.add9330](https://doi.org/10.1126/science.add9330)

When you add a recipe, add its download record here and in `downloads.json`, and a credit to [docs/ATTRIBUTION.md](../../docs/ATTRIBUTION.md). Only add sources whose licence allows the use you describe. See [docs/CONNECTOMES.md](../../docs/CONNECTOMES.md).
