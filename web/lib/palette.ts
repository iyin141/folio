// Categorical subject colours for the galaxy: mid-tones that read on both the dark and light surfaces.
// Deliberately none of them is the burnt-orange accent, which is reserved for primary actions and live states.
export const SUBJECT_COLORS = ["#5B8DEF", "#9B7BD1", "#3FB6A8", "#7FB069", "#D6B24A", "#D26F9A", "#8E8B84", "#4FA3C7", "#B58A5A", "#6D79C9", "#59A58A", "#C16A6A"];

export const hexToRgb = (h: string): [number, number, number] => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number];
