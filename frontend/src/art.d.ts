// Pictures are imported as their built address.
declare module '*.webp' {
  const address: string;
  export default address;
}

// Vite's glob import, for the art looked up by animal (art/index.ts).
interface ImportMeta {
  glob(pattern: string, options: {eager: true; import: 'default'}): Record<string, unknown>;
}
