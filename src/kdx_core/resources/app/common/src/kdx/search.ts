// What the panel type "search" (kernel/ui_search.py) adds to the reader, by the rules of the built-in
// shell: the question in the route, and its words marked in the results. Case and accents do not matter.
export const PAUSE = 250; // ms after the last letter before it is asked

/** "<area>/<panel>" and the question asked there last, for the way back from another area. */
export const lastQuestion = new Map<string, string>();

/** The panel's route with the question in it. */
export const askedIn = (source: string, question: string): string => `${source}${source.includes("?") ? "&" : "?"}q=${encodeURIComponent(question)}`;

const fold = (text: string): string => text.normalize("NFD").replace(/[\u0300-\u036f]+/gu, "").toLowerCase();

export interface Piece {
  text: string;
  hit: boolean; // a word of the question
}

/** *text* cut into pieces, the words of *question* apart from the rest. */
export function marked(text: string, question: string): Piece[] {
  const letters = [...text];
  const at: number[] = [];
  const folded = letters
    .map((letter, index) => {
      const plain = fold(letter);
      for (let i = 0; i < plain.length; i += 1) at.push(index);
      return plain;
    })
    .join("");
  const hits = new Set<number>();
  for (const word of fold(question).split(/\s+/).filter(Boolean)) {
    for (let i = folded.indexOf(word); i >= 0; i = folded.indexOf(word, i + word.length)) {
      for (let j = i; j < i + word.length; j += 1) hits.add(at[j]);
    }
  }
  const pieces: Piece[] = [];
  letters.forEach((letter, index) => {
    const last = pieces.at(-1);
    if (last && last.hit === hits.has(index)) last.text += letter;
    else pieces.push({ text: letter, hit: hits.has(index) });
  });
  return pieces;
}
