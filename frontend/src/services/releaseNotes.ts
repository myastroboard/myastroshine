/** Sections release.yml adds for GitHub readers: the commit list and the Docker image. */
const HIDDEN_SECTION = /^(commits\b|docker image\b)/i;
const HEADING = /^(#{1,6})\s+(.*)$/;
const FENCE = /^\s*```/;

/**
 * Keep only the part of a GitHub release body that tells a user what changed.
 * A hidden section runs to the next heading of the same or a higher level; a
 * `#` inside a code fence is not a heading. When nothing but headings would be
 * left (a release without changelog entries), the notes come back untouched
 * rather than as an empty dialog.
 */
export function userFacingReleaseNotes(notes: string): string {
  const kept: string[] = [];
  let hiddenLevel = 0;
  let inFence = false;
  let hasContent = false;

  for (const line of notes.split(/\r?\n/)) {
    const heading = inFence ? null : HEADING.exec(line);
    if (FENCE.test(line)) inFence = !inFence;

    if (heading) {
      const level = heading[1].length;
      if (HIDDEN_SECTION.test(heading[2])) {
        if (hiddenLevel === 0 || level < hiddenLevel) hiddenLevel = level;
      } else if (level <= hiddenLevel) {
        hiddenLevel = 0;
      }
    }
    if (hiddenLevel > 0) continue;

    kept.push(line);
    if (!heading && line.trim() !== '') hasContent = true;
  }

  return hasContent ? kept.join('\n').trim() : notes;
}
