import {artFor} from '../art/index';

// A plate's drawing: the animal's ink drawing by day and by night, or, for an animal no one has
// drawn yet, an empty specimen frame with its name, as a book would leave space for a figure.
export function PlateFigure({animal, latin}: {animal: string; latin: string}) {
  const art = artFor(animal);
  if (art.inkDay)
    return (
      <div className="plate-figure" aria-hidden>
        <img
          className="art-day"
          src={art.inkDay}
          alt=""
          width={1024}
          height={1024}
          loading="lazy"
        />
        <img
          className="art-night"
          src={art.inkNight ?? art.inkDay}
          alt=""
          width={1024}
          height={1024}
          loading="lazy"
        />
      </div>
    );
  return (
    <div className="plate-figure plate-frame" aria-hidden>
      <svg viewBox="0 0 200 200" role="presentation">
        <rect x="14" y="14" width="172" height="172" className="frame-line" />
        <path
          d="M14 34V14H34 M166 14H186V34 M186 166V186H166 M34 186H14V166"
          className="frame-corner"
        />
        <circle cx="100" cy="92" r="34" className="frame-faint" />
        <path d="M100 52V132 M60 92H140" className="frame-faint" />
        <text x="100" y="156" textAnchor="middle" className="frame-name">
          {latin}
        </text>
        <text x="100" y="174" textAnchor="middle" className="frame-note">
          FIGURE TO COME
        </text>
      </svg>
    </div>
  );
}
