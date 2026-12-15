// What the Other animals page says about a committed recipe.
import type {RecipeItem} from '../api.gen.ts';

export type RecipeState = 'imported' | 'ready' | 'missing' | 'blocked' | 'broken';

// A recipe that cannot be read is broken; an imported one is imported whatever else is true; one
// that would be refused says so; otherwise its files are here and checked, or they are not.
export function recipeState(
  r: Pick<RecipeItem, 'error' | 'imported' | 'import_blocked' | 'sources_ready'>,
): RecipeState {
  if (r.error) return 'broken';
  if (r.imported) return 'imported';
  if (r.import_blocked) return 'blocked';
  if (r.sources_ready) return 'ready';
  return 'missing';
}
