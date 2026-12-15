# Data license for `data/connectomes/`

This folder holds only metadata, recipes and small tables compiled by the project. `downloads.json` records where each connectome's source files come from, with their sizes, SHA-256 hashes, release and licence. `recipes/` holds the recipes that turn those files into circuits. No connectome data is committed. `scripts/import_connectome.py fetch` downloads the files into the ignored `.cache/connectomes/` and keeps them only if their hashes match, and `build` writes circuits into the ignored `data/circuits/local/`.

| Files | Source | License |
| --- | --- | --- |
| `Supplementary_Data_S1.zip` and `Supplementary_Data_S2.csv` (not in the repository), and the `larva-winding2023` circuit you build from them | Winding et al. 2023, *Science* 379:eadd9330, supplementary Data S1 and S2 of the author manuscript, from Europe PMC ([PMC7614541](https://europepmc.org/article/PMC/PMC7614541)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `vast_export_ID.zip` (not in the repository), and the `celegans-witvliet2021` circuit you build from it | Witvliet et al. 2021, *Nature* 596:257, the synapse tables deposited on BossDB with the EM volumes ([bossdb.org/project/witvliet2020](https://bossdb.org/project/witvliet2020), dataset DOI [10.60533/BOSS-2020-FQI7](https://doi.org/10.60533/BOSS-2020-FQI7)). The licence is the one the DOI's DataCite record states. The authors' own files carry no licence text | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `tables/larva-winding2023-transmitters.csv` | The project's compilation of published facts. Each row names the paper (Eichler et al. 2017, Saumweber et al. 2018, Eschbach et al. 2020, Berck et al. 2016, Larderet et al. 2017, Python and Stocker 2002) and quotes where it states the transmitter. Skeleton IDs of unnamed neurons were matched by the neuron names in the public L1EM CATMAID of Virtual Fly Brain. Only those identities were used | Apache-2.0, with the rest of the project. Cite the papers it names |
| `tables/celegans-wang2024-transmitters.csv` and `tables/celegans-witvliet2021-neurons.csv` | The project's compilation from Supplementary File 2 of Wang et al. 2024, *eLife* 13:RP95402 (CC BY 4.0): the class and transmitters of each neuron, and the 180 neuron names that occur in Witvliet et al.'s dataset 8 | Apache-2.0 for the compilation. The facts come from Wang et al. 2024 (CC BY 4.0), so cite them |
| `downloads.json`, `recipes/*.json`, `LICENSE.md` | Project metadata | Apache-2.0, with the rest of the project |

A circuit built from a recipe keeps the licence of its source data and states it in its own header (`provenance.license`, `attribution`, `citations` and `sources`). CC BY 4.0 allows redistribution and commercial use with credit. If you publish work that uses the larval circuit, cite

- Winding M., Pedigo B.D., Barnes C.L., Patsolic H.G., Park Y., Kazimiers T., Fushiki A., Andrade I.V., Khandelwal A., Valdes-Aleman J., Li F., Randel N., Barsotti E., Correia A., Fetter R.D., Hartenstein V., Priebe C.E., Vogelstein J.T., Cardona A., Zlatic M. (2023) The connectome of an insect brain. *Science* 379:eadd9330. [doi:10.1126/science.add9330](https://doi.org/10.1126/science.add9330)

and, for the signed larva, the papers listed in the recipe `larva-winding2023-signed`. If you publish work that uses the worm circuit, cite

- Witvliet D., Mulcahy B., Mitchell J.K., Meirovitch Y., Berger D.R., Wu Y., Liu Y., Koh W.X., Parvathala R., Holmyard D., Schalek R.L., Shavit N., Chisholm A.D., Lichtman J.W., Samuel A.D.T., Zhen M. (2021) Connectomes across development reveal principles of brain maturation. *Nature* 596:257-261. [doi:10.1038/s41586-021-03778-8](https://doi.org/10.1038/s41586-021-03778-8), and the BossDB dataset [doi:10.60533/BOSS-2020-FQI7](https://doi.org/10.60533/BOSS-2020-FQI7)
- Wang C., Vidal B., Sural S., Loer C., Aguilar G.R., Merritt D.M., Toker I.A., Vogt M.C., Cros C.C., Hobert O. (2024) A neurotransmitter atlas of *C. elegans* males and hermaphrodites. *eLife* 13:RP95402. [doi:10.7554/eLife.95402](https://doi.org/10.7554/eLife.95402)

When you add a recipe, add its download record here and in `downloads.json`, and a credit to [docs/ATTRIBUTION.md](../../docs/ATTRIBUTION.md). Only add sources whose licence allows the use you describe. See [docs/CONNECTOMES.md](../../docs/CONNECTOMES.md).
