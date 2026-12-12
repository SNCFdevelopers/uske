// Commit format of ADR-0006. The scopes are `commits.scopes` in
// docs/adr/ontrack-engineering/ADR-0006-commits.md: change both together.
export default {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'scope-enum': [2, 'always', ['journal', 'outcomes', 'gate', 'socle', 'ci', 'deps']],
  },
};
