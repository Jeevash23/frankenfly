// The art, looked up by animal: "<animal>-ink-day.webp", "<animal>-ink-night.webp",
// "<animal>-gouache.webp" and "<animal>-gouache-night.webp" in this folder. A new animal's pictures
// are picked up when the app is built with them; an animal without them gets a drawn frame.
const files = import.meta.glob('./*.webp', {eager: true, import: 'default'}) as Record<
  string,
  string
>;

export type Art = {
  inkDay: string | null;
  inkNight: string | null;
  gouacheDay: string | null;
  gouacheNight: string | null;
};

export function artFor(animal: string): Art {
  const at = (name: string) => files[`./${animal}-${name}.webp`] ?? null;
  const inkDay = at('ink-day');
  return {
    inkDay,
    inkNight: at('ink-night') ?? inkDay,
    gouacheDay: at('gouache'),
    gouacheNight: at('gouache-night') ?? at('gouache'),
  };
}
