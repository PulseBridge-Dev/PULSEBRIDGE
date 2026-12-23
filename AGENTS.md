# PulseBridge development

For new features and reviews of existing code, use relevant skills from the ECC Codex plugin when available. Read the matching skill before applying it. Follow this repository’s conventions and the user’s current request.

- For FastAPI and MongoDB work, use ECC’s fastapi-patterns and python-patterns. Scope database reads and writes to the configured project or sandbox session. Preserve the existing replay and retry safety checks.
- For React and TypeScript, use frontend-patterns alongside the local design system. Check navigation, keyboard focus and narrow screens when changing user flows.
- For bug fixes, use python-testing or tdd-workflow to reproduce the failure and verify the fix. Use security-review for changes to credentials, access boundaries or webhook handling.
- Use verification-loop to select relevant local checks and report what ran. For backend integration tests use a disposable MongoDB replica set with PB_TEST_ATLAS=0 and PB_TEST_MONGO_PORT set to its loopback port. Run pytest against backend/tests. For frontend changes run node --test frontend/src/*.test.mjs and npm.cmd --prefix frontend run build.

For roadmap work, check docs/DAILY_DEVELOPMENT_ROADMAP.md and the existing implementation before starting. Preserve both contributors’ entries when updating the original Word work log.
