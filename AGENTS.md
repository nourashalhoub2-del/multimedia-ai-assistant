Project: Multimedia AI Assistant for visually impaired users.

Architecture:
- frontend/mobile_flutter: Flutter + livekit_client (the mobile target)
- frontend/mobile: React Native + Expo + LiveKit (legacy prototype; do not extend)
- frontend/dashboard: React + Vite + TypeScript
- backend: FastAPI, Python, image processing, and AI
- database: PostgreSQL + pgvector migrations

Rules:
1. Read existing files and the relevant task specification before making changes.
2. Work only on the files needed for the requested task.
3. Do not create unrelated features or refactor other modules.
4. Follow the existing architecture and API contracts in docs/.
5. Keep code modular, readable and appropriately tested.
6. Never hardcode API keys, secrets or credentials.
7. Do not commit camera recordings, private images or local model weights.
8. Do not use face recognition or claim an environment is safe to navigate.
9. Ask for clarification when a requirement conflicts with the agreed architecture.
10. After implementation, summarize changed files, tests run, results and remaining problems.
11. Do not install new dependencies without explaining why they are required.
12. Do not commit or push changes unless explicitly requested.