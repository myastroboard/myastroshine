import { describe, expect, it } from 'vitest';

import { userFacingReleaseNotes } from '@/services/releaseNotes';

const DOCKER = '## Docker image\n\n```bash\n# Registry\ndocker pull app:1\n```\n\n| A | B |\n|---|---|\n| x | y |';

describe('userFacingReleaseNotes', () => {
  it('drops the commit list and the Docker section of a release body', () => {
    const notes = `## What's changed\n\n### Fixes\n\n- A fix.\n\n### Commits since v0.6.3\n- chore: x (abc)\n\n${DOCKER}`;
    expect(userFacingReleaseNotes(notes)).toBe("## What's changed\n\n### Fixes\n\n- A fix.");
  });

  it('handles CRLF line endings and the first release\'s plain "Commits" heading', () => {
    expect(userFacingReleaseNotes('### Fixes\r\n- A fix.\r\n### Commits\r\n- chore: x')).toBe(
      '### Fixes\n- A fix.',
    );
  });

  it('resumes at the next section and does not take a fenced comment for a heading', () => {
    const notes = `### Fixes\n- A fix.\n${DOCKER}\n### Nested\n- hidden\n## Upgrade\n- Do this.`;
    expect(userFacingReleaseNotes(notes)).toBe('### Fixes\n- A fix.\n## Upgrade\n- Do this.');
  });

  it('hides a Docker section that follows a deeper hidden section in full', () => {
    const notes = `- A fix.\n### Commits\n- x\n${DOCKER}\n### Platforms\n- hidden`;
    expect(userFacingReleaseNotes(notes)).toBe('- A fix.');
  });

  it('returns the notes untouched when only headings would remain', () => {
    const notes = `## What's changed\n\n### Commits since v1\n- chore: x`;
    expect(userFacingReleaseNotes(notes)).toBe(notes);
  });
});
